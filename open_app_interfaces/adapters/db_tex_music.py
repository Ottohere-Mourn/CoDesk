"""SQLite (DB Browser) + LaTeX/BibTeX (TeXstudio) + MuseScore 3 (.mscx) adapter."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
from typing import Any, Callable
import xml.etree.ElementTree as ET

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)


class DbTexMusicAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="db_tex_music",
        open_source_app="DB Browser / SQLite3 + TeXstudio (`pdflatex`/`bibtex`) + MuseScore 3 (`.mscx`)",
        commercial_counterparts=(
            "DataGrip / DBeaver Enterprise SQL Client (with RBAC / RoE Table Guard)",
            "Overleaf / TeXShop Build Pipeline + Finale / Sibelius MusicXML & Engraving SDK",
        ),
        commercial_format_and_sdk=(
            "Enterprise SQL clients enforce table-level access rules and open-DB locks; "
            "LaTeX toolchains audit unresolved BibTeX citations & overfull boxes; "
            "Sibelius/Finale expose pitch transposition, tempo metadata, and score PDF/WAV rendering."
        ),
        oss_raw_bypass_risk=(
            "Direct `sqlite3 .dump` on `0600` forensic DBs trips honeypot/canary tables or bypasses GUI locks; "
            "raw `.tex` edits leave undefined BibTeX citations; raw `.mscx` XML edits skip MuseScore layout engine."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "sqlite_schema_and_query (read-only SQL SELECT with optional RoE restricted-table blocklist)",
            "sqlite_execute_write (parameterized INSERT/UPDATE/DELETE, blocked if DB is open in live DB Browser GUI)",
            "latex_compile_and_preflight (`pdflatex` + `bibtex` build returning page count, undefined citations & overfull hboxes)",
            "musescore_inspect_and_transpose (inspects/transposes `<pitch>`/`<tpc>` & tempo in `.mscx` and exports PDF/WAV via `musescore3`)",
        ),
        gui_indispensable_scope=(
            "Interactive multi-table ER browsing, TeXstudio PDF synctex preview, and MuseScore staff/slur engraving polish.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="sqlite_schema_and_query",
                summary="Inspect SQLite table schemas or run a read-only SELECT query (enforcing restricted_tables RoE guard).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "sql": {"type": "string"},
                        "restricted_tables": {"type": "array", "items": {"type": "string"}},
                        "max_rows": {"type": "integer", "default": 200},
                    },
                },
            ),
            OperationSpec(
                name="sqlite_execute_write",
                summary="Execute a parameterized DML statement (UPDATE/INSERT/DELETE) on SQLite when not open in live DB Browser GUI.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "sql"],
                    "properties": {
                        "path": {"type": "string"},
                        "sql": {"type": "string"},
                        "sql_params": {"type": "array"},
                    },
                },
            ),
            OperationSpec(
                name="latex_compile_and_preflight",
                summary="Run `pdflatex` (+ `bibtex` if .bib present) and report unresolved citations, errors, and overfull boxes.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["tex_path"],
                    "properties": {
                        "tex_path": {"type": "string"},
                        "run_bibtex": {"type": "boolean", "default": True},
                    },
                },
            ),
            OperationSpec(
                name="musescore_inspect_and_transpose",
                summary="Inspect note pitches/tempo in MuseScore 3 .mscx, optionally transpose semitones, and export PDF/WAV via `musescore3`.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "semitone_shift": {"type": "integer", "default": 0},
                        "tempo_bpm": {"type": "number"},
                        "export_path": {"type": "string"},
                    },
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "sqlite_schema_and_query": self._sqlite_query,
            "sqlite_execute_write": self._sqlite_write,
            "latex_compile_and_preflight": self._latex_build,
            "musescore_inspect_and_transpose": self._musescore_op,
        }

    def _sqlite_query(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        raw_p = params.get("path") or params.get("db_path")
        if not raw_p:
            raise KeyError("path")
        db_p = Path(str(raw_p)).resolve()
        if not db_p.is_file():
            raise FileNotFoundError(str(db_p))
        blocked = {t.lower() for t in (params.get("restricted_tables") or [])}
        uri = f"{db_p.as_uri()}?mode=ro"
        with sqlite3.connect(uri, uri=True) as conn:
            tables = [
                {"name": r[0], "sql": r[1]}
                for r in conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
                if r[0].lower() not in blocked
            ]
            sql = str(params.get("sql") or "").strip()
            if not sql:
                return {"table_count": len(tables), "tables": tables}
            low_sql = sql.lower()
            if not low_sql.startswith(("select", "with", "pragma table_info")):
                raise ValueError("sqlite_schema_and_query only permits read-only SELECT/WITH queries")
            for b_tbl in blocked:
                if re.search(rf"\b{re.escape(b_tbl)}\b", low_sql):
                    raise PermissionError(f"RoE violation: access to restricted table '{b_tbl}' is forbidden")
            cur = conn.execute(sql)
            cols = [d[0] for d in (cur.description or [])]
            max_r = int(params.get("max_rows", 200))
            rows = [dict(zip(cols, row)) for row in cur.fetchmany(max_r)]
            return {"columns": cols, "row_count": len(rows), "rows": rows}

    def _sqlite_write(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        raw_p = params.get("path") or params.get("db_path")
        if not raw_p:
            raise KeyError("path")
        db_p = Path(str(raw_p)).resolve()
        if not db_p.is_file():
            raise FileNotFoundError(str(db_p))
        sql = str(params["sql"]).strip()
        sql_params = list(params.get("sql_params") or [])
        with sqlite3.connect(str(db_p)) as conn:
            cur = conn.execute(sql, sql_params)
            conn.commit()
            changed = int(cur.rowcount)
        return {"saved_db": str(db_p), "rows_affected": changed}

    def _latex_build(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        tex_p = Path(str(params["tex_path"])).resolve()
        if not tex_p.is_file():
            raise FileNotFoundError(str(tex_p))
        workdir = tex_p.parent
        stem = tex_p.stem
        pdf_cmd = ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", tex_p.name]
        with tempfile.TemporaryDirectory(prefix="oai_tex_") as td:
            tdir = Path(td)
            for item in workdir.iterdir():
                if item.is_file() and item.stat().st_size < 20_000_000:
                    shutil.copy2(item, tdir / item.name)
            cp1 = subprocess.run(pdf_cmd, cwd=str(tdir), capture_output=True, text=True, timeout=60)
            if cp1.returncode != 0:
                raise RuntimeError(f"pdflatex pass 1 failed: {(cp1.stdout + cp1.stderr)[-800:]}")
            aux_p = tdir / f"{stem}.aux"
            if bool(params.get("run_bibtex", True)) and aux_p.is_file() and "\\bibdata" in aux_p.read_text(encoding="utf-8", errors="replace"):
                subprocess.run(["bibtex", stem], cwd=str(tdir), capture_output=True, text=True, timeout=30)
                subprocess.run(pdf_cmd, cwd=str(tdir), capture_output=True, text=True, timeout=60)
            cp_final = subprocess.run(pdf_cmd, cwd=str(tdir), capture_output=True, text=True, timeout=60)
            log_txt = cp_final.stdout + "\n" + cp_final.stderr
            undef_cites = sorted(set(re.findall(r"Citation [`']([^']+)' on page \d+ undefined", log_txt)))
            overfull = len(re.findall(r"Overfull \\hbox", log_txt))
            tmp_pdf = tdir / f"{stem}.pdf"
            pdf_exists = tmp_pdf.is_file()
            pdf_out = workdir / f"{stem}.pdf"
            if pdf_exists and os.access(workdir, os.W_OK):
                try:
                    shutil.copy2(tmp_pdf, pdf_out)
                except OSError:
                    pass
        return {
            "pdf_exists": pdf_exists,
            "pdf_path": str(pdf_out if pdf_out.is_file() else tex_p.with_suffix(".pdf")),
            "undefined_citations": undef_cites,
            "overfull_hbox_count": overfull,
            "clean_build": pdf_exists and len(undef_cites) == 0,
        }

    def _musescore_op(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        shift = int(params.get("semitone_shift", 0))
        tree = ET.parse(target)
        root = tree.getroot()

        pitches_before = []
        pitches_after = []
        for note_el in root.iter("Note"):
            p_el = note_el.find("pitch")
            if p_el is not None and p_el.text and p_el.text.strip().lstrip("-").isdigit():
                pv = int(p_el.text.strip())
                pitches_before.append(pv)
                if shift != 0:
                    pv_new = pv + shift
                    p_el.text = str(pv_new)
                    # Remove stale tonal pitch class so MuseScore recomputes clean spelling on load/export
                    for tpc_tag in ("tpc", "tpc2"):
                        t_el = note_el.find(tpc_tag)
                        if t_el is not None:
                            note_el.remove(t_el)
                    pitches_after.append(pv_new)
                else:
                    pitches_after.append(pv)

        if "tempo_bpm" in params:
            bps = round(float(params["tempo_bpm"]) / 60.0, 6)
            for tmp_el in root.iter("Tempo"):
                t_val = tmp_el.find("tempo")
                if t_val is not None:
                    t_val.text = str(bps)

        if shift != 0 or "tempo_bpm" in params:
            tree.write(target, encoding="utf-8", xml_declaration=True)
            os.chmod(target, 0o600)

        exported = None
        if params.get("export_path"):
            out_p = Path(str(params["export_path"])).resolve()
            out_p.parent.mkdir(parents=True, exist_ok=True)
            ms_bin = shutil.which("musescore3") or shutil.which("mscore")
            if not ms_bin:
                raise RuntimeError("musescore3 is not installed in this image")
            env = dict(os.environ)
            env["QT_QPA_PLATFORM"] = "offscreen"
            cp = subprocess.run([ms_bin, "-o", str(out_p), str(target)], env=env, capture_output=True, text=True, timeout=60)
            if cp.returncode != 0 or not out_p.is_file():
                raise RuntimeError(f"MuseScore export failed (rc={cp.returncode}): {(cp.stdout + cp.stderr)[-600:]}")
            exported = str(out_p)

        return {
            "note_count": len(pitches_after),
            "pitches_before": pitches_before,
            "pitches_after": pitches_after,
            "exported_path": exported,
        }
