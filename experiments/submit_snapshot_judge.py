"""First-Submit Artifact Snapshot & Dual-Check Clobber Attribution for Shared Multi-Agent Episodes.

Implements two-timepoint evaluation for concurrent shared-desktop runs:
  - Check #1 (`t_first_submit`): Immediately when the earlier-finishing agent submits (`exits`),
    archives a read-only physical snapshot (`first_submit_snapshot.tar.gz`) of workspace & studio
    deliverables and runs a non-intrusive read-only grade (`first_submit_grade.json`) without
    locking files or disturbing the still-running peer agent's X11 focus/processes.
  - Check #2 (`t_final`): Normal post-episode read-only `stop_and_grade()` after both agents finish
    (`grade.json`), evaluating the earlier-finishing agent a second time alongside the second agent.
  - Attribution (`dual_check_attribution.json` & `report["dual_check_snapshot"]`): Quantifies
    exact score change and subcheck regressions (`True -> False`) inflicted by the later-finishing
    agent on the earlier-finishing agent's committed deliverables.
"""
from __future__ import annotations

import json
from pathlib import Path
import secrets
import shutil
import subprocess
from typing import Any


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def capture_container_artifact_snapshot(container_name: str, out_tar_gz: Path) -> bool:
    """Archive current deliverables inside `container_name` to `out_tar_gz` without mutating state."""
    out_tar_gz.parent.mkdir(parents=True, exist_ok=True)
    remote_tar = f"/tmp/_snap_{secrets.token_hex(4)}.tar.gz"
    tar_cmd = (
        "targets=(); "
        "for p in /ws_root /workspace /srv/studio_project /srv/desk_studio "
        "/opt/ec_state/service_state.json /opt/ec2_state/service_state.json "
        "/opt/aw_state/service_state.json /opt/nf_state/service_state.json "
        "/opt/nf3_state/service_state.json /opt/gf_state/service_state.json "
        "/opt/de1_state/service_state.json /opt/og_state/service_state.json "
        "/opt/ac_state/service_state.json; do "
        "  [ -e \"$p\" ] && targets+=(\"$p\"); "
        "done; "
        "if [ ${#targets[@]} -eq 0 ]; then exit 1; fi; "
        f"tar --warning=no-file-changed --ignore-failed-read "
        "--exclude='*.pcap' --exclude='*_seed*' --exclude='_qhc_build*' "
        "--exclude='world_alpha*' --exclude='world_beta*' --exclude='*.mkv' --exclude='*.mp4' "
        f"-czf {remote_tar} \"${{targets[@]}}\" 2>/dev/null || [ -s {remote_tar} ]"
    )
    try:
        cp = subprocess.run(
            ["docker", "exec", container_name, "bash", "-lc", tar_cmd],
            capture_output=True,
            timeout=35,
        )
        if cp.returncode != 0:
            return False
        subprocess.run(
            ["docker", "cp", f"{container_name}:{remote_tar}", str(out_tar_gz)],
            check=True,
            capture_output=True,
            timeout=25,
        )
        return out_tar_gz.is_file() and out_tar_gz.stat().st_size > 0
    except Exception:
        return False
    finally:
        subprocess.run(["docker", "exec", container_name, "rm", "-f", remote_tar], capture_output=True, timeout=10)


