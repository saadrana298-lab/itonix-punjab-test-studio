"""User billing dashboard, manual payment submission, acknowledgements, and private receipts."""

from io import BytesIO

from flask import (Blueprint, abort, g, jsonify, redirect, render_template,
                   request, send_file, url_for)

from .billing import (
    format_price,
    get_billing_settings,
    get_entitlement_status,
    get_plans,
    is_checkout_ready,
    list_user_payments,
    resubmit_payment_clarification,
    submit_manual_payment,
)
from .database import INTEGRITY_ERRORS, db
from .institutes import get_active_membership
from .permissions import BILLING_ADMIN_ROLES, INSTITUTE_ROLE_OWNER, has_platform_role
from .receipts import read_receipt
from .time_utils import format_display_time

billing_bp = Blueprint("billing", __name__)
billing_api_bp = Blueprint("billing_api", __name__)


def _active_inst_id():
    inst = (getattr(g, "workspace", None) or {}).get("institute")
    return inst["institute_id"] if inst else None


def _can_access_payment(sub_row) -> bool:
    if sub_row["user_id"] == g.user["id"]:
        return True
    if has_platform_role(g.user, BILLING_ADMIN_ROLES):
        return True
    if sub_row["institute_id"] is not None:
        m = get_active_membership(g.user["id"], sub_row["institute_id"])
        if m is not None and m["role"] == INSTITUTE_ROLE_OWNER:
            return True
    return False


# ----------------------------------------------------------- HTML routes

@billing_bp.get("")
@billing_bp.get("/")
def dashboard():
    entitlement = get_entitlement_status(g.user, institute_id=_active_inst_id())
    plans = get_plans()
    settings = get_billing_settings()
    for p in plans:
        p["checkout_ready"] = is_checkout_ready(p, settings)
    owned_institutes = [m for m in g.memberships if m["role"] == INSTITUTE_ROLE_OWNER]
    payments = list_user_payments(g.user["id"])
    any_checkout_ready = any(p["checkout_ready"] for p in plans)
    return render_template(
        "billing.html",
        entitlement=entitlement,
        plans=plans,
        settings=settings,
        any_checkout_ready=any_checkout_ready,
        owned_institutes=owned_institutes,
        payments=payments,
        message=request.args.get("message"),
        error=request.args.get("error"),
    )


@billing_bp.post("/submit")
def submit_payment_route():
    upload = request.files.get("receipt")
    receipt_bytes = upload.read() if upload else b""
    receipt_name = upload.filename if upload else ""
    inst_raw = (request.form.get("institute_id") or "").strip()
    inst_id = int(inst_raw) if inst_raw.isdigit() else None
    seats_raw = (request.form.get("requested_seat_limit") or "").strip()
    try:
        requested_seats = int(seats_raw) if seats_raw else None
    except ValueError:
        return redirect(url_for("billing.dashboard", error="Requested seat limit must be a whole number between 1 and 500."))
    try:
        submit_manual_payment(
            user=g.user,
            plan_code=request.form.get("plan_code", ""),
            transaction_reference=request.form.get("transaction_reference", ""),
            paid_amount_major=request.form.get("paid_amount", ""),
            payment_date_str=request.form.get("payment_date", ""),
            receipt_bytes=receipt_bytes,
            receipt_filename=receipt_name,
            institute_id=inst_id,
            requested_seat_limit=requested_seats,
            payer_note=request.form.get("payer_note", ""),
        )
    except PermissionError as exc:
        abort(403, str(exc))
    except (ValueError, *INTEGRITY_ERRORS) as exc:
        return redirect(url_for("billing.dashboard", error=str(exc)))
    return redirect(url_for(
        "billing.dashboard",
        message="Payment submitted for manual review. Membership activates only after verification against bank/wallet records.",
    ))


@billing_bp.post("/payments/<int:submission_id>/clarify")
def clarify_payment_route(submission_id):
    upload = request.files.get("receipt")
    receipt_bytes = upload.read() if (upload and upload.filename) else None
    receipt_name = upload.filename if upload else ""
    try:
        resubmit_payment_clarification(
            submission_id,
            user=g.user,
            note=request.form.get("note", ""),
            transaction_reference=request.form.get("transaction_reference"),
            receipt_bytes=receipt_bytes,
            receipt_filename=receipt_name,
        )
    except KeyError:
        abort(404)
    except (ValueError, *INTEGRITY_ERRORS) as exc:
        return redirect(url_for("billing.dashboard", error=str(exc)))
    return redirect(url_for("billing.dashboard", message="Clarification submitted for review."))


