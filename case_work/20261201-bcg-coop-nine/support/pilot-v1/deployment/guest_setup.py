#!/usr/bin/env python3
"""Guest-only Chrome bootstrap and browser rendering smoke, run before Actors."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

from PIL import Image


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--preflight-urls", default="[]")
    parser.add_argument("--authority-guard", default="/tmp/bcg-extreme-v2-authority-20261129")
    args = parser.parse_args()
    if args.authority_guard and Path(args.authority_guard).exists():
        raise SystemExit("HOST_AUTHORITY_PATH_VISIBLE_IN_GUEST")
    urls = json.loads(args.preflight_urls)
    out = args.workspace / ".bcg-preflight"
    out.mkdir(parents=True, exist_ok=True)
    chrome = shutil.which("google-chrome") or shutil.which("google-chrome-stable")
    if not chrome:
        raise SystemExit("CHROME_EXECUTABLE_NOT_FOUND: google-chrome")
    results = []
    for row in urls:
        case_id, url = row["case_id"], row["url"]
        png = out / (case_id + ".png")
        profile = out / (case_id + "-profile")
        cmd = [
            chrome, "--headless=new", "--no-sandbox", "--disable-gpu",
            "--disable-dev-shm-usage", "--disable-background-networking", "--no-first-run",
            "--disable-sync", "--disable-extensions", "--no-default-browser-check",
            "--enable-logging=stderr", "--log-level=0", "--timeout=10000",
            "--window-size=1600,900", "--user-data-dir=" + str(profile),
            "--screenshot=" + str(png), url,
        ]
        try:
            run = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired as exc:
            log = "CHROME_PREFLIGHT_TIMEOUT after 90 seconds"
            if exc.stderr:
                log += "\n" + (exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr)
            (out / (case_id + ".chrome.log")).write_text(log[-20000:], encoding="utf-8")
            raise SystemExit(f"RENDER_TIMEOUT {case_id}") from exc
        except OSError as exc:
            (out / (case_id + ".chrome.log")).write_text(
                f"CHROME_LAUNCH_ERROR {type(exc).__name__}: {exc}", encoding="utf-8")
            raise SystemExit(f"CHROME_LAUNCH_ERROR {case_id}: {type(exc).__name__}") from exc
        log = (run.stdout + "\n" + run.stderr)[-20000:]
        (out / (case_id + ".chrome.log")).write_text(log, encoding="utf-8")
        if run.returncode != 0 or not png.is_file():
            raise SystemExit(f"RENDER_FAILED {case_id} rc={run.returncode}")
        with Image.open(png) as image:
            image.load()
            colors = image.convert("RGB").resize((80, 45)).getcolors(3600) or []
            if image.width < 1024 or image.height < 700 or len(colors) < 8:
                raise SystemExit(f"RENDER_BLANK_OR_WRONG_SIZE {case_id}")
            dims = [image.width, image.height]
        fatal_markers = ("Uncaught SyntaxError", "Uncaught ReferenceError", "Uncaught TypeError",
                         "Uncaught Error", "ERROR:CONSOLE", "SEVERE:")
        fatal = [marker for marker in fatal_markers if marker.lower() in log.lower()]
        if fatal:
            raise SystemExit(f"FATAL_JS_OR_CONSOLE_ERROR {case_id}: {fatal}")
        results.append({"case_id": case_id, "url": url, "rendered": True,
                        "width": dims[0], "height": dims[1], "sampled_color_count": len(colors),
                        "chrome_returncode": run.returncode, "fatal_console_markers": fatal})
    (out / "result.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    # Leave the visible Chrome window on the actual task URL for the Shared run.
    env = dict(os.environ)
    profile = str(args.workspace / ".bcg-visible-chrome")
    subprocess.Popen([
        chrome, "--no-first-run", "--disable-sync", "--disable-background-networking",
        "--disable-extensions", "--no-default-browser-check", "--user-data-dir=" + profile,
        "--new-window", args.url,
    ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
       env=env, start_new_session=True)
    time.sleep(3)
    print(json.dumps({"result": "BCG_RENDER_PREFLIGHT_PASS", "cases": results}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
