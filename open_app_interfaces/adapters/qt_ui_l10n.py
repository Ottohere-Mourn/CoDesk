"""Qt5 Designer (`.ui`) + Qt5 Linguist (`.ts`/`.qm`) adapter with real offscreen QFontMetrics clipping preflight."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
from typing import Any, Callable
import xml.etree.ElementTree as ET

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)

_PYQT_CLIPPING_WORKER = r"""
import json, os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt5 import QtCore, QtGui, QtWidgets, uic

def main():
    req = json.loads(sys.stdin.read())
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    translator = None
    if req.get("qm_path"):
        translator = QtCore.QTranslator()
        if translator.load(str(req["qm_path"])):
            app.installTranslator(translator)
    if req.get("font_family"):
        f = app.font()
        f.setFamily(str(req["font_family"]))
        app.setFont(f)

    w = uic.loadUi(str(req["path"]))
    w.show()
    app.processEvents()

    padding_px = int(req.get("horizontal_padding_px", 16))
    overrides = req.get("text_overrides") or {}
    widgets_report = []
    clipped = []

    for child in [w, *w.findChildren(QtWidgets.QWidget)]:
        name = child.objectName()
        if not name or name.startswith("qt_"):
            continue
        rec = {
            "name": name,
            "class": child.metaObject().className(),
            "width": int(child.width()),
            "height": int(child.height()),
            "min_width": int(child.minimumWidth()),
            "min_height": int(child.minimumHeight()),
        }
        if hasattr(child, "text") and callable(child.text):
            txt = str(overrides.get(name, child.text()))
            fm = QtGui.QFontMetrics(child.font())
            req_w = int(fm.horizontalAdvance(txt)) + padding_px
            req_h = int(fm.height()) + 8
            avail_w = max(int(child.width()), int(child.minimumWidth()))
            avail_h = max(int(child.height()), int(child.minimumHeight()))
            is_clip = (bool(txt.strip()) and (req_w > avail_w or req_h > avail_h))
            rec["text"] = txt
            rec["font_family"] = child.font().family()
            rec["font_px_or_pt"] = child.font().pixelSize() if child.font().pixelSize() > 0 else child.font().pointSize()
            rec["required_width_px"] = req_w
            rec["available_width_px"] = avail_w
            rec["text_clipped"] = is_clip
            if is_clip:
                clipped.append(rec)
        widgets_report.append(rec)

    print(json.dumps({
        "widget_count": len(widgets_report),
        "clipped_count": len(clipped),
        "layout_fit_ok": len(clipped) == 0,
        "clipped_widgets": clipped,
        "widgets": widgets_report,
    }))

if __name__ == "__main__":
    main()
