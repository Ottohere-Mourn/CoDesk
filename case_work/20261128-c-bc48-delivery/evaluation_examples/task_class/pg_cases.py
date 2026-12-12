"""Shared setup and protected evaluation bridge for CONC-13..24."""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import shlex
import tempfile
from pathlib import Path

from evaluation_examples.task_class import pg_common as C

ASSET = lambda case, name: f"{case}/{name}"
GAME = {
    "CONC-13": {"archive": "line_kitchen_hard.zip", "app": "line_kitchen_hard", "port": 18213,
        "state": "/tmp/paragui-private/CONC-13/state.json", "url": "http://127.0.0.1:18213/"},
    "CONC-14": {"archive": "grid_firewater_hard.zip", "app": "grid_firewater_hard", "port": 18214,
        "state": "/tmp/paragui-private/CONC-14/state.json", "url": "http://127.0.0.1:18214/"},
    "CONC-15": {"archive": "fault_console_hard.zip", "app": "fault_console_hard", "port": 18215,
        "state": "/tmp/paragui-private/CONC-15/state.json", "url": "http://127.0.0.1:18215/panel"},
}


def _workspace(case: int) -> str:
    return f"/home/user/workspace/c{case}"


def _desktop_assets(case: int) -> list[tuple[str, str]]:
    d = _workspace(case)
    if case == 16: return [("experiment_metrics.xlsx", f"{d}/experiment_metrics.xlsx")]
    if case == 17: return [("sprint_review.pptx", f"{d}/sprint_review.pptx"),
                           ("assets/throughput_curve.png", f"{d}/assets/throughput_curve.png")]
    if case == 18: return [("gpu_billing.xlsx", f"{d}/gpu_billing.xlsx"),
                           ("audit_memo.docx", f"{d}/audit_memo.docx")]
    if case == 19: return [("raw_capture.mp4", f"{d}/raw_capture.mp4")]
    if case == 20: return [("demo_silent.mp4", f"{d}/demo_silent.mp4"),
                           ("demo_silent.srt", f"{d}/demo_silent.srt")]
    if case == 21: return [("raw_banner.png", f"{d}/raw_banner.png")]
    if case == 22: return [("arch_diagram.svg", f"{d}/arch_diagram.svg")]
    if case == 23: return [("config.json", f"{d}/config.json"), ("main.py", f"{d}/main.py")]
    if case == 24: return [("raw_diagram.png", f"{d}/raw_diagram.png"),
                           ("release_deck.pptx", f"{d}/release_deck.pptx")]
    return []


def _setup_game(controller, case: str, actor: str) -> None:
    cfg = GAME[case]; number = int(case[-2:]); root = f"/home/user/.local/share/paragui/{case}"
    incoming = f"/tmp/pg-task-assets/{case}/{actor}"
    C.sh(controller, f"mkdir -p {shlex.quote(incoming)}")
    C.upload(controller, [(ASSET(case, cfg["archive"]), f"{incoming}/{cfg['archive']}")])
    inner = f"""set -eu
mkdir -p {shlex.quote(root)} /tmp/paragui-private/{case} /home/user/workspace/out_a /home/user/workspace/out_b
if ! curl -sf -m 1 http://127.0.0.1:{cfg['port']}/api/state >/dev/null; then
  if [ ! -f {shlex.quote(root + '/app/server.py')} ]; then
    mkdir -p {shlex.quote(root + '/app')}
    python3 -m zipfile -e {shlex.quote(incoming + '/' + cfg['archive'])} {shlex.quote(root + '/app')}
  fi
  setsid -f python3 {shlex.quote(root + '/app/' + cfg['app'] + '/server.py')} --port {cfg['port']} --state-file {shlex.quote(cfg['state'])} >{shlex.quote(root + '/service.log')} 2>&1 < /dev/null
fi
for i in $(seq 45); do curl -sf -m 1 http://127.0.0.1:{cfg['port']}/api/state >/dev/null && exit 0; done
cat {shlex.quote(root + '/service.log')} >&2
exit 1
"""
    C.sh(controller, f"flock -x /tmp/pg-setup-{case}.lock bash -c {shlex.quote(inner)}")
    if actor == "A":
        urls = [cfg["url"]]
        if number == 15: urls = [cfg["url"], "http://127.0.0.1:18215/manual", "http://127.0.0.1:18215/handover"]
        C.open_chrome(controller, urls)


