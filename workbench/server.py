# -*- coding: utf-8 -*-
"""paraGUI / CoDesk 任务资产、评测指标与多智能体轨迹分析中文工作台后端服务。"""
from __future__ import annotations

import argparse
import copy
import json
import mimetypes
import os
import re
import subprocess
import sys
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

WORKBENCH_ROOT = Path(__file__).resolve().parent
if os.environ.get("CODESK_ROOT"):
    CODESK_ROOT = Path(os.environ["CODESK_ROOT"]).expanduser().resolve()
elif (WORKBENCH_ROOT.parent / "CoDesk").is_dir():
    CODESK_ROOT = (WORKBENCH_ROOT.parent / "CoDesk").resolve()
else:
    CODESK_ROOT = WORKBENCH_ROOT.parent.resolve()
STATIC_ROOT = WORKBENCH_ROOT / "static"

if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from builders import CATALOG_PATH, build_full_catalog, load_overrides, save_task_override  # noqa: E402
from trajectory_loader import load_trajectory_bundle  # noqa: E402

_CATALOG_CACHE: dict | None = None
_LAST_SIG: tuple | None = None
_LAST_SIG_CHECK_TS: float = 0.0


def _compute_repo_signature() -> tuple:
    """轻量扫描 CoDesk 任务、成绩单与运行目录结构时间戳，支持零配置自动发现新任务与新轨迹。"""
    watch_roots = [
        CODESK_ROOT / "tasks",
        CODESK_ROOT / "docs" / "results-manifests",
        CODESK_ROOT / "docs" / "our_cases",
        CODESK_ROOT / "runs" / "comparisons",
        CODESK_ROOT / "runs" / "videos",
    ]
    max_mtime = 0.0
    entry_count = 0
    for wr in watch_roots:
        if not wr.exists():
            continue
        for root, dirs, files in os.walk(wr):
            rel_depth = Path(root).relative_to(wr).parts
            if len(rel_depth) > 3:
                dirs[:] = []
                continue
            entry_count += len(dirs) + len(files)
            try:
                max_mtime = max(max_mtime, os.stat(root).st_mtime)
            except OSError:
                pass
    return (entry_count, round(max_mtime, 2))


def _rebuild_catalog_subprocess() -> dict:
    """在独立子进程重建 catalog.json，确保新增/修改的 Python catalog 模块始终重新加载。"""
    subprocess.run(
        [sys.executable, "-c", "import sys; sys.path.insert(0, '.'); from builders import build_full_catalog; build_full_catalog()"],
        cwd=str(WORKBENCH_ROOT),
        check=True,
        timeout=30,
    )
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def get_catalog(refresh: bool = False) -> dict:
    global _CATALOG_CACHE, _LAST_SIG, _LAST_SIG_CHECK_TS
    now = time.monotonic()
    sig_changed = False
    if refresh or _LAST_SIG is None or (now - _LAST_SIG_CHECK_TS) > 3.0:
        cur_sig = _compute_repo_signature()
        _LAST_SIG_CHECK_TS = now
        if _LAST_SIG is not None and cur_sig != _LAST_SIG:
            sig_changed = True
        _LAST_SIG = cur_sig

    if refresh or sig_changed or _CATALOG_CACHE is None:
        has_full_handoff = (CODESK_ROOT / "docs" / "ALL_CASES_HANDOFF_20261113_ZH.md").is_file()
        if CATALOG_PATH.is_file() and (
            not has_full_handoff
            or (not refresh and not sig_changed and CATALOG_PATH.stat().st_mtime >= (_LAST_SIG[1] if _LAST_SIG else 0))
        ):
            _CATALOG_CACHE = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        else:
            try:
                _CATALOG_CACHE = _rebuild_catalog_subprocess()
            except Exception:
                if CATALOG_PATH.is_file():
                    _CATALOG_CACHE = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
                else:
                    raise
    data = copy.deepcopy(_CATALOG_CACHE)
    overrides = load_overrides()
    tuned_cnt = 0
    for t in data.get("tasks", []):
        ov = overrides.get(t["id"])
        if ov:
            t["tuning"] = ov
            if ov.get("tuning_status") and ov.get("tuning_status") != "待评估":
                tuned_cnt += 1
        else:
            t["tuning"] = {}
    data["summary"]["tuned_tasks"] = tuned_cnt
    return data


