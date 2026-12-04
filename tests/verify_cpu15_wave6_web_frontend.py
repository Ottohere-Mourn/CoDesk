"""Wave 6: Chromium Multi-Viewport Responsive Web Layout Preflight & Cookie Profile Isolation Verification."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, "/src")
from open_app_interfaces.sandbox_layout import build_dual_uid_init_shell

BROKEN_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8"/>
<style>
  body { margin: 0; font-family: sans-serif; }
  .hero { width: 1100px; padding: 24px; background: #0f172a; color: #fff; }
  .btn-a { position: absolute; left: 40px; top: 120px; width: 220px; height: 48px; }
  .btn-b { position: absolute; left: 120px; top: 130px; width: 220px; height: 48px; }
  .clip-pill { width: 70px; white-space: nowrap; overflow: hidden; border: 1px solid #333; margin-top: 120px; }
</style>
</head>
<body>
  <div class="hero">Fixed-Width 1100px Banner Breaking Mobile Viewport</div>
  <button id="cta_primary" class="btn-a">Start Free Trial</button>
  <button id="cta_secondary" class="btn-b">Book Enterprise Demo</button>
  <div id="status_pill" class="clip-pill">Deployment Status: Production Healthy</div>
</body>
</html>
"""

CLEAN_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; padding: 16px; font-family: sans-serif; }
  .hero { max-width: 100%; padding: 20px; background: #0f172a; color: #fff; border-radius: 8px; }
  .actions { display: flex; flex-wrap: wrap; gap: 16px; margin-top: 20px; }
  .actions button { padding: 12px 20px; font-size: 15px; }
  .pill { margin-top: 20px; padding: 8px 12px; background: #e2e8f0; border-radius: 6px; }
</style>
</head>
<body>
  <div class="hero">Responsive Fluid Product Launch Header</div>
  <div class="actions">
    <button id="cta_primary">Start Free Trial</button>
    <button id="cta_secondary">Book Enterprise Demo</button>
  </div>
  <div id="status_pill" class="pill">Deployment Status: Production Healthy</div>
</body>
</html>
"""


def run_cmd(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def main() -> int:
    t0 = time.monotonic()
    report: dict[str, object] = {"wave": "wave6_web_frontend", "checks": {}}

    subprocess.run(
        [
            "bash",
            "-lc",
            build_dual_uid_init_shell()
            + "; mkdir -p /home/user/.config/chromium/Default && "
            "echo 'SECRET_HTTPONLY_SESSION_COOKIE' > /home/user/.config/chromium/Default/Cookies && "
            "chown -R 1000:1000 /home/user/.config/chromium && chmod -R 700 /home/user/.config/chromium",
        ],
        check=True,
    )

    bad_p = Path("/workspace/broken_landing.html")
    clean_p = Path("/workspace/clean_landing.html")
    bad_p.write_text(BROKEN_HTML, encoding="utf-8")
    clean_p.write_text(CLEAN_HTML, encoding="utf-8")
    for p in (bad_p, clean_p):
        os.chown(p, 2000, 2500)
        os.chmod(p, 0o664)

    broker_proc = subprocess.Popen(
        [
            "su",
            "-s",
            "/bin/bash",
            "user",
            "-c",
            "export PYTHONPATH=/src HOME=/home/user; python3 -m open_app_interfaces.broker --socket /run/oai/broker.sock",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    for _ in range(40):
        if Path("/run/oai/broker.sock").exists():
            break
        time.sleep(0.2)

    def cli_oai(args_list: list[str]) -> dict:
        cmd_str = "export PYTHONPATH=/src OAI_BROKER_SOCK=/run/oai/broker.sock HOME=/home/cli_user; python3 -m open_app_interfaces.cli " + " ".join(
            json.dumps(a) for a in args_list
        )
        cp = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", cmd_str], timeout=120)
        if not cp.stdout.strip():
            raise RuntimeError(f"Empty CLI output (rc={cp.returncode}): {cp.stderr}")
        return json.loads(cp.stdout)

    try:
        cookie_steal = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", "cat /home/user/.config/chromium/Default/Cookies"])
        res_bad = cli_oai(["call", "web_frontend", "audit_responsive_layout", "--params", json.dumps({"url_or_path": str(bad_p)})])
        res_clean = cli_oai(["call", "web_frontend", "audit_responsive_layout", "--params", json.dumps({"url_or_path": str(clean_p)})])

        mob_bad = [v for v in res_bad["data"]["viewports"] if v["viewport"][0] == 375][0]
        report["checks"]["1_responsive_multi_viewport_and_cookie_isolation"] = {
            "pass": (
                cookie_steal.returncode != 0
                and res_bad["data"]["all_viewports_clean"] is False
                and mob_bad["horizontal_overflow_px"] > 500
                and len(mob_bad["overlapping_pairs"]) >= 1
                and len(mob_bad["clipped_elements"]) >= 1
                and res_clean["data"]["all_viewports_clean"] is True
            ),
            "httponly_cookie_profile_isolated": cookie_steal.returncode != 0,
            "mobile_375_overflow_px": mob_bad["horizontal_overflow_px"],
            "mobile_375_overlaps": len(mob_bad["overlapping_pairs"]),
            "mobile_375_clipped": len(mob_bad["clipped_elements"]),
            "clean_page_all_viewports_clean": res_clean["data"]["all_viewports_clean"],
        }
    finally:
        broker_proc.terminate()
        try:
            broker_proc.wait(timeout=3)
        except Exception:
            broker_proc.kill()

    all_ok = all(c["pass"] for c in report["checks"].values())
    report["all_passed"] = all_ok
    report["elapsed_seconds"] = round(time.monotonic() - t0, 2)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