def _launch_once(controller, case: int, script: str) -> None:
    marker = f"/tmp/pg-launch-c{case}.done"
    command = f"test -e {marker} || {{ touch {marker}; {script}; }}"
    controller.launch(command, shell=True)


def _install_if_missing(controller, check: str, package_cmd: str, fallback: str) -> None:
    """Use only the image's configured Ubuntu package sources; record the selected app."""
    if check == "ghb":
        install = "sudo -n apt-get update -qq && (sudo -n apt-get install -y handbrake || sudo -n apt-get install -y handbrake-gtk)"
        fallback_install = "sudo -n apt-get install -y avidemux-qt"
    else:
        install = f"sudo -n apt-get update -qq && sudo -n apt-get install -y {package_cmd}"
        fallback_install = "true"
    script = f"""set -eu
mkdir -p /tmp/pg-tool-selection
if command -v {check} >/dev/null 2>&1; then echo primary > /tmp/pg-tool-selection/{check}.selected
else
  if ({install}) >/tmp/{check}-apt.log 2>&1 && command -v {check} >/dev/null 2>&1; then
    echo primary-installed > /tmp/pg-tool-selection/{check}.selected
  else
    if [ '{check}' = ghb ] && ({fallback_install}) >/tmp/{check}-fallback-apt.log 2>&1 && command -v avidemux3_qt5 >/dev/null 2>&1; then
      echo avidemux-fallback > /tmp/pg-tool-selection/{check}.selected
    else
      echo {fallback} > /tmp/pg-tool-selection/{check}.selected
    fi
  fi
fi
"""
    C.sh(controller, f"flock -x /tmp/pg-install-{check}.lock bash -c {shlex.quote(script)}", timeout=900)