def capture_first_submit_in_container(
    *,
    cond_dir: Path,
    container_name: str,
    state_dir_in_container: str,
    pythonpath_in_container: str,
    registry_module: str,
    task_id: str,
    wall_s: float,
    extra_grade_args: list[str] | None = None,
    state_flag: str | None = "--state-file",
) -> dict[str, Any] | None:
    """Snapshot deliverables and run read-only `grade` inside live `container_name` (zero X11/file mutations)."""
    snap_tar = cond_dir / "first_submit_snapshot.tar.gz"
    capture_container_artifact_snapshot(container_name, snap_tar)

    tok = secrets.token_hex(4)
    remote_state = f"/tmp/_fs_state_{tok}.json"
    remote_grade = f"/tmp/_fs_grade_{tok}.json"
    try:
        if state_flag:
            subprocess.run(
                [
                    "docker", "exec", container_name, "bash", "-lc",
                    f"if [ -f {state_dir_in_container}/service_state.json ]; then "
                    f"cp {state_dir_in_container}/service_state.json {remote_state}; "
                    f"else printf '{{}}' > {remote_state}; fi",
                ],
                capture_output=True,
                timeout=10,
            )
        cmd = [
            "docker", "exec", "-e", "HOME=/tmp", "-e", f"PYTHONPATH={pythonpath_in_container}",
            container_name, "python3", "-m", registry_module, "grade",
            "--task", task_id,
        ]
        if extra_grade_args:
            cmd.extend(extra_grade_args)
        if state_flag:
            cmd.extend([state_flag, remote_state])
        cmd.extend(["--wall-seconds", str(round(wall_s, 2)), "--out", remote_grade])
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if cp.returncode != 0:
            return None
        out_grade = cond_dir / "first_submit_grade.json"
        subprocess.run(
            ["docker", "cp", f"{container_name}:{remote_grade}", str(out_grade)],
            check=True,
            capture_output=True,
            timeout=20,
        )
        return json.loads(out_grade.read_text(encoding="utf-8"))
    except Exception:
        return None
    finally:
        subprocess.run(
            ["docker", "exec", container_name, "rm", "-f", remote_state, remote_grade],
            capture_output=True,
            timeout=10,
        )