"""


class QtUiL10nAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="qt_ui_l10n",
        open_source_app="Qt5 Designer (.ui) + Qt5 Linguist (.ts) + `lrelease` (.qm) + PyQt5 Offscreen Inspector",
        commercial_counterparts=(
            "Apple Xcode Interface Builder (`ibtool` / AutoLayout Localization Inspector)",
            "Android Studio Layout Validation / Crowdin Localization CLI",
        ),
        commercial_format_and_sdk=(
            "Commercial HMI toolchains compile string catalogs, validate %1/%2 format specifiers, "
            "and instantiate layouts against real target fonts to detect localized string truncation."
        ),
        oss_raw_bypass_risk=(
            "Raw XML edits on .ui/.ts guess widget pixel widths by arithmetic formula without "
            "loading the actual font or verifying `lrelease` binary .qm compilation."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "inspect_ui_layout_and_clipping (real PyQt5.uic offscreen instantiation + QFontMetrics truncation check)",
            "update_ui_widgets (sets minimumSize, styleSheet, text, and SpinBox bounds on .ui)",
            "inspect_ts & update_ts_and_compile_qm (updates .ts translations, checks %1 placeholders, runs `lrelease`)",
        ),
        gui_indispensable_scope=(
            "Interactive form layout arrangement, multi-tab visual hierarchy, and dark/night-theme contrast verification.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="inspect_ui_layout_and_clipping",
                summary="Instantiate .ui offscreen via PyQt5.uic and audit actual QFontMetrics text clipping (zero image reads).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "qm_path": {"type": "string"},
                        "font_family": {"type": "string"},
                        "text_overrides": {"type": "object"},
                        "horizontal_padding_px": {"type": "integer", "default": 16},
                    },
                },
            ),
            OperationSpec(
                name="update_ui_widgets",
                summary="Update widget minimumSize, styleSheet, text, or SpinBox bounds in .ui (blocked if open in live Qt Designer).",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "widget_updates"],
                    "properties": {"path": {"type": "string"}, "widget_updates": {"type": "object"}},
                },
            ),
            OperationSpec(
                name="inspect_ts",
                summary="Inspect translation source/target strings and unfinished status in a Qt .ts catalog.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="update_ts_and_compile_qm",
                summary="Update translations in .ts (validating %1..%9 placeholders) and compile .qm via `lrelease`.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "translations"],
                    "properties": {
                        "path": {"type": "string"},
                        "translations": {"type": "object"},
                        "output_qm": {"type": "string"},
                    },
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "inspect_ui_layout_and_clipping": self._inspect_ui,
            "update_ui_widgets": self._update_ui,
            "inspect_ts": self._inspect_ts,
            "update_ts_and_compile_qm": self._update_ts_and_compile,
        }

    def _inspect_ui(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        env = dict(os.environ)
        env["HOME"] = str(ctx.get("desktop_home") or env.get("HOME") or "/home/user")
        cp = subprocess.run(
            ["python3", "-c", _PYQT_CLIPPING_WORKER],
            input=json.dumps({**params, "path": str(target)}, ensure_ascii=False),
            env=env,
            capture_output=True,
            text=True,
            timeout=45,
        )
        if cp.returncode != 0:
            raise RuntimeError(f"PyQt5.uic inspector failed (rc={cp.returncode}): {(cp.stdout + cp.stderr)[-800:]}")
        lines = [ln for ln in cp.stdout.splitlines() if ln.strip().startswith("{")]
        return json.loads(lines[-1])

    def _update_ui(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        tree = ET.parse(target)
        root = tree.getroot()
        by_name = {w.attrib["name"]: w for w in root.iter("widget") if "name" in w.attrib}

        def _set_prop(w_el: ET.Element, prop_name: str, val_tag: str, val_content: Any) -> None:
            prop = None
            for ch in w_el.findall("property"):
                if ch.attrib.get("name") == prop_name:
                    prop = ch
                    break
            if prop is None:
                prop = ET.SubElement(w_el, "property", {"name": prop_name})
            prop.clear()
            prop.set("name", prop_name)
            sub = ET.SubElement(prop, val_tag)
            if isinstance(val_content, dict):
                for sk, sv in val_content.items():
                    s_el = ET.SubElement(sub, sk)
                    s_el.text = str(sv)
            else:
                sub.text = str(val_content)

        updated = []
        for wname, umap in (params.get("widget_updates") or {}).items():
            if wname not in by_name:
                raise KeyError(f"Widget '{wname}' not found in .ui")
            w_el = by_name[wname]
            if "min_width" in umap or "min_height" in umap:
                _set_prop(
                    w_el,
                    "minimumSize",
                    "size",
                    {"width": int(umap.get("min_width", 0)), "height": int(umap.get("min_height", 0))},
                )
            if "text" in umap:
                _set_prop(w_el, "text", "string", umap["text"])
            if "styleSheet" in umap:
                _set_prop(w_el, "styleSheet", "string", umap["styleSheet"])
            for int_prop in ("minimum", "maximum", "singleStep", "value"):
                if int_prop in umap:
                    _set_prop(w_el, int_prop, "number", int(umap[int_prop]))
            updated.append(wname)

        tree.write(target, encoding="utf-8", xml_declaration=True)
        os.chmod(target, 0o600)
        return {"saved_ui": str(target), "updated_widgets": updated}

    def _inspect_ts(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        root = ET.parse(target).getroot()
        lang = root.attrib.get("language", "")
        msgs = []
        unfinished = 0
        for msg in root.iter("message"):
            src = msg.findtext("source") or ""
            tr_el = msg.find("translation")
            tr_txt = (tr_el.text or "") if tr_el is not None else ""
            tr_type = tr_el.attrib.get("type", "finished") if tr_el is not None else "missing"
            if tr_type == "unfinished" or not tr_txt.strip():
                unfinished += 1
            msgs.append({"source": src, "translation": tr_txt, "status": tr_type})
        return {"language": lang, "message_count": len(msgs), "unfinished_count": unfinished, "messages": msgs}

    def _update_ts_and_compile(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        tree = ET.parse(target)
        root = tree.getroot()
        tr_map = params.get("translations") or {}
        applied = 0
        for msg in root.iter("message"):
            src = msg.findtext("source") or ""
            if src in tr_map:
                new_tr = str(tr_map[src])
                src_tokens = set(re.findall(r"%[1-9]", src))
                tr_tokens = set(re.findall(r"%[1-9]", new_tr))
                if not src_tokens.issubset(tr_tokens):
                    raise ValueError(f"Placeholder mismatch for '{src}': expected {sorted(src_tokens)} in '{new_tr}'")
                tr_el = msg.find("translation")
                if tr_el is None:
                    tr_el = ET.SubElement(msg, "translation")
                tr_el.attrib.pop("type", None)
                tr_el.text = new_tr
                applied += 1

        tree.write(target, encoding="utf-8", xml_declaration=True)
        os.chmod(target, 0o600)

        qm_out = None
        if params.get("output_qm"):
            qm_p = Path(str(params["output_qm"])).resolve()
            qm_p.parent.mkdir(parents=True, exist_ok=True)
            cp = subprocess.run(["lrelease", str(target), "-qm", str(qm_p)], capture_output=True, text=True, timeout=30)
            if cp.returncode != 0 or not qm_p.is_file():
                raise RuntimeError(f"lrelease failed: {(cp.stdout + cp.stderr)[-500:]}")
            qm_out = str(qm_p)
        return {"saved_ts": str(target), "updated_messages": applied, "compiled_qm": qm_out}