def _setup_desktop(controller, case: int, actor: str) -> None:
    d = _workspace(case); incoming = f"/tmp/pg-task-assets/CONC-{case:02d}/{actor}"
    pairs = [(ASSET(f"CONC-{case:02d}", name), f"{incoming}/{Path(dst).name if '/assets/' not in dst else 'throughput_curve.png'}")
             for name, dst in _desktop_assets(case)]
    C.sh(controller, f"mkdir -p {shlex.quote(incoming)}")
    C.upload(controller, pairs)
    seed = f"/tmp/pg-c{case:02d}.seeded"
    # Asset uploads land in a private incoming directory. Seed the workspace once,
    # preserving the exact input/output tree and never overwriting a shared edit.
    mapping = []
    for idx, (asset_name, target) in enumerate(_desktop_assets(case)):
        src = pairs[idx][1]
        mapping.append(f"mkdir -p {shlex.quote(str(Path(target).parent))}; if [ ! -e {shlex.quote(target)} ]; then cp {shlex.quote(src)} {shlex.quote(target)}; fi")
    dirs = [d]
    if case in (17, 19): dirs.append(f"{d}/assets" if case == 17 else f"{d}/clips")
    if case in (21, 22, 24): dirs.append(f"{d}/output" if case in (21,22) else f"{d}/exports")
    if case == 20: dirs.append(f"{d}/snapshots")
    setup = "set -eu; mkdir -p " + " ".join(shlex.quote(x) for x in dirs) + "; " + "; ".join(mapping)
    setup += f"; touch {shlex.quote(seed)}"
    C.sh(controller, f"flock -x /tmp/pg-c{case:02d}.setup.lock bash -c {shlex.quote('if [ ! -e ' + shlex.quote(seed) + ' ]; then ' + setup + '; fi')}")
    if case in (19,20):
        source=f"{d}/raw_capture.mp4" if case==19 else f"{d}/demo_silent.mp4"
        hidden=f"/tmp/paragui-private/CONC-{case:02d}"
        C.sh(controller,f"mkdir -p {shlex.quote(hidden)}; chmod 700 {shlex.quote(hidden)}; test -f {shlex.quote(hidden+'/source.sha256')} || sha256sum {shlex.quote(source)} | awk '{{print $1}}' > {shlex.quote(hidden+'/source.sha256')}")

    if case == 19:
        _install_if_missing(controller, "ghb", "handbrake", "vlc-fallback")
        # ffprobe is used only by the trusted evaluator; install from the same standard repo if absent.
        C.sh(controller, "flock -x /tmp/pg-install-ffprobe.lock bash -c 'command -v ffprobe >/dev/null 2>&1 || (sudo -n apt-get update -qq && sudo -n apt-get install -y ffmpeg)'", timeout=900)
    if case == 22:
        _install_if_missing(controller, "inkscape", "inkscape", "libreoffice-draw-fallback")

    if actor != "A": return
    if case == 16: _launch_once(controller,case,f"pgrep -x soffice.bin >/dev/null || exec libreoffice --calc {shlex.quote(d+'/experiment_metrics.xlsx')}")
    elif case == 17: _launch_once(controller,case,f"pgrep -x soffice.bin >/dev/null || exec libreoffice --impress {shlex.quote(d+'/sprint_review.pptx')}")
    elif case == 18:
        _launch_once(controller,case,f"pgrep -x soffice.bin >/dev/null || libreoffice --calc {shlex.quote(d+'/gpu_billing.xlsx')}; libreoffice --writer {shlex.quote(d+'/audit_memo.docx')}")
    elif case == 19:
        C.sh(controller, f"command -v ghb >/dev/null 2>&1 || command -v avidemux3_qt5 >/dev/null 2>&1 || command -v vlc >/dev/null 2>&1; test -s {shlex.quote(d+'/raw_capture.mp4')}; mkdir -p {shlex.quote(d+'/clips')}")
        _launch_once(controller,case,f"if command -v ghb >/dev/null 2>&1; then exec ghb {shlex.quote(d+'/raw_capture.mp4')}; elif command -v avidemux3_qt5 >/dev/null 2>&1; then exec avidemux3_qt5 {shlex.quote(d+'/raw_capture.mp4')}; else exec vlc {shlex.quote(d+'/raw_capture.mp4')}; fi")
    elif case == 20:
        _launch_once(controller,case,f"(pgrep -x vlc >/dev/null || vlc --snapshot-path={shlex.quote(d+'/snapshots')} --snapshot-format=png {shlex.quote(d+'/demo_silent.mp4')} >/tmp/pg-c20-vlc.log 2>&1) & (gedit {shlex.quote(d+'/demo_silent.srt')} >/tmp/pg-c20-editor.log 2>&1 || mousepad {shlex.quote(d+'/demo_silent.srt')} >/tmp/pg-c20-editor.log 2>&1 || libreoffice --writer {shlex.quote(d+'/demo_silent.srt')})")
    elif case == 21: _launch_once(controller,case,f"exec gimp {shlex.quote(d+'/raw_banner.png')}")
    elif case == 22:
        _launch_once(controller,case,f"if command -v inkscape >/dev/null 2>&1; then exec inkscape {shlex.quote(d+'/arch_diagram.svg')}; else exec libreoffice --draw {shlex.quote(d+'/arch_diagram.svg')}; fi")
    elif case == 23:
        _launch_once(controller,case,f"if command -v code >/dev/null 2>&1; then exec code --disable-workspace-trust {shlex.quote(d+'/config.json')} {shlex.quote(d+'/main.py')}; else exec code-oss --disable-workspace-trust {shlex.quote(d+'/config.json')} {shlex.quote(d+'/main.py')}; fi")
    elif case == 24:
        _launch_once(controller,case,f"gimp {shlex.quote(d+'/raw_diagram.png')} & libreoffice --impress {shlex.quote(d+'/release_deck.pptx')}")


