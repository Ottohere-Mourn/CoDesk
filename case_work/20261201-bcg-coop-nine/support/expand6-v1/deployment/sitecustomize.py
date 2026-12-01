"""BCG-only wrapper around the already-tested BC RAID/capture hooks."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path
import time

if os.environ.get("CODEDESK_BC_CAPTURE_PLAN") and os.environ.get("SWCUB_OSWORLD_STORAGE_HOST_DIR"):
    from pipeline.runner_hooks.raid_storage import install_raid_storage_hook
    install_raid_storage_hook()

if os.environ.get("CODEDESK_BC_RW_CLI") == "1":
    from pipeline.codex_config_hook import install_codex_harness_hook
    install_codex_harness_hook()

if os.environ.get("CODEDESK_BC_CAPTURE_PLAN"):
    import pipeline.runner_hooks.formal_capture as _capture

    _original_stage_and_setup = _capture._stage_and_setup

    def _stage_and_setup_with_bcg_preflight(env, plan):
        # This runs inside OSWorld's synchronous setup callback.  Verify the
        # exact Docker bind mounts before touching task assets; OSWorld does
        # not spawn either Actor until this callback returns.
        volume_root = Path(os.environ.get("CODEDESK_BCG_VOLUME_ROOT", "")).resolve(strict=True)
        mount_receipt_path = Path(os.environ.get("CODEDESK_BCG_MOUNT_RECEIPT", ""))
        expected_mounts = {
            "/storage": Path(os.environ["SWCUB_OSWORLD_STORAGE_HOST_DIR"]).resolve(strict=True),
            "/vm-overlay": Path(os.environ["SWCUB_OSWORLD_OVERLAY_HOST_DIR"]).resolve(strict=True),
        }
        if not volume_root.is_relative_to(Path("/mnt/raid1")):
            raise RuntimeError("BCG per-run volume root is not on RAID")
        if any(not path.is_relative_to(volume_root) for path in expected_mounts.values()):
            raise RuntimeError("BCG /storage and /vm-overlay sources must both be under this run's RAID directory")
        provider = getattr(env, "provider", None)
        container = getattr(provider, "container", None)
        if container is None:
            raise RuntimeError("BCG mount gate cannot inspect a missing Guest container")
        inspected = subprocess.run(["docker", "inspect", str(container.id)],
                                   capture_output=True, text=True, timeout=20, check=False)
        if inspected.returncode != 0:
            raise RuntimeError("docker inspect failed at the BCG pre-Actor mount gate")
        rows = json.loads(inspected.stdout)
        if not isinstance(rows, list) or len(rows) != 1:
            raise RuntimeError("docker inspect did not return exactly the BCG Guest")
        live_mounts = rows[0].get("Mounts", [])
        verified_mounts = []
        for destination, expected_source in expected_mounts.items():
            matches = [m for m in live_mounts if m.get("Destination") == destination]
            if len(matches) != 1:
                raise RuntimeError(f"BCG Guest must have exactly one explicit mount for {destination}")
            row = matches[0]
            source = Path(str(row.get("Source", ""))).resolve(strict=True)
            if (row.get("Type") != "bind" or row.get("RW") is not True
                    or source != expected_source or not source.is_relative_to(volume_root)
                    or not source.is_relative_to(Path("/mnt/raid1"))):
                raise RuntimeError(f"BCG {destination} is not the expected writable RAID bind mount")
            verified_mounts.append({"destination": destination, "source": str(source),
                                    "type": row["Type"], "rw": True})
        root_usage = shutil.disk_usage("/")
        if root_usage.free <= 8 * 1024**3:
            raise RuntimeError("BCG root filesystem has no more than 8 GiB free at the mount gate")
        receipt = {"ok": True, "run_id": os.environ.get("SWCUB_RUN_ID"),
                   "guest_container_id": str(container.id), "verified_by": "docker inspect",
                   "volume_root": str(volume_root), "mounts": verified_mounts,
                   "root_free_bytes": root_usage.free, "root_free_gib": round(root_usage.free / 1024**3, 3),
                   "checked_before_guest_setup_and_actor_spawn": True,
                   "captured_at_unix_ms": time.time_ns() // 1_000_000}
        mount_receipt_path.parent.mkdir(parents=True, exist_ok=True)
        mount_tmp = mount_receipt_path.with_name(mount_receipt_path.name + f".{os.getpid()}.tmp")
        mount_tmp.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        os.replace(mount_tmp, mount_receipt_path)

        # The generic BC capture helper accepts only loopback Guest services.
        # BCG authorities intentionally live on the host and are reached over
        # the Docker bridge, so skip its mismatched health probe and perform
        # an explicit request from inside this exact Guest instead.
        guest_services = list(plan.get("guest_services", []))
        plan["guest_services"] = []
        try:
            receipt = _original_stage_and_setup(env, plan)
        finally:
            plan["guest_services"] = guest_services
        service_checks = []
        for service in guest_services:
            url = str(service["url"])
            code = ("import urllib.request; r=urllib.request.urlopen(" + repr(url)
                    + ",timeout=8); print('BCG_HTTP_'+str(r.status)); r.close()")
            command = "python3 -c " + shlex.quote(code)
            result = env.controller.run_bash_script(command, timeout=20,
                                                    working_dir="/home/user/workspace")
            output = str(result.get("output", "")) if isinstance(result, dict) else ""
            ready = (isinstance(result, dict) and result.get("status") != "error"
                     and int(result.get("returncode", 1)) == 0
                     and "BCG_HTTP_200" in output.split())
            service_checks.append({"url": url, "ready": ready,
                                   "status_code": 200 if ready else None,
                                   "probe_origin": "Guest to host Docker bridge",
                                   "response_body_suppressed": True})
            if not ready:
                raise RuntimeError("BCG host authority did not return HTTP 200 from the Guest bridge")
        receipt["bcg_guest_bridge_service_checks"] = service_checks
        rows = plan.get("guest_preflight_screenshots", [])
        if not rows:
            return receipt
        capture_root = Path(plan["capture_root"])
        target = capture_root / "preflight-screenshots"
        target.mkdir(parents=True, exist_ok=True)
        saved = []
        for row in rows:
            guest_path = str(row["guest_path"])
            archive_name = str(row["archive_name"])
            if Path(archive_name).name != archive_name or not archive_name.lower().endswith((".png", ".jpg", ".jpeg")):
                raise ValueError("Unsafe preflight screenshot archive name")
            result = env.controller.run_bash_script("base64 -w0 -- " + shlex.quote(guest_path),
                                                    timeout=30, working_dir="/home/user/workspace")
            if not isinstance(result, dict) or int(result.get("returncode", 1)) != 0:
                raise RuntimeError("Guest preflight screenshot export failed")
            data = base64.b64decode(str(result.get("output", "")).strip(), validate=True)
            if not data.startswith(b"\x89PNG\r\n\x1a\n") and not data.startswith(b"\xff\xd8"):
                raise RuntimeError("Guest preflight screenshot has an invalid image signature")
            if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise RuntimeError("BCG visual preflight requires PNG screenshots")
            from PIL import Image
            from io import BytesIO
            with Image.open(BytesIO(data)) as image:
                image.load()
                width, height = image.width, image.height
                sample = image.convert("RGB").resize((80, 45))
                colors = set(sample.getdata())
                nonwhite = sum(1 for r, g, b in sample.getdata()
                               if min(r, g, b) < 245)
            if width < 1024 or height < 700 or len(colors) < 8:
                raise RuntimeError(
                    f"BCG Guest Chrome screenshot is blank or has unexpected dimensions: "
                    f"{width}x{height}, colors={len(colors)}")
            if nonwhite < 36:
                raise RuntimeError(
                    f"BCG Guest Chrome screenshot is effectively white/blank: nonwhite={nonwhite}")
            out = target / archive_name
            out.write_bytes(data)
            saved.append({"guest_path": guest_path, "archive_path": str(out),
                          "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                          "width": width, "height": height,
                          "sampled_color_count": len(colors), "sampled_nonwhite_pixels": nonwhite,
                          "captured_before_actor_start": True})
        gate = plan.get("bcg_visual_gate") or {}
        expected_case = gate.get("case_id")
        if len(saved) != 1 or {Path(row["archive_path"]).stem for row in saved} != {expected_case}:
            raise RuntimeError("BCG Extreme visual preflight did not capture this episode's exact engine page")
        capture_root = Path(plan["capture_root"])
        if any((capture_root / f"agent{role}-process.json").exists() for role in ("A", "B")):
            raise RuntimeError("An Actor process was recorded before BCG visual preflight completed")
        remove = "rm -rf -- " + shlex.quote(str(Path(rows[0]["guest_path"]).parent))
        cleanup = env.controller.run_bash_script(remove, timeout=20, working_dir="/home/user/workspace")
        if not isinstance(cleanup, dict) or int(cleanup.get("returncode", 1)) != 0:
            raise RuntimeError("Could not remove temporary Guest render-preflight images")
        (target / "capture-receipt.json").write_text(json.dumps({"screenshots": saved,
            "captured_before_actor_start": True, "guest_temporary_files_removed": True}, indent=2) + "\n", encoding="utf-8")
        receipt["bcg_visual_preflight"] = {"ok": True, "screenshots": len(saved),
                                             "captured_before_actor_start": True}
        ready_path = Path(gate["ready_path"]) if gate.get("ready_path") else None
        if not ready_path:
            raise RuntimeError("BCG visual-preflight-ready path is mandatory")
        ready_doc = {"ready": True, "screenshots": saved,
                     "captured_before_actor_start": True,
                     "actors_spawned": False,
                     "raid_mount_receipt": str(mount_receipt_path)}
        ready_tmp = ready_path.with_name(ready_path.name + f".{os.getpid()}.tmp")
        ready_tmp.write_text(json.dumps(ready_doc, indent=2) + "\n", encoding="utf-8")
        os.replace(ready_tmp, ready_path)
        receipt["bcg_visual_preflight"]["ready_path"] = str(ready_path)
        return receipt

    _stage_and_setup_with_bcg_preflight._bcg_preflight_gate = True

    _capture._stage_and_setup = _stage_and_setup_with_bcg_preflight
    _capture.install_formal_capture_hook()
