"""Plans, 30-day membership timing, atomic Free quotas, and manual billing."""

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import json
import math
import re

from .audit import record_audit_event
from .database import db
from .institutes import get_active_membership
from .permissions import ROLE_PLATFORM_ADMIN, can_modify_target_user
from .receipts import store_receipt, validate_receipt_bytes
from .time_utils import format_display_time, parse_utc, utc_now

FREE_PLAN_CODE = "free"
PREMIUM_PLAN_CODE = "premium_teacher"
INSTITUTE_PLAN_CODE = "institute"
PAID_PLAN_CODES = (PREMIUM_PLAN_CODE,)

FREE_CYCLE_LIMIT = 15
FREE_CYCLE_DAYS = 30
MEMBERSHIP_DAYS = 30
RESERVATION_TTL_SECONDS = 300


class QuotaExceededError(ValueError):
    def __init__(self, message: str, entitlement: dict):
        super().__init__(message)
        self.entitlement = entitlement


class DuplicateGenerationError(ValueError):
    pass


class DuplicateApprovalError(ValueError):
    pass


def normalize_reference(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "", str(raw or "")).upper()
    return cleaned


def parse_major_to_minor(raw) -> int:
    """Parse a human currency amount (e.g. '1500' or '1500.50') into integer minor units."""
    text = str(raw or "").strip().replace(",", "")
    if not text:
        raise ValueError("Amount is required.")
    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("Amount must be a valid number.") from exc
    if not dec.is_finite() or dec < 0 or dec > Decimal("100000000"):
        raise ValueError("Amount is out of valid range.")
    if dec != dec.quantize(Decimal("0.01")):
        raise ValueError("Use no more than two decimal places.")
    return int((dec * Decimal("100")).quantize(Decimal("1")))


def format_price(price_minor: int | None, currency: str = "PKR") -> str:
    if price_minor is None:
        return "Not configured"
    major = Decimal(price_minor) / Decimal("100")
    if price_minor % 100 == 0:
        return f"{currency} {int(major):,}"
    return f"{currency} {major:,.2f}"


def remaining_days_from(expires_at, now: datetime | None = None) -> int:
    """Consistent non-negative remaining days calculation."""
    now_dt = parse_utc(now) if now is not None else utc_now()
    exp_dt = parse_utc(expires_at)
    if exp_dt is None or exp_dt <= now_dt:
        return 0
    return max(0, math.ceil((exp_dt - now_dt).total_seconds() / 86400.0))