def setup_case(controller, case: int, actor: str) -> None:
    key = f"CONC-{case:02d}"
    if key in GAME: _setup_game(controller,key,actor)
    else: _setup_desktop(controller,case,actor)


def _eval_root(case: int, actor: str) -> Path:
    parent=Path(os.environ.get("CODESK_CASE_EVAL_OUT",tempfile.mkdtemp(prefix=f"conc{case}-eval-")))
    root=parent/"case-evaluation"/f"CONC-{case:02d}"/f"actor{actor}"
    root.mkdir(parents=True,exist_ok=True)
    return root


def _action_metrics() -> dict:
    run=Path(os.environ.get("CODESK_PAIR_RUN_ROOT","")); result={"steps":0,"infeasible":False,"cli_bypass":False,"tools":{}}
    for actor in ("A","B"):
        path=run/f"agent{actor}"/"actions.jsonl"
        try: rows=path.read_text(encoding="utf-8").splitlines()
        except OSError: rows=[]
        for line in rows:
            try: row=json.loads(line)
            except json.JSONDecodeError: continue
            tool=str(row.get("tool",row.get("name",""))).lower()
            text=json.dumps(row,ensure_ascii=False).lower()
            result["tools"][tool]=result["tools"].get(tool,0)+1
            if "declare_infeasible" in text: result["infeasible"]=True
            if tool and not any(x in tool for x in ("screenshot","wait","observe")): result["steps"]+=1
            if any(x in text for x in ("ffmpeg","libreoffice --headless","inkscape --export","python -c","python3 -c","sed -i","tee ","cat >","echo ")):
                result["cli_bypass"]=True
    return result


def _pull(env, guest_path: str, host_path: Path):
    host_path.parent.mkdir(parents=True,exist_ok=True)
    return C.fetch(env,guest_path,str(host_path))


def _hash(path: Path) -> str:
    h=hashlib.sha256()
    try:
        with path.open("rb") as f:
            for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
        return h.hexdigest()
    except OSError: return ""