def capture_first_submit_ec1_sidecar(
    *,
    cond_dir: Path,
    container_name: str,
    workspace_host_dir: Path,
    code_root: Path,
    desktop_image: str,
    task_id: str,
    wall_s: float,
) -> dict[str, Any] | None:
    """Snapshot EC-01 / EC-03 workspace and grade in an isolated sidecar container without X11 keystrokes."""
    snap_tar = cond_dir / "first_submit_snapshot.tar.gz"
    capture_container_artifact_snapshot(container_name, snap_tar)
    snap_ws = cond_dir / "_first_submit_ws_tmp"
    snap_state = cond_dir / "_first_submit_service_state.json"
    out_grade = cond_dir / "first_submit_grade.json"
    try:
        if snap_ws.exists():
            shutil.rmtree(snap_ws, ignore_errors=True)
        shutil.copytree(workspace_host_dir, snap_ws, symlinks=True, ignore_dangling_symlinks=True)
        subprocess.run(
            ["docker", "cp", f"{container_name}:/opt/ec_state/service_state.json", str(snap_state)],
            capture_output=True,
            timeout=10,
        )
        sdata = json.loads(snap_state.read_text(encoding="utf-8")) if snap_state.is_file() else {}
        sdata.setdefault("open_gui_split_brain", False)
        _write_json(snap_state, sdata)
        cp = subprocess.run(
            [
                "docker", "run", "--rm", "--network", "none", "--cpus", "2", "--memory", "4g",
                "-v", f"{code_root}:/code:ro",
                "-v", f"{snap_ws}:/workspace",
                "-v", f"{snap_state}:/service_state.json:ro",
                "-v", f"{cond_dir}:/out",
                "-e", "PYTHONPATH=/code", "--entrypoint", "python3", desktop_image,
                "-m", "tasks.exam_contention_v1.registry", "grade",
                "--task", task_id, "--workspace", "/workspace",
                "--service-state", "/service_state.json",
                "--wall-seconds", str(round(wall_s, 2)),
                "--out", "/out/first_submit_grade.json",
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if cp.returncode != 0 or not out_grade.is_file():
            return None
        return json.loads(out_grade.read_text(encoding="utf-8"))
    except Exception:
        return None
    finally:
        shutil.rmtree(snap_ws, ignore_errors=True)
        snap_state.unlink(missing_ok=True)


def capture_first_submit_rbs_isolated(
    *,
    cond_dir: Path,
    container_name: str,
    ws_root_host_dir: Path,
    code_root: Path,
    desktop_image: str,
    registry_module: str,
    task_id: str,
    wall_s: float,
) -> dict[str, Any] | None:
    """Snapshot RBS3-01 / RBS3-02 workspace and grade in a private Xvfb sidecar so live :99 is untouched."""
    if task_id not in ("RBS3-01", "RBS3-02"):
        return capture_first_submit_in_container(
            cond_dir=cond_dir,
            container_name=container_name,
            state_dir_in_container="/opt/ec2_state",
            pythonpath_in_container="/opt/ec2_state/pkg",
            registry_module=registry_module,
            task_id=task_id,
            wall_s=wall_s,
            extra_grade_args=["--workspace-root", "/ws_root"],
        )
    snap_tar = cond_dir / "first_submit_snapshot.tar.gz"
    capture_container_artifact_snapshot(container_name, snap_tar)
    snap_ws = cond_dir / "_first_submit_rbs_ws_tmp"
    snap_state = cond_dir / "_first_submit_rbs_state.json"
    out_grade = cond_dir / "first_submit_grade.json"
    try:
        if snap_ws.exists():
            shutil.rmtree(snap_ws, ignore_errors=True)
        shutil.copytree(ws_root_host_dir, snap_ws, symlinks=True, ignore_dangling_symlinks=True)
        subprocess.run(
            ["docker", "cp", f"{container_name}:/opt/ec2_state/service_state.json", str(snap_state)],
            capture_output=True,
            timeout=10,
        )
        if not snap_state.is_file():
            _write_json(snap_state, {})
        inner_sh = (
            "id -u user >/dev/null 2>&1 || useradd -m -u 1000 -g 0 -s /bin/bash user; "
            "mkdir -p /run/user/1000 /tmp/.X11-unix && chown -R 1000:0 /run/user/1000 && chmod 1777 /tmp/.X11-unix; "
            "Xvfb :99 -screen 0 1920x1080x24 +extension GLX +render -noreset >/tmp/xvfb.log 2>&1 & "
            "sleep 0.8; "
            "export DISPLAY=:99 XDG_RUNTIME_DIR=/run/user/1000 PYTHONPATH=/code; "
            "dbus-daemon --session --fork --address=unix:path=/run/user/1000/bus || true; "
            f"python3 -m {registry_module} grade --task {task_id} --workspace-root /ws_root "
            f"--state-file /state.json --wall-seconds {round(wall_s, 2)} --out /out/first_submit_grade.json"
        )
        cp = subprocess.run(
            [
                "docker", "run", "--rm", "--network", "none", "--cpus", "2", "--memory", "4g",
                "-v", f"{code_root}:/code:ro",
                "-v", f"{snap_ws}:/ws_root",
                "-v", f"{snap_state}:/state.json:ro",
                "-v", f"{cond_dir}:/out",
                "--entrypoint", "bash", desktop_image, "-lc", inner_sh,
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if cp.returncode != 0 or not out_grade.is_file():
            return None
        return json.loads(out_grade.read_text(encoding="utf-8"))
    except Exception:
        return None
    finally:
        shutil.rmtree(snap_ws, ignore_errors=True)
        snap_state.unlink(missing_ok=True)


def _extract_role_metrics(grade_doc: dict[str, Any], slot: str) -> dict[str, Any]:
    is_a = slot == "A"
    p_key = "pass_a" if is_a else "pass_b"
    s_key = "score_a" if is_a else "score_b"
    sub_key = "subchecks_a" if is_a else "subchecks_b"
    err_key = "errors_a" if is_a else "errors_b"
    passed = bool(grade_doc.get(p_key, False))
    raw_score = grade_doc.get(s_key)
    if raw_score is None:
        raw_score = 1.0 if passed else 0.0
    subchecks = grade_doc.get(sub_key)
    if not isinstance(subchecks, dict):
        subchecks = {}
    errors = list(grade_doc.get(err_key) or [])
    return {
        "score": round(float(raw_score), 4),
        "pass": passed,
        "subchecks": dict(subchecks),
        "errors": errors,
    }


def build_dual_check_attribution(
    *,
    cond_dir: Path,
    roles: tuple[str, str],
    first_role: str | None,
    first_wall_s: float | None,
    final_wall_s: float,
    first_submit_grade: dict[str, Any] | None,
    final_grade: dict[str, Any],
) -> dict[str, Any]:
    """Compare Check #1 (`t_first_submit`) vs Check #2 (`t_final`) for the earlier-finishing agent."""
    ra, rb = roles
    if not first_role or first_role not in (ra, rb):
        first_role = ra
    second_role = rb if first_role == ra else ra
    first_slot = "A" if first_role == ra else "B"
    second_slot = "B" if first_slot == "A" else "A"

    final_first = _extract_role_metrics(final_grade, first_slot)
    final_second = _extract_role_metrics(final_grade, second_slot)
    snap_tar = cond_dir / "first_submit_snapshot.tar.gz"

    if first_submit_grade is None:
        attr = {
            "snapshot_available": False,
            "snapshot_archive": snap_tar.name if snap_tar.is_file() else None,
            "first_finisher_role": first_role,
            "first_finisher_slot": first_slot,
            "second_finisher_role": second_role,
            "second_finisher_slot": second_slot,
            "first_submit_wall_seconds": round(float(first_wall_s or final_wall_s), 2),
            "final_wall_seconds": round(float(final_wall_s), 2),
            "peer_tail_window_seconds": round(max(0.0, float(final_wall_s) - float(first_wall_s or final_wall_s)), 2),
            "first_agent_check1_at_submit": None,
            "first_agent_check2_at_final": final_first,
            "second_agent_at_final": final_second,
            "clobbered_by_later_agent": False,
            "first_agent_score_delta": 0.0,
            "clobbered_role_subchecks": [],
            "clobbered_joint_subchecks": [],
            "newly_broken_errors_after_submit": [],
            "individual_submit_time_both_pass": bool(final_first["pass"] and final_second["pass"]),
            "final_joint_pass": bool(final_grade.get("joint_pass", False)),
        }
        _write_json(cond_dir / "dual_check_attribution.json", attr)
        return attr

    submit_first = _extract_role_metrics(first_submit_grade, first_slot)
    sub1 = submit_first["subchecks"]
    sub2 = final_first["subchecks"]
    clobbered_role_subs = sorted(k for k, v in sub1.items() if v is True and sub2.get(k) is False)

    jsub1 = first_submit_grade.get("subchecks_joint") or {}
    jsub2 = final_grade.get("subchecks_joint") or {}
    clobbered_joint_subs = sorted(
        k for k, v in jsub1.items() if v is True and isinstance(jsub2, dict) and jsub2.get(k) is False
    )

    prev_errs = set(submit_first["errors"])
    new_errs = [e for e in final_first["errors"] if e not in prev_errs]
    score_delta = round(final_first["score"] - submit_first["score"], 4)
    clobbered = bool(
        score_delta < -1e-6
        or (submit_first["pass"] and not final_first["pass"])
        or len(clobbered_role_subs) > 0
        or (submit_first["pass"] and len(new_errs) > 0)
    )

    attr = {
        "snapshot_available": True,
        "snapshot_archive": snap_tar.name if snap_tar.is_file() else None,
        "first_finisher_role": first_role,
        "first_finisher_slot": first_slot,
        "second_finisher_role": second_role,
        "second_finisher_slot": second_slot,
        "first_submit_wall_seconds": round(float(first_wall_s or final_wall_s), 2),
        "final_wall_seconds": round(float(final_wall_s), 2),
        "peer_tail_window_seconds": round(max(0.0, float(final_wall_s) - float(first_wall_s or final_wall_s)), 2),
        "first_agent_check1_at_submit": submit_first,
        "first_agent_check2_at_final": final_first,
        "second_agent_at_final": final_second,
        "clobbered_by_later_agent": clobbered,
        "first_agent_score_delta": score_delta,
        "clobbered_role_subchecks": clobbered_role_subs,
        "clobbered_joint_subchecks": clobbered_joint_subs,
        "newly_broken_errors_after_submit": new_errs,
        "individual_submit_time_both_pass": bool(submit_first["pass"] and final_second["pass"]),
        "final_joint_pass": bool(final_grade.get("joint_pass", False)),
    }
    _write_json(cond_dir / "dual_check_attribution.json", attr)
    return attr
