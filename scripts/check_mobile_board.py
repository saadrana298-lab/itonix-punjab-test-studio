"""Standalone Playwright Android touch regression check for board2027."""

from __future__ import annotations

import functools
import http.server
import json
import pathlib
import socketserver
import threading
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "src" / "punjab_test_studio" / "web" / "static"

SYNTHETIC_BANK = [
    {
        "id": "ps-mcq-1",
        "subject": "Pakistan Studies",
        "kind": "mcq",
        "unit": 1,
        "state": "Practice",
        "en": {
            "question": "Synthetic EN MCQ 1: When was the Lahore Resolution passed?",
            "options": ["1940", "1947", "1956", "1962"],
            "answer": "1940",
        },
        "urdu": {
            "question": "مصنوعی اردو سوال 1: قرارداد لاہور کب منظور ہوئی؟",
            "options": ["1940", "1947", "1956", "1962"],
            "answer": "1940",
        },
    },
    {
        "id": "ps-short-1",
        "subject": "Pakistan Studies",
        "kind": "short",
        "unit": 2,
        "state": "In scope",
        "en": {
            "question": "Synthetic EN Short 1: Define ideology.",
            "answer": "A set of shared beliefs and ideals.",
        },
        "urdu": {
            "question": "مصنوعی اردو مختصر سوال 1: نظریہ کی تعریف کریں۔",
            "answer": "مشترکہ عقائد اور اصولوں کا مجموعہ۔",
        },
    },
]


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


def _start_static_server() -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(_QuietHandler, directory=str(STATIC_DIR))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def _assert_no_horizontal_overflow(page, label: str) -> None:
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth > document.documentElement.clientWidth"
    )
    assert not overflow, f"Horizontal overflow detected in {label}"


def run_checks() -> None:
    server, port = _start_static_server()
    base_url = f"http://127.0.0.1:{port}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(
                viewport={"width": 360, "height": 800},
                device_scale_factor=2,
                is_mobile=True,
                has_touch=True,
                user_agent=(
                    "Mozilla/5.0 (Linux; Android 13; Pixel 7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Mobile Safari/537.36"
                ),
            )
            page = context.new_page()
            page.on("dialog", lambda dialog: dialog.accept())

            def _route_handler(route) -> None:
                url = route.request.url
                if url.endswith("/patterns/grade-10-2027.json"):
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({"data": SYNTHETIC_BANK}),
                    )
                elif url.startswith(base_url):
                    route.continue_()
                else:
                    route.abort()

            page.route("**/*", _route_handler)
            page.goto(f"{base_url}/board2027.html", wait_until="networkidle")

            # Portrait phone width checks
            _assert_no_horizontal_overflow(page, "portrait (360x800)")
            first_entry = page.locator(".entry").first
            assert "Synthetic EN MCQ 1" in first_entry.inner_text(), (
                "Expected mocked English question to load automatically"
            )

            # Print must be disabled when slots are empty (shortage)
            assert page.locator("#print").is_disabled(), (
                "Print button should be disabled when paper has empty slots"
            )

            # Tap controls: details summary and answer key checkbox
            page.locator("details summary").tap()
            assert page.locator("details").get_attribute("open") is not None
            page.locator("#key").tap()
            assert page.locator("body").evaluate("el => el.classList.contains('show')")

            # Change language to Urdu and tap Rebuild
            page.select_option("#lang", "urdu")
            page.locator("#build").tap()
            assert "مصنوعی اردو سوال 1" in first_entry.inner_text(), (
                "Expected Urdu question after switching language and rebuilding"
            )

            # Landscape phone width checks
            page.set_viewport_size({"width": 800, "height": 360})
            _assert_no_horizontal_overflow(page, "landscape (800x360)")

            # Edit a question via touch tap and keyboard input
            first_entry.tap()
            page.keyboard.type(" [edited]")
            assert "[edited]" in first_entry.inner_text(), (
                "Expected edited text in question slot"
            )
            page.locator("#key").tap()
            assert "Edited — review the answer manually" in page.locator(".solution").first.inner_text()

            browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    run_checks()
    print("OK: mobile board2027 touch regression checks passed.")
