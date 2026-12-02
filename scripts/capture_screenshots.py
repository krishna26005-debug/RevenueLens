"""Capture real screenshots of a running RevenueLens app (dev tool, needs Playwright).

Usage:
    pip install playwright && python -m playwright install chromium
    streamlit run app/app.py --server.port 8599       # in another terminal
    python scripts/capture_screenshots.py --url http://localhost:8599 --out docs/screenshots
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PAGES = {"overview": "", **{n: n for n in ["retention", "segments", "revenue", "prediction",
                                         "campaign", "live", "methodology"]}}


def main(argv=None) -> int:
    from playwright.sync_api import sync_playwright

    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8599")
    ap.add_argument("--out", default="docs/screenshots")
    ap.add_argument("--pages", nargs="*", default=list(PAGES))
    ap.add_argument("--full", action="store_true", help="full-page screenshots")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--no-click", action="store_true")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": args.width, "height": args.height}, device_scale_factor=1)
        page.on("console", lambda m: errors.append(f"{m.type}: {m.text}") if m.type == "error" else None)
        for name in args.pages:
            page.goto(f"{args.url}/{PAGES[name]}", wait_until="networkidle")
            page.wait_for_selector('.rl-title', timeout=90000)
            page.wait_for_function("!document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=90000)
            page.wait_for_timeout(5000 if name != "live" else 3000)
            if name == "live" and not args.no_click:
                page.get_by_role("button", name="Start replay").first.click()
                page.wait_for_timeout(9000)
            exc = page.locator('[data-testid="stException"]').count()
            page.screenshot(path=str(out / f"{name}.png"), full_page=args.full)
            print(f"{name}: saved ({'EXCEPTION SHOWN' if exc else 'ok'})")
        browser.close()
    for e in errors[:20]:
        print("console", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
