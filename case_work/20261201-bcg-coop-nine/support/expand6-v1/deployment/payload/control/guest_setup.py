#!/usr/bin/env python3
"""Guest-only Chrome bootstrap and browser rendering smoke, run before Actors."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import time

from PIL import Image


def _image_metrics(path: Path) -> dict | None:
    """Return metrics only after a complete, decodable PNG has landed."""
    if not path.is_file() or path.stat().st_size < 4096:
        return None
    try:
        with Image.open(path) as image:
            image.load()
            sample = image.convert("RGB").resize((80, 45))
            pixels = list(sample.getdata())
            return {
                "width": image.width,
                "height": image.height,
                "sampled_color_count": len(set(pixels)),
                "sampled_nonwhite_pixels": sum(1 for r, g, b in pixels if min(r, g, b) < 245),
            }
    except (OSError, ValueError):
        # Chrome may still be writing the PNG. Keep polling until it becomes
        # decodable or the bounded render deadline expires.
        return None


def _stop_chrome_group(proc: subprocess.Popen) -> None:
    """Do not leave a hung Chrome renderer behind in this Guest."""
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=4)


def _render_screenshot(cmd: list[str], png: Path, log_path: Path, timeout_sec: int = 150):
    """Wait for a validated rendered PNG, not merely Chrome's exit status.

    Some Guest Chrome builds keep the headless browser process alive after the
    screenshot has been flushed (DBus/no-reply warnings). A complete validated
    image is authoritative evidence of rendering; terminate that isolated
    process group after capture rather than misclassifying the page as blank.
    """
    started = time.monotonic()
    deadline = started + timeout_sec
    previous_size = -1
    stable_since = None
    exit_since = None
    with log_path.open("wb") as browser_log:
        proc = subprocess.Popen(cmd, stdout=browser_log, stderr=subprocess.STDOUT,
                                start_new_session=True)
        while True:
            now = time.monotonic()
            code = proc.poll()
            if code is None:
                exit_since = None
            elif exit_since is None:
                exit_since = now

            try:
                size = png.stat().st_size if png.is_file() else 0
            except OSError:
                size = 0
            if size > 4096 and size == previous_size:
                if stable_since is None:
                    stable_since = now
                elif now - stable_since >= 0.8:
                    metrics = _image_metrics(png)
                    if metrics is not None:
                        hung_after_capture = proc.poll() is None
                        if hung_after_capture:
                            _stop_chrome_group(proc)
                        else:
                            proc.wait(timeout=1)
                        return metrics, int(proc.returncode or 0), hung_after_capture
            else:
                previous_size = size
                stable_since = None

            if exit_since is not None and now - exit_since >= 3:
                _stop_chrome_group(proc)
                raise RuntimeError(f"Chrome exited without a complete screenshot (rc={code}, size={size})")
            if now >= deadline:
                _stop_chrome_group(proc)
                raise TimeoutError(f"No complete screenshot within {timeout_sec}s (size={size}, rc={code})")
            time.sleep(0.25)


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
            "--window-size=1280,800", "--run-all-compositor-stages-before-draw",
            "--user-data-dir=" + str(profile),
            "--screenshot=" + str(png), url,
        ]
        log_path = out / (case_id + ".chrome.log")
        try:
            metrics, chrome_returncode, hung_after_capture = _render_screenshot(cmd, png, log_path)
        except (OSError, RuntimeError, TimeoutError) as exc:
            browser_log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
            category = "RENDER_TIMEOUT" if isinstance(exc, TimeoutError) else "RENDER_FAILED"
            raise SystemExit(f"{category} {case_id}: {type(exc).__name__}: {exc}; browser log tail: {browser_log[-3500:]}") from exc
        log = log_path.read_text(encoding="utf-8", errors="replace")[-20000:]
        color_count = metrics["sampled_color_count"]
        if metrics["width"] < 1024 or metrics["height"] < 700 or color_count < 8:
            raise SystemExit(f"RENDER_BLANK_OR_WRONG_SIZE {case_id} size={metrics['width']}x{metrics['height']} color_count={color_count}; browser log tail: {log[-3500:]}")
        if metrics["sampled_nonwhite_pixels"] < 36:
            raise SystemExit(f"RENDER_EFFECTIVELY_WHITE {case_id} nonwhite={metrics['sampled_nonwhite_pixels']}; browser log tail: {log[-3500:]}")
        fatal_markers = ("Uncaught SyntaxError", "Uncaught ReferenceError", "Uncaught TypeError",
                         "Uncaught Error", "ERROR:CONSOLE", "SEVERE:")
        fatal = [marker for marker in fatal_markers if marker.lower() in log.lower()]
        if fatal:
            raise SystemExit(f"FATAL_JS_OR_CONSOLE_ERROR {case_id}: {fatal}")
        results.append({"case_id": case_id, "url": url, "rendered": True,
                        **metrics, "chrome_returncode": chrome_returncode,
                        "browser_process_hung_after_capture": hung_after_capture,
                        "fatal_console_markers": fatal})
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