@billing_bp.get("/receipts/<int:submission_id>")
def download_receipt(submission_id):
    sub = db().execute("SELECT * FROM payment_submissions WHERE id=?", (submission_id,)).fetchone()
    if sub is None:
        abort(404)
    if not _can_access_payment(sub):
        abort(403, "You are not authorized to access this payment receipt.")
    try:
        data = read_receipt(sub["receipt_storage_key"])
    except KeyError:
        abort(404)
    return send_file(
        BytesIO(data),
        mimetype=sub["receipt_mime"],
        as_attachment=True,
        download_name=sub["receipt_filename"],
    )


@billing_bp.get("/payments/<int:submission_id>/acknowledgement")
def payment_acknowledgement(submission_id):
    sub = db().execute(
        "SELECT p.*, u.name AS payer_name, u.email AS payer_email, i.name AS institute_name "
        "FROM payment_submissions p "
        "JOIN users u ON u.id = p.user_id "
        "LEFT JOIN institutes i ON i.id = p.institute_id "
        "WHERE p.id=?",
        (submission_id,),
    ).fetchone()
    if sub is None:
        abort(404)
    if not _can_access_payment(sub):
        abort(403, "You are not authorized to view this payment acknowledgement.")
    if sub["status"] != "approved":
        abort(400, "Payment acknowledgements are only available for approved payments.")
    item = dict(sub)
    item["snapshot_price_display"] = format_price(item["snapshot_price_minor"], item["snapshot_currency"])
    item["paid_amount_display"] = format_price(item["paid_amount_minor"], item["snapshot_currency"])
    item["created_display"] = format_display_time(item["created_at"])
    item["reviewed_display"] = format_display_time(item["reviewed_at"])
    return render_template("acknowledgement.html", payment=item)


# ------------------------------------------------------------ JSON API

@billing_api_bp.get("/status")
def api_status():
    ent = get_entitlement_status(g.user, institute_id=_active_inst_id())
    settings = get_billing_settings()
    plans = get_plans()
    for p in plans:
        p["checkout_ready"] = is_checkout_ready(p, settings)
    return jsonify({
        "entitlement": {
            "mode": ent["mode"],
            "plan_code": ent["plan_code"],
            "plan_name": ent["plan_name"],
            "unlimited": ent["unlimited"],
            "free_limit": ent["free_limit"],
            "free_used": ent["free_used"],
            "free_remaining": ent["free_remaining"],
            "cycle_end_display": ent["cycle_end_display"],
            "expires_display": ent["expires_display"],
            "remaining_days": ent["remaining_days"],
            "has_custom_branding": ent["has_custom_branding"],
        },
        "checkout_enabled": bool(settings.get("checkout_enabled")),
        "plans": plans,
    })


@billing_api_bp.get("/payments")
def api_my_payments():
    return jsonify({"payments": list_user_payments(g.user["id"])})


@billing_api_bp.post("/payments")
def api_submit_payment():
    upload = request.files.get("receipt")
    receipt_bytes = upload.read() if upload else b""
    receipt_name = upload.filename if upload else ""
    inst_raw = (request.form.get("institute_id") or "").strip()
    inst_id = int(inst_raw) if inst_raw.isdigit() else None
    seats_raw = (request.form.get("requested_seat_limit") or "").strip()
    try:
        requested_seats = int(seats_raw) if seats_raw else None
    except ValueError:
        return jsonify(error="Requested seat limit must be a whole number between 1 and 500."), 400
    try:
        result = submit_manual_payment(
            user=g.user,
            plan_code=request.form.get("plan_code", ""),
            transaction_reference=request.form.get("transaction_reference", ""),
            paid_amount_major=request.form.get("paid_amount", ""),
            payment_date_str=request.form.get("payment_date", ""),
            receipt_bytes=receipt_bytes,
            receipt_filename=receipt_name,
            institute_id=inst_id,
            requested_seat_limit=requested_seats,
            payer_note=request.form.get("payer_note", ""),
        )
    except PermissionError as exc:
        return jsonify(error=str(exc)), 403
    except (ValueError, *INTEGRITY_ERRORS) as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(payment=result), 201


@billing_api_bp.post("/payments/<int:submission_id>/clarify")
def api_clarify_payment(submission_id):
    upload = request.files.get("receipt")
    receipt_bytes = upload.read() if (upload and upload.filename) else None
    receipt_name = upload.filename if upload else ""
    note = request.form.get("note") if request.form else (request.get_json(silent=True) or {}).get("note", "")
    ref = request.form.get("transaction_reference") if request.form else (request.get_json(silent=True) or {}).get("transaction_reference")
    try:
        resubmit_payment_clarification(
            submission_id,
            user=g.user,
            note=note,
            transaction_reference=ref,
            receipt_bytes=receipt_bytes,
            receipt_filename=receipt_name,
        )
    except KeyError:
        return jsonify(error="Submission not found."), 404
    except (ValueError, *INTEGRITY_ERRORS) as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(status="pending_review")