class WorkbenchHandler(BaseHTTPRequestHandler):
    server_version = "ParaGUIWorkbench/1.0"

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send_json(self, obj: object, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _serve_file(self, target: Path, allow_range: bool = False) -> None:
        if not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        ctype, _ = mimetypes.guess_type(str(target))
        ctype = ctype or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        size = target.stat().st_size
        range_hdr = self.headers.get("Range") if allow_range else None
        if range_hdr and range_hdr.startswith("bytes="):
            m = re.match(r"bytes=(\d*)-(\d*)", range_hdr)
            if m:
                start = int(m.group(1)) if m.group(1) else 0
                end = int(m.group(2)) if m.group(2) else size - 1
                end = min(end, size - 1)
                if start <= end < size:
                    length = end - start + 1
                    self.send_response(HTTPStatus.PARTIAL_CONTENT)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                    self.send_header("Content-Length", str(length))
                    self.end_headers()
                    with target.open("rb") as fh:
                        fh.seek(start)
                        self.wfile.write(fh.read(length))
                    return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        if allow_range:
            self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        with target.open("rb") as fh:
            while chunk := fh.read(65536):
                self.wfile.write(chunk)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        if path == "/api/catalog":
            refresh = qs.get("refresh", ["0"])[0] == "1"
            self._send_json(get_catalog(refresh=refresh))
            return

        if path == "/api/overrides/export":
            self._send_json({"overrides": load_overrides()})
            return

        if path == "/api/source":
            rel = qs.get("path", [""])[0]
            target = (CODESK_ROOT / rel).resolve()
            if not str(target).startswith(str(CODESK_ROOT)) or not target.is_file():
                self._send_json({"error": "未找到对应源码或报告文件"}, status=404)
                return
            raw = target.read_text(encoding="utf-8", errors="replace")
            limit = 90000
            self._send_json({"path": rel, "content": raw[:limit], "truncated": len(raw) > limit})
            return

        if path.startswith("/api/media/"):
            rel = path[len("/api/media/"):]
            target = (CODESK_ROOT / rel).resolve()
            if not str(target).startswith(str(CODESK_ROOT)):
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            self._serve_file(target, allow_range=True)
            return

        rel_static = "index.html" if path in ("/", "") else path.lstrip("/")
        target_static = (STATIC_ROOT / rel_static).resolve()
        if not str(target_static).startswith(str(STATIC_ROOT)) or not target_static.is_file():
            target_static = STATIC_ROOT / "index.html"
        self._serve_file(target_static)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json({"error": f"无效 JSON: {exc}"}, status=400)
            return

        if path == "/api/trajectory":
            try:
                bundle = load_trajectory_bundle(body)
                self._send_json(bundle)
            except Exception as exc:
                self._send_json({"error": f"轨迹加载失败: {exc}"}, status=400)
            return

        m = re.match(r"^/api/task/([^/]+)/tuning$", path)
        if m:
            task_id = m.group(1)
            saved = save_task_override(task_id, body)
            self._send_json({"ok": True, "task_id": task_id, "tuning": saved})
            return

        self._send_json({"error": "未知接口"}, status=404)


def main() -> None:
    parser = argparse.ArgumentParser(description="ParaGUI Workbench Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    if args.rebuild or not CATALOG_PATH.is_file():
        build_full_catalog()
    srv = ThreadingHTTPServer((args.host, args.port), WorkbenchHandler)
    print(f"ParaGUI 中文工作台已启动: http://{args.host}:{args.port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