def compute_free_cycle(anchor, now: datetime | None = None) -> tuple[datetime, datetime]:
    """Compute fixed 30-day cycle anchored to the user's registration UTC timestamp."""
    now_dt = parse_utc(now) if now is not None else utc_now()
    anchor_dt = parse_utc(anchor) or now_dt
    if now_dt <= anchor_dt:
        return anchor_dt, anchor_dt + timedelta(days=FREE_CYCLE_DAYS)
    elapsed_seconds = (now_dt - anchor_dt).total_seconds()
    cycle_seconds = FREE_CYCLE_DAYS * 86400
    cycle_index = int(elapsed_seconds // cycle_seconds)
    cycle_start = anchor_dt + timedelta(days=FREE_CYCLE_DAYS * cycle_index)
    cycle_end = cycle_start + timedelta(days=FREE_CYCLE_DAYS)
    return cycle_start, cycle_end


def get_plans() -> list[dict]:
    rows = db().execute(
        "SELECT code, name, is_active, billing_enabled, price_minor, currency, "
        "duration_days, default_seat_limit, features_json, updated_at "
        "FROM plans WHERE code IN ('free', 'premium_teacher') ORDER BY code"
    ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        try:
            item["features"] = json.loads(item.get("features_json") or "{}")
        except ValueError:
            item["features"] = {}
        item["price_display"] = format_price(item["price_minor"], item["currency"])
        out.append(item)
    return out


def get_plan(code: str) -> dict | None:
    for p in get_plans():
        if p["code"] == code:
            return p
    return None


def get_billing_settings() -> dict:
    row = db().execute(
        "SELECT id, payment_instructions, support_contact, checkout_enabled, updated_at "
        "FROM billing_settings WHERE id=1"
    ).fetchone()
    if row is None:
        return {"id": 1, "payment_instructions": "", "support_contact": "", "checkout_enabled": 0}
    return dict(row)


def is_checkout_ready(plan: dict | None, settings: dict | None = None) -> bool:
    settings = settings if settings is not None else get_billing_settings()
    if not plan or plan["code"] not in PAID_PLAN_CODES:
        return False
    return (
        bool(settings.get("checkout_enabled"))
        and bool(str(settings.get("payment_instructions") or "").strip())
        and bool(plan.get("is_active"))
        and bool(plan.get("billing_enabled"))
        and (plan.get("price_minor") or 0) > 0
    )


def _active_subscription_row(scope_type: str, target_id: int, connection=None):
    conn = connection or db()
    col = "user_id" if scope_type == "user" else "institute_id"
    if col == "user_id":
        return conn.execute(
            "SELECT * FROM subscriptions WHERE scope_type='user' AND user_id=? AND status='active' "
            "ORDER BY id DESC LIMIT 1",
            (target_id,),
        ).fetchone()
    return conn.execute(
        "SELECT * FROM subscriptions WHERE scope_type='institute' AND institute_id=? AND status='active' "
        "ORDER BY id DESC LIMIT 1",
        (target_id,),
    ).fetchone()


def _count_used_free_credits(user_id: int, cycle_start: datetime, now_dt: datetime, connection=None) -> int:
    conn = connection or db()
    stale_cutoff = now_dt - timedelta(seconds=RESERVATION_TTL_SECONDS)
    row = conn.execute(
        "SELECT COALESCE(SUM(requested_credits), 0) AS total "
        "FROM generation_requests "
        "WHERE user_id=? AND billing_mode='free_quota' AND cycle_start_at=? "
        "AND (status='committed' OR (status='reserved' AND created_at > ?))",
        (user_id, conn.ts(cycle_start), conn.ts(stale_cutoff)),
    ).fetchone()
    return int(row["total"] or 0)


def get_entitlement_status(user, *, institute_id: int | None = None, now: datetime | None = None, connection=None) -> dict:
    """Resolve authoritative server-side plan status, expiry, and Free quota."""
    conn = connection or db()
    now_dt = parse_utc(now) if now is not None else utc_now()
    tz_name = (user["timezone"] if "timezone" in user.keys() and user["timezone"] else "Asia/Karachi")
    anchor = parse_utc(user["free_cycle_anchor_at"] if "free_cycle_anchor_at" in user.keys() else None) or parse_utc(
        user["created_at"] if "created_at" in user.keys() else None
    ) or now_dt
    cycle_start, cycle_end = compute_free_cycle(anchor, now_dt)
    free_used = _count_used_free_credits(user["id"], cycle_start, now_dt, connection=conn)
    free_remaining = max(0, FREE_CYCLE_LIMIT - free_used)

    base_info = {
        "free_limit": FREE_CYCLE_LIMIT,
        "free_used": free_used,
        "free_remaining": free_remaining,
        "cycle_start_at": cycle_start,
        "cycle_end_at": cycle_end,
        "cycle_end_display": format_display_time(cycle_end, tz_name),
        "has_custom_branding": False,
        "expired_notice": None,
        "subscription_id": None,
        "expires_at": None,
        "expires_display": None,
        "remaining_days": 0,
    }

    # 1. Active Institute workspace with an active, non-expired Institute subscription.
    if institute_id is not None:
        membership = get_active_membership(user["id"], institute_id)
        if membership is not None:
            inst_sub = _active_subscription_row("institute", institute_id, connection=conn)
            if inst_sub is not None:
                exp = parse_utc(inst_sub["expires_at"])
                if exp and exp > now_dt:
                    return {
                        **base_info,
                        "mode": "institute",
                        "plan_code": INSTITUTE_PLAN_CODE,
                        "plan_name": "Institute Plan",
                        "unlimited": True,
                        "has_custom_branding": True,
                        "subscription_id": inst_sub["id"],
                        "expires_at": exp,
                        "expires_display": format_display_time(exp, tz_name),
                        "remaining_days": remaining_days_from(exp, now_dt),
                        "institute_id": institute_id,
                    }
                base_info["expired_notice"] = (
                    f"Institute membership expired on {format_display_time(exp, tz_name)}. "
                    "Reverted to personal plan rules."
                )

    # 2. Active Personal Premium Teacher subscription.
    personal_sub = _active_subscription_row("user", user["id"], connection=conn)
    if personal_sub is not None:
        exp = parse_utc(personal_sub["expires_at"])
        if exp and exp > now_dt:
            return {
                **base_info,
                "mode": "premium_teacher",
                "plan_code": PREMIUM_PLAN_CODE,
                "plan_name": "Premium",
                "unlimited": True,
                "has_custom_branding": True,
                "subscription_id": personal_sub["id"],
                "expires_at": exp,
                "expires_display": format_display_time(exp, tz_name),
                "remaining_days": remaining_days_from(exp, now_dt),
                "institute_id": institute_id,
            }
        base_info["expired_notice"] = (
            f"Premium membership expired on {format_display_time(exp, tz_name)}. "
            "Your account has automatically reverted to the Free plan; saved papers are preserved."
        )

    # 3. Default Free Plan.
    return {
        **base_info,
        "mode": "free_quota",
        "plan_code": FREE_PLAN_CODE,
        "plan_name": "Free Plan",
        "unlimited": False,
        "has_custom_branding": False,
        "institute_id": institute_id,
    }


def reserve_generation_credit(
    user,
    *,
    idempotency_key: str,
    requested_credits: int = 1,
    institute_id: int | None = None,
    now: datetime | None = None,
) -> dict:
    """Atomically reserve quota (or replay an already-committed idempotent request)."""
    key = str(idempotency_key or "").strip()[:120]
    if not key:
        raise ValueError("An idempotency key is required.")
    if not isinstance(requested_credits, int) or requested_credits < 1 or requested_credits > 10:
        raise ValueError("requested_credits must be between 1 and 10.")
    now_dt = parse_utc(now) if now is not None else utc_now()
    stale_cutoff = now_dt - timedelta(seconds=RESERVATION_TTL_SECONDS)

    with db().transaction():
        db().lock(f"quota:{user['id']}")

        existing = db().execute(
            "SELECT * FROM generation_requests WHERE user_id=? AND idempotency_key=?",
            (user["id"], key),
        ).fetchone()
        if existing is not None:
            if existing["status"] == "committed":
                return {
                    "replayed": True,
                    "request_id": existing["id"],
                    "billing_mode": existing["billing_mode"],
                    "result_token": existing["result_token"],
                    "result_json": existing["result_json"],
                }
            if existing["status"] == "reserved":
                created = parse_utc(existing["created_at"])
                if created and created > stale_cutoff:
                    raise DuplicateGenerationError("This generation request is already in progress.")
                # Stale crashed reservation — release it cleanly before rejecting reuse.
                db().execute(
                    "UPDATE generation_requests SET status='released', finalized_at=?, error_message='stale_timeout' WHERE id=?",
                    (db().ts(now_dt), existing["id"]),
                )
            raise DuplicateGenerationError("This generation request key was already used; please submit a fresh request.")

        # Reap any other stale reservations for this user.
        db().execute(
            "UPDATE generation_requests SET status='released', finalized_at=?, error_message='stale_timeout' "
            "WHERE user_id=? AND status='reserved' AND created_at <= ?",
            (db().ts(now_dt), user["id"], db().ts(stale_cutoff)),
        )

        entitlement = get_entitlement_status(user, institute_id=institute_id, now=now_dt, connection=db())
        mode = entitlement["mode"]
        if mode == "free_quota":
            if entitlement["free_used"] + requested_credits > FREE_CYCLE_LIMIT:
                raise QuotaExceededError(
                    f"Free plan limit reached ({entitlement['free_used']}/{FREE_CYCLE_LIMIT} papers used; "
                    f"{entitlement['free_remaining']} remaining, {requested_credits} required). "
                    f"Your allowance resets on {entitlement['cycle_end_display']}.",
                    entitlement,
                )

        row = db().execute(
            "INSERT INTO generation_requests("
            "user_id, institute_id, idempotency_key, cycle_start_at, cycle_end_at, "
            "requested_credits, consumed_credits, billing_mode, status, created_at"
            ") VALUES (?, ?, ?, ?, ?, ?, 0, ?, 'reserved', ?) RETURNING id",
            (
                user["id"],
                institute_id,
                key,
                db().ts(entitlement["cycle_start_at"]) if mode == "free_quota" else None,
                db().ts(entitlement["cycle_end_at"]) if mode == "free_quota" else None,
                requested_credits,
                mode,
                db().ts(now_dt),
            ),
        ).fetchone()
        return {
            "replayed": False,
            "request_id": row["id"],
            "billing_mode": mode,
            "entitlement": entitlement,
        }


def commit_generation_credit(request_id: int, *, result_token: str = "", result_json: str = ""):
    now_dt = utc_now()
    with db().transaction():
        db().execute(
            "UPDATE generation_requests "
            "SET status='committed', consumed_credits=requested_credits, "
            "result_token=?, result_json=?, finalized_at=? "
            "WHERE id=? AND status='reserved'",
            (result_token, result_json, db().ts(now_dt), request_id),
        )


def release_generation_credit(request_id: int, *, error_message: str = ""):
    now_dt = utc_now()
    with db().transaction():
        db().execute(
            "UPDATE generation_requests "
            "SET status='released', consumed_credits=0, error_message=?, finalized_at=? "
            "WHERE id=? AND status='reserved'",
            (str(error_message or "")[:300], db().ts(now_dt), request_id),
        )


# ----------------------------------------- Subscriptions & Manual Billing

def _activate_or_renew_subscription(
    *,
    scope_type: str,
    target_id: int,
    plan_code: str,
    source: str,
    actor_user_id: int,
    reason: str,
    duration_days: int = MEMBERSHIP_DAYS,
    seat_limit: int | None = None,
    payment_submission_id: int | None = None,
    now: datetime | None = None,
    connection=None,
) -> dict:
    """Create or early-renew a 30-day membership inside an existing transaction."""
    conn = connection or db()
    now_dt = parse_utc(now) if now is not None else utc_now()
    conn.lock(f"sub:{scope_type}:{target_id}")

    prev = _active_subscription_row(scope_type, target_id, connection=conn)
    if prev is not None:
        prev_exp = parse_utc(prev["expires_at"])
        if prev_exp and prev_exp > now_dt:
            # Early renewal stacks +duration_days onto the current expiry.
            conn.execute(
                "UPDATE subscriptions SET status='renewed', updated_at=? WHERE id=?",
                (conn.ts(now_dt), prev["id"]),
            )
            starts_at = parse_utc(prev["starts_at"]) or now_dt
            expires_at = prev_exp + timedelta(days=duration_days)
        else:
            conn.execute(
                "UPDATE subscriptions SET status='expired', updated_at=? WHERE id=?",
                (conn.ts(now_dt), prev["id"]),
            )
            starts_at = now_dt
            expires_at = now_dt + timedelta(days=duration_days)
    else:
        starts_at = now_dt
        expires_at = now_dt + timedelta(days=duration_days)

    user_id = target_id if scope_type == "user" else None
    inst_id = target_id if scope_type == "institute" else None
    row = conn.execute(
        "INSERT INTO subscriptions("
        "scope_type, user_id, institute_id, plan_code, status, starts_at, expires_at, "
        "seat_limit, source, payment_submission_id, granted_by_user_id, grant_reason, created_at, updated_at"
        ") VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
        (
            scope_type, user_id, inst_id, plan_code,
            conn.ts(starts_at), conn.ts(expires_at), seat_limit,
            source, payment_submission_id, actor_user_id,
            str(reason or "")[:300], conn.ts(now_dt), conn.ts(now_dt),
        ),
    ).fetchone()

    if scope_type == "institute" and seat_limit is not None:
        seat_int = int(seat_limit)
        if seat_int < 1 or seat_int > 500:
            raise ValueError("Institute seat limit must be between 1 and 500.")
        conn.execute(
            "UPDATE institutes SET seat_limit=?, updated_at=? WHERE id=?",
            (seat_int, conn.ts(now_dt), inst_id),
        )

    return {
        "id": row["id"],
        "scope_type": scope_type,
        "user_id": user_id,
        "institute_id": inst_id,
        "plan_code": plan_code,
        "starts_at": starts_at,
        "expires_at": expires_at,
        "source": source,
    }


def submit_manual_payment(
    *,
    user,
    plan_code: str,
    transaction_reference: str,
    paid_amount_major,
    payment_date_str: str,
    receipt_bytes: bytes,
    receipt_filename: str,
    institute_id: int | None = None,
    requested_seat_limit: int | None = None,
    payer_note: str = "",
) -> dict:
    """Create a pending manual payment submission with snapped pricing and private receipt."""
    plan = get_plan(plan_code)
    settings = get_billing_settings()
    if not is_checkout_ready(plan, settings):
        raise ValueError("Checkout is not enabled yet for this plan. Prices and payment instructions must be configured first.")

    institute_id = None
    requested_seat_limit = None

    raw_ref = str(transaction_reference or "").strip()
    norm_ref = normalize_reference(raw_ref)
    if len(norm_ref) < 4 or len(raw_ref) > 120:
        raise ValueError("Enter a valid transaction reference (4 to 120 characters).")

    paid_minor = parse_major_to_minor(paid_amount_major)
    if paid_minor != plan["price_minor"]:
        raise ValueError(f"Please enter the exact Premium price of {plan['price_display']}.")

    try:
        parsed_date = date.fromisoformat(str(payment_date_str or "").strip())
    except ValueError as exc:
        raise ValueError("Enter a valid payment date (YYYY-MM-DD).") from exc
    if parsed_date > utc_now().date() + timedelta(days=1):
        raise ValueError("Payment date cannot be in the future.")

    # Validate receipt magic bytes / format before acquiring DB lock or persisting files.
    validate_receipt_bytes(receipt_bytes, receipt_filename)
    now_dt = utc_now()

    with db().transaction():
        db().lock(f"payment-ref:{norm_ref}")
        db().lock(f"payment-owner:{user['id']}")
        pending = db().execute(
            "SELECT count(*) AS n FROM payment_submissions WHERE user_id=? "
            "AND status IN ('pending_review','needs_clarification')", (user["id"],),
        ).fetchone()
        if pending["n"] >= 3:
            raise ValueError("Please resolve outstanding payments before uploading more receipts.")
        dup = db().execute(
            "SELECT id, status FROM payment_submissions "
            "WHERE normalized_reference=? AND status IN ('pending_review', 'approved')",
            (norm_ref,),
        ).fetchone()
        if dup is not None:
            raise ValueError("This transaction reference has already been submitted or approved.")

        receipt_info = store_receipt(receipt_bytes, receipt_filename)

        row = db().execute(
            "INSERT INTO payment_submissions("
            "user_id, institute_id, plan_code, requested_seat_limit, "
            "snapshot_plan_name, snapshot_price_minor, snapshot_currency, "
            "transaction_reference, normalized_reference, paid_amount_minor, payment_date, payer_note, "
            "receipt_storage_key, receipt_filename, receipt_mime, receipt_size_bytes, receipt_sha256, "
            "status, created_at, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', ?, ?) RETURNING id",
            (
                user["id"], institute_id, plan_code, requested_seat_limit,
                plan["name"], plan["price_minor"], plan["currency"],
                raw_ref, norm_ref, paid_minor, parsed_date.isoformat(), str(payer_note or "").strip()[:500],
                receipt_info["storage_key"], receipt_info["filename"], receipt_info["mime"],
                receipt_info["size_bytes"], receipt_info["sha256"],
                db().ts(now_dt), db().ts(now_dt),
            ),
        ).fetchone()
        sub_id = row["id"]
        db().execute(
            "INSERT INTO payment_events(payment_submission_id, actor_user_id, event_type, note, created_at) "
            "VALUES (?, ?, 'submitted', ?, ?)",
            (sub_id, user["id"], f"Submitted ref {raw_ref}", db().ts(now_dt)),
        )
        record_audit_event(
            action="billing.payment_submitted",
            target_type="payment_submission",
            target_id=sub_id,
            actor_user_id=user["id"],
            institute_id=institute_id,
            metadata={"plan_code": plan_code, "snapshot_price_minor": plan["price_minor"],
                      "currency": plan["currency"], "paid_amount_minor": paid_minor,
                      "requested_seat_limit": requested_seat_limit},
            connection=db(),
        )
    return {"id": sub_id, "status": "pending_review", "snapshot_price_minor": plan["price_minor"], "currency": plan["currency"]}


def resubmit_payment_clarification(
    submission_id: int,
    *,
    user,
    note: str,
    transaction_reference: str | None = None,
    receipt_bytes: bytes | None = None,
    receipt_filename: str = "",
):
    clean_note = str(note or "").strip()
    if len(clean_note) < 3:
        raise ValueError("Provide clarification details before resubmitting.")
    if receipt_bytes:
        validate_receipt_bytes(receipt_bytes, receipt_filename)
    cleaned_ref = transaction_reference.strip()[:120] if (transaction_reference and transaction_reference.strip()) else None
    new_norm_ref = normalize_reference(cleaned_ref) if cleaned_ref else None
    if cleaned_ref is not None and len(new_norm_ref or "") < 4:
        raise ValueError("Enter a valid transaction reference.")
    now_dt = utc_now()

    with db().transaction():
        # Acquire payment-ref lock before payment:{id} in consistent order if ref changes.
        if new_norm_ref:
            db().lock(f"payment-ref:{new_norm_ref}")
        db().lock(f"payment:{submission_id}")
        sub = db().execute("SELECT * FROM payment_submissions WHERE id=?", (submission_id,)).fetchone()
        if sub is None or sub["user_id"] != user["id"]:
            raise KeyError(submission_id)
        if sub["status"] != "needs_clarification":
            raise ValueError("Only submissions marked 'needs clarification' can be resubmitted.")

        ref_to_use = sub["transaction_reference"]
        norm_to_use = sub["normalized_reference"]
        if cleaned_ref:
            ref_to_use = cleaned_ref
            norm_to_use = new_norm_ref
            dup = db().execute(
                "SELECT id FROM payment_submissions "
                "WHERE normalized_reference=? AND id<>? AND status IN ('pending_review', 'approved')",
                (norm_to_use, submission_id),
            ).fetchone()
            if dup is not None:
                raise ValueError("That transaction reference is already in use.")

        new_receipt = store_receipt(receipt_bytes, receipt_filename) if receipt_bytes else None

        if new_receipt:
            db().execute(
                "UPDATE payment_submissions SET status='pending_review', transaction_reference=?, "
                "normalized_reference=?, payer_note=?, receipt_storage_key=?, receipt_filename=?, "
                "receipt_mime=?, receipt_size_bytes=?, receipt_sha256=?, updated_at=? WHERE id=?",
                (
                    ref_to_use, norm_to_use, clean_note[:500],
                    new_receipt["storage_key"], new_receipt["filename"], new_receipt["mime"],
                    new_receipt["size_bytes"], new_receipt["sha256"],
                    db().ts(now_dt), submission_id,
                ),
            )
        else:
            db().execute(
                "UPDATE payment_submissions SET status='pending_review', transaction_reference=?, "
                "normalized_reference=?, payer_note=?, updated_at=? WHERE id=?",
                (ref_to_use, norm_to_use, clean_note[:500], db().ts(now_dt), submission_id),
            )
        db().execute(
            "INSERT INTO payment_events(payment_submission_id, actor_user_id, event_type, note, created_at) "
            "VALUES (?, ?, 'resubmitted', ?, ?)",
            (submission_id, user["id"], clean_note[:500], db().ts(now_dt)),
        )
        record_audit_event(
            action="billing.payment_resubmitted",
            target_type="payment_submission",
            target_id=submission_id,
            actor_user_id=user["id"],
            institute_id=sub["institute_id"],
            reason=clean_note[:200],
            connection=db(),
        )


def approve_payment_submission(submission_id: int, *, reviewer, reason: str = "", now: datetime | None = None) -> dict:
    """Atomically approve a pending manual payment and activate/renew membership exactly once."""
    now_dt = parse_utc(now) if now is not None else utc_now()
    clean_reason = str(reason or "Verified against bank/wallet record").strip()[:500]

    with db().transaction():
        db().lock(f"payment:{submission_id}")
        sub = db().execute("SELECT * FROM payment_submissions WHERE id=?", (submission_id,)).fetchone()
        if sub is None:
            raise KeyError(submission_id)
        if sub["status"] != "pending_review" or sub["approved_subscription_id"] is not None:
            raise DuplicateApprovalError(
                f"Payment submission #{submission_id} cannot be approved (current status: {sub['status']})."
            )

        scope_type = "institute" if sub["plan_code"] == INSTITUTE_PLAN_CODE else "user"
        target_id = sub["institute_id"] if scope_type == "institute" else sub["user_id"]
        if scope_type == "institute" and not target_id:
            raise ValueError("Institute Plan submission is missing an institute_id.")

        plan = get_plan(sub["plan_code"])
        duration = int(plan["duration_days"]) if plan else MEMBERSHIP_DAYS
        seat_limit = sub["requested_seat_limit"] or (plan["default_seat_limit"] if plan else None)

        created_sub = _activate_or_renew_subscription(
            scope_type=scope_type,
            target_id=target_id,
            plan_code=sub["plan_code"],
            source="manual_payment",
            actor_user_id=reviewer["id"],
            reason=clean_reason,
            duration_days=duration,
            seat_limit=seat_limit if scope_type == "institute" else None,
            payment_submission_id=submission_id,
            now=now_dt,
            connection=db(),
        )
        ack_no = f"ITX-ACK-{submission_id:06d}"
        db().execute(
            "UPDATE payment_submissions "
            "SET status='approved', reviewer_user_id=?, reviewed_at=?, decision_reason=?, "
            "approved_subscription_id=?, acknowledgement_no=?, updated_at=? "
            "WHERE id=? AND status='pending_review' AND approved_subscription_id IS NULL",
            (reviewer["id"], db().ts(now_dt), clean_reason, created_sub["id"], ack_no, db().ts(now_dt), submission_id),
        )
        db().execute(
            "INSERT INTO payment_events(payment_submission_id, actor_user_id, event_type, note, created_at) "
            "VALUES (?, ?, 'approved', ?, ?)",
            (submission_id, reviewer["id"], clean_reason, db().ts(now_dt)),
        )
        record_audit_event(
            action="billing.payment_approved",
            target_type="payment_submission",
            target_id=submission_id,
            actor_user_id=reviewer["id"],
            institute_id=sub["institute_id"],
            reason=clean_reason,
            metadata={"subscription_id": created_sub["id"], "plan_code": sub["plan_code"],
                      "acknowledgement_no": ack_no},
            connection=db(),
        )
    return {"submission_id": submission_id, "subscription": created_sub, "acknowledgement_no": ack_no}


def reject_or_clarify_payment(submission_id: int, *, reviewer, decision: str, reason: str):
    if decision not in ("rejected", "needs_clarification"):
        raise ValueError("Decision must be 'rejected' or 'needs_clarification'.")
    clean_reason = str(reason or "").strip()
    if len(clean_reason) < 3:
        raise ValueError("Provide a clear reason for rejection or clarification.")
    now_dt = utc_now()

    with db().transaction():
        db().lock(f"payment:{submission_id}")
        sub = db().execute("SELECT * FROM payment_submissions WHERE id=?", (submission_id,)).fetchone()
        if sub is None:
            raise KeyError(submission_id)
        if sub["status"] not in ("pending_review", "needs_clarification"):
            raise DuplicateApprovalError(f"Payment submission #{submission_id} is already finalized ({sub['status']}).")
        db().execute(
            "UPDATE payment_submissions SET status=?, reviewer_user_id=?, reviewed_at=?, "
            "decision_reason=?, updated_at=? WHERE id=?",
            (decision, reviewer["id"], db().ts(now_dt), clean_reason[:500], db().ts(now_dt), submission_id),
        )
        event_type = "rejected" if decision == "rejected" else "clarification_requested"
        db().execute(
            "INSERT INTO payment_events(payment_submission_id, actor_user_id, event_type, note, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (submission_id, reviewer["id"], event_type, clean_reason[:500], db().ts(now_dt)),
        )
        record_audit_event(
            action=f"billing.payment_{decision}",
            target_type="payment_submission",
            target_id=submission_id,
            actor_user_id=reviewer["id"],
            institute_id=sub["institute_id"],
            reason=clean_reason[:500],
            connection=db(),
        )


def _check_membership_target(actor, user):
    if ("platform_role" in actor.keys() and actor["platform_role"] == ROLE_PLATFORM_ADMIN
            and not can_modify_target_user(actor, user["platform_role"])):
        raise ValueError("Only a super administrator can manage this membership.")


def grant_complimentary_membership(
    *,
    scope_type: str,
    target_id: int,
    plan_code: str,
    actor,
    reason: str,
    duration_days: int = MEMBERSHIP_DAYS,
    seat_limit: int | None = None,
    now: datetime | None = None,
    expected_subscription_id: int | None = None,
) -> dict:
    """Grant an audited complimentary membership without fabricating a payment record."""
    if scope_type not in ("user", "institute"):
        raise ValueError("scope_type must be 'user' or 'institute'.")
    if plan_code not in PAID_PLAN_CODES:
        raise ValueError("Complimentary membership must target a paid plan.")
    if scope_type == "user" and plan_code != PREMIUM_PLAN_CODE:
        raise ValueError("User complimentary membership must use 'premium_teacher'.")
    if scope_type == "institute" and plan_code != INSTITUTE_PLAN_CODE:
        raise ValueError("Institute complimentary membership must use 'institute'.")
    clean_reason = str(reason or "").strip()
    if len(clean_reason) < 3:
        raise ValueError("Provide a reason for granting complimentary membership.")
    if not isinstance(duration_days, int) or not 1 <= duration_days <= 365:
        raise ValueError("Duration must be between 1 and 365 days.")

    with db().transaction():
        if scope_type == "user":
            db().lock(f"sub:user:{target_id}")
            exists = db().execute("SELECT id,status,platform_role FROM users WHERE id=?", (target_id,)).fetchone()
            if exists:
                _check_membership_target(actor, exists)
            if exists and exists["status"] != "active":
                raise ValueError("Activate the user account before granting Premium.")
            if expected_subscription_id is not None:
                current = _active_subscription_row("user", target_id)
                active_id = current["id"] if current and remaining_days_from(current["expires_at"], now) else 0
                if active_id != expected_subscription_id:
                    raise ValueError("Membership changed. Review the latest plan before trying again.")
        else:
            exists = db().execute("SELECT id FROM institutes WHERE id=?", (target_id,)).fetchone()
        if exists is None:
            raise KeyError(target_id)
        created = _activate_or_renew_subscription(
            scope_type=scope_type,
            target_id=target_id,
            plan_code=plan_code,
            source="complimentary",
            actor_user_id=actor["id"],
            reason=clean_reason,
            duration_days=duration_days,
            seat_limit=seat_limit if scope_type == "institute" else None,
            now=now,
            connection=db(),
        )
        record_audit_event(
            action="billing.complimentary_granted",
            target_type="subscription",
            target_id=created["id"],
            actor_user_id=actor["id"],
            institute_id=target_id if scope_type == "institute" else None,
            reason=clean_reason,
            metadata={"scope_type": scope_type, "target_id": target_id,
                      "plan_code": plan_code, "duration_days": duration_days},
            connection=db(),
        )
    return created


def revoke_subscription(subscription_id: int, *, actor, reason: str, expected_user_id: int | None = None) -> dict:
    """Revoke an active membership separately from user account suspension."""
    clean_reason = str(reason or "").strip()
    if len(clean_reason) < 3:
        raise ValueError("Provide a reason for revoking this membership.")
    now_dt = utc_now()
    with db().transaction():
        sub = db().execute("SELECT * FROM subscriptions WHERE id=?", (subscription_id,)).fetchone()
        if sub is None:
            raise KeyError(subscription_id)
        target_id = sub["institute_id"] if sub["scope_type"] == "institute" else sub["user_id"]
        db().lock(f"sub:{sub['scope_type']}:{target_id}")
        sub = db().execute("SELECT * FROM subscriptions WHERE id=?", (subscription_id,)).fetchone()
        if sub is None:
            raise KeyError(subscription_id)
        if sub["scope_type"] == "user":
            _check_membership_target(actor, db().execute(
                "SELECT platform_role FROM users WHERE id=?", (target_id,)
            ).fetchone())
        if expected_user_id is not None and (
            sub["scope_type"] != "user" or target_id != expected_user_id or not remaining_days_from(sub["expires_at"], now_dt)
        ):
            raise ValueError("Membership changed. Review the latest plan before trying again.")
        if sub["status"] != "active":
            raise ValueError("Only an active subscription can be revoked.")
        db().execute(
            "UPDATE subscriptions SET status='revoked', revoked_at=?, revoked_by_user_id=?, "
            "revoke_reason=?, updated_at=? WHERE id=?",
            (db().ts(now_dt), actor["id"], clean_reason[:500], db().ts(now_dt), subscription_id),
        )
        record_audit_event(
            action="billing.subscription_revoked",
            target_type="subscription",
            target_id=subscription_id,
            actor_user_id=actor["id"],
            institute_id=sub["institute_id"],
            reason=clean_reason[:500],
            metadata={"scope_type": sub["scope_type"], "user_id": sub["user_id"], "plan_code": sub["plan_code"]},
            connection=db(),
        )
    return {"id": subscription_id, "status": "revoked"}


def update_plan_config(
    *,
    code: str,
    price_major,
    currency: str,
    billing_enabled: bool,
    default_seat_limit: int | None,
    actor,
    reason: str = "",
):
    if code not in PAID_PLAN_CODES:
        raise ValueError("Only paid plans can have billing prices configured.")
    clean_currency = re.sub(r"[^A-Z]", "", str(currency or "PKR").upper())[:6] or "PKR"
    price_minor = None
    if price_major not in (None, ""):
        price_minor = parse_major_to_minor(price_major)
        if price_minor <= 0 and billing_enabled:
            raise ValueError("Enabled paid plans must have a price greater than zero.")
    elif billing_enabled:
        raise ValueError("Set a real price before enabling billing for this plan.")
    now_dt = utc_now()
    with db().transaction():
        db().execute(
            "UPDATE plans SET price_minor=?, currency=?, billing_enabled=?, default_seat_limit=?, "
            "updated_at=?, updated_by_user_id=? WHERE code=?",
            (price_minor, clean_currency, 1 if billing_enabled else 0,
             default_seat_limit if code == INSTITUTE_PLAN_CODE else None,
             db().ts(now_dt), actor["id"], code),
        )
        record_audit_event(
            action="billing.plan_updated",
            target_type="plan",
            target_id=code,
            actor_user_id=actor["id"],
            reason=reason or "Plan pricing/settings updated",
            metadata={"price_minor": price_minor, "currency": clean_currency, "billing_enabled": bool(billing_enabled)},
            connection=db(),
        )


def update_billing_settings(*, payment_instructions: str, support_contact: str, checkout_enabled: bool, actor, reason: str = ""):
    instructions = str(payment_instructions or "").strip()
    contact = str(support_contact or "").strip()[:200]
    if checkout_enabled and not instructions:
        raise ValueError("Enter real bank/wallet payment instructions before enabling checkout.")
    now_dt = utc_now()
    with db().transaction():
        db().execute(
            "UPDATE billing_settings SET payment_instructions=?, support_contact=?, checkout_enabled=?, "
            "updated_at=?, updated_by_user_id=? WHERE id=1",
            (instructions[:4000], contact, 1 if checkout_enabled else 0, db().ts(now_dt), actor["id"]),
        )
        record_audit_event(
            action="billing.settings_updated",
            target_type="billing_settings",
            target_id="1",
            actor_user_id=actor["id"],
            reason=reason or "Billing settings updated",
            metadata={"checkout_enabled": bool(checkout_enabled), "has_instructions": bool(instructions)},
            connection=db(),
        )


def _decorate_submission(row) -> dict:
    item = dict(row)
    item["snapshot_price_display"] = format_price(item["snapshot_price_minor"], item["snapshot_currency"])
    item["paid_amount_display"] = format_price(item["paid_amount_minor"], item["snapshot_currency"])
    item["created_display"] = format_display_time(item["created_at"])
    item["reviewed_display"] = format_display_time(item["reviewed_at"])
    return item


def list_user_payments(user_id: int) -> list[dict]:
    rows = db().execute(
        "SELECT p.*, i.name AS institute_name "
        "FROM payment_submissions p "
        "LEFT JOIN institutes i ON i.id = p.institute_id "
        "WHERE p.user_id=? ORDER BY p.id DESC LIMIT 100",
        (user_id,),
    ).fetchall()
    return [_decorate_submission(r) for r in rows]


def list_admin_payments(status_filter: str = "") -> list[dict]:
    clean = str(status_filter or "").strip()
    rows = db().execute(
        "SELECT p.*, u.name AS user_name, u.email AS user_email, i.name AS institute_name "
        "FROM payment_submissions p "
        "JOIN users u ON u.id = p.user_id "
        "LEFT JOIN institutes i ON i.id = p.institute_id "
        "WHERE (? = '' OR p.status = ?) "
        "ORDER BY CASE p.status WHEN 'pending_review' THEN 0 WHEN 'needs_clarification' THEN 1 ELSE 2 END, p.id DESC "
        "LIMIT 200",
        (clean, clean),
    ).fetchall()
    return [_decorate_submission(r) for r in rows]


def list_active_subscriptions() -> list[dict]:
    now_dt = utc_now()
    rows = db().execute(
        "SELECT s.*, u.email AS user_email, u.name AS user_name, i.name AS institute_name "
        "FROM subscriptions s "
        "LEFT JOIN users u ON u.id = s.user_id "
        "LEFT JOIN institutes i ON i.id = s.institute_id "
        "WHERE s.status='active' ORDER BY s.id DESC LIMIT 200"
    ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        exp = parse_utc(item["expires_at"])
        item["starts_display"] = format_display_time(item["starts_at"])
        item["expires_display"] = format_display_time(exp)
        item["remaining_days"] = remaining_days_from(exp, now_dt)
        item["is_expired_now"] = bool(exp and exp <= now_dt)
        out.append(item)
    return out