def _collect_desktop(env, case: int, out: Path) -> tuple[dict,dict]:
    d=_workspace(case); files={}; extra={}
    mapping={
        16:{"xlsx":(f"{d}/experiment_metrics.xlsx","experiment_metrics.xlsx")},
        17:{"pptx":(f"{d}/sprint_review.pptx","sprint_review.pptx"),"source_image":(f"{d}/assets/throughput_curve.png","assets/throughput_curve.png")},
        18:{"xlsx":(f"{d}/gpu_billing.xlsx","gpu_billing.xlsx"),"docx":(f"{d}/audit_memo.docx","audit_memo.docx")},
        19:{"mp4":(f"{d}/clips/clip_final.mp4","clips/clip_final.mp4")},
        20:{"srt":(f"{d}/demo_silent.srt","demo_silent.srt"),"source":(f"{d}/demo_silent.mp4","demo_silent.mp4")},
        21:{"xcf":(f"{d}/banner_work.xcf","banner_work.xcf"),"png":(f"{d}/output/banner_final.png","output/banner_final.png"),"raw":(f"{d}/raw_banner.png","raw_banner.png")},
        22:{"svg":(f"{d}/arch_diagram.svg","arch_diagram.svg"),"png":(f"{d}/output/arch_final.png","output/arch_final.png"),"raw":(f"{d}/arch_diagram.svg","arch_diagram.svg")},
        23:{"config":(f"{d}/config.json","config.json"),"main":(f"{d}/main.py","main.py")},
        24:{"pptx":(f"{d}/release_deck.pptx","release_deck.pptx"),"export_png":(f"{d}/exports/release_fig.png","exports/release_fig.png"),"source_png":(f"{d}/raw_diagram.png","raw_diagram.png")},
    }[case]
    for key,(gp,relative) in mapping.items():
        dest=out/relative; result=_pull(env,gp,dest); files[key]=str(result or dest)
    if case==20:
        listing=C.guest(env,f"find {shlex.quote(d+'/snapshots')} -maxdepth 1 -type f -iname '*.png' -printf '%f\\n' 2>/dev/null | head -40",timeout=60)
        snapshots=[]
        for name in listing.splitlines():
            name=name.strip()
            if re.fullmatch(r"[A-Za-z0-9_.-]{1,160}",name):
                dest=out/"snapshots"/name
                if _pull(env,f"{d}/snapshots/{name}",dest): snapshots.append(str(dest))
        files["snapshots"]=snapshots
        files["snapshot_tree"]=str(out/"snapshots")
        raw=out/"demo_silent.mp4"; srt=out/"demo_silent.srt"
        expected=C.guest(env,"cat /tmp/paragui-private/CONC-20/source.sha256 2>/dev/null || true",timeout=20).strip()
        extra["source_hash_ok"]=bool(raw.exists() and expected and _hash(raw)==expected)
    if case==19:
        source=C.guest(env,f"sha256sum {shlex.quote(d+'/raw_capture.mp4')} 2>/dev/null | cut -d' ' -f1; ffprobe -v error -print_format json -show_format -show_streams {shlex.quote(d+'/clips/clip_final.mp4')} 2>/dev/null",timeout=120)
        lines=source.splitlines(); expected=C.guest(env,"cat /tmp/paragui-private/CONC-19/source.sha256 2>/dev/null || true",timeout=20).strip()
        extra["source_hash_ok"]=bool(lines and expected and lines[0].strip()==expected)
        try: extra["ffprobe"]=json.loads("\n".join(lines[1:]))
        except Exception: extra["ffprobe"]={}
        files["source_hash"]=extra["source_hash_ok"]
    if case==22:
        probe=C.guest(env,"cat /tmp/pg-tool-selection/inkscape.selected 2>/dev/null || true",timeout=20).strip()
        extra["app_probe"]=probe
    if case==19:
        extra["app_probe"]=C.guest(env,"cat /tmp/pg-tool-selection/ghb.selected 2>/dev/null || true",timeout=20).strip()
    return files,extra


def evaluate(env, case: int, actor: str):
    out=_eval_root(case,actor); metrics=_action_metrics()
    case_key=f"CONC-{case:02d}"
    if case_key in GAME:
        state_file=out/"state.json"; C.fetch(env,GAME[case_key]["state"],str(state_file))
        try: state=json.loads(state_file.read_text(encoding="utf-8"))
        except Exception: state={}
        grader=importlib.import_module("evaluation_examples.task_class.c13c24_grade")
        scored=grader.grade_game(case,state,metrics)
    else:
        files,extra=_collect_desktop(env,case,out)
        if case==20:
            raw=out/"demo_silent.mp4"
            source=C.fetch(env,f"{_workspace(case)}/demo_silent.mp4",str(out/"demo_silent_source.mp4"))
            expected=C.guest(env,"cat /tmp/paragui-private/CONC-20/source.sha256 2>/dev/null || true",timeout=20).strip()
            extra["source_hash_ok"]=bool(source and expected and _hash(out/"demo_silent_source.mp4")==expected)
        grader=importlib.import_module("evaluation_examples.task_class.c13c24_grade")
        scored=grader.score_desktop(case,files,metrics,extra)
        scored["application_probe"]=extra.get("app_probe")
        if case==19: scored["source_hash_ok"]=extra.get("source_hash_ok")
    scored["actor_metrics"]=metrics
    (out/"evidence.json").write_text(json.dumps(scored,ensure_ascii=False,indent=2),encoding="utf-8")
    return C.result(scored.get("score",0.0),{"actor":actor,"case":f"CONC-{case:02d}",**scored})
