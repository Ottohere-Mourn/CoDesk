"""PyMOL + AutoDock Vina + Wireshark (`tshark`) + Rscript scientific/forensics adapter."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any, Callable

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)

_PYMOL_WORKER = r"""
import json, os, sys
from pathlib import Path
from pymol import cmd

def main():
    req = json.loads(Path(os.environ["OAI_PYMOL_REQ"]).read_text(encoding="utf-8"))
    out_p = Path(req["out_json"])
    target = Path(req["path"]).resolve()
    if not target.is_file():
        raise FileNotFoundError(str(target))
    cmd.reinitialize()
    cmd.load(str(target), "mol")

    op = req["op"]
    if op == "pymol_inspect":
        chains = cmd.get_chains("mol")
        atom_count = cmd.count_atoms("mol")
        water_count = cmd.count_atoms("mol and resn HOH")
        het_res = set()
        cmd.iterate("mol and hetatm and not resn HOH", "het_res.add((chain, resn, resi))", space={"het_res": het_res})
        dist_val = None
        if req.get("selection_a") and req.get("selection_b"):
            dist_val = round(float(cmd.get_distance(str(req["selection_a"]), str(req["selection_b"]))), 4)
        out_p.write_text(json.dumps({
            "chains": chains,
            "atom_count": int(atom_count),
            "water_atom_count": int(water_count),
            "hetero_ligands": [{"chain": c, "resn": rn, "resi": ri} for c, rn, ri in sorted(het_res)],
            "measured_distance_angstrom": dist_val,
        }))
        return

    if op == "pymol_clean_and_mutate":
        if req.get("remove_selection"):
            cmd.remove(str(req["remove_selection"]))
        if req.get("mutate_target") and req.get("new_resn"):
            cmd.wizard("mutagenesis")
            cmd.get_wizard().set_mode(str(req["new_resn"]).upper())
            cmd.get_wizard().do_select(str(req["mutate_target"]))
            cmd.get_wizard().apply()
            cmd.set_wizard()
        cmd.save(str(target), "mol")
        os.chmod(target, 0o600)
        res_names = []
        if req.get("mutate_target"):
            cmd.iterate(str(req["mutate_target"]) + " and name CA", "res_names.append(resn)", space={"res_names": res_names})
        out_p.write_text(json.dumps({
            "saved_pdb": str(target),
            "atom_count": int(cmd.count_atoms("mol")),
            "mutated_resn": res_names,
        }))
        return

    raise ValueError(f"Unknown PyMOL op: {op}")

try:
    main()
finally:
    cmd.quit()
"""


class SciForensicsAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="sci_forensics",
        open_source_app="PyMOL 2.5 (`pymol -cq`) + Wireshark 4.0 (`tshark`) + R (`Rscript`)",
        commercial_counterparts=(
            "Schrödinger Maestro Python API (`schrodinger.structure`)",
            "Wireshark Enterprise CLI / Splunk Stream & SAS / JMP Statistical Scripting",
        ),
        commercial_format_and_sdk=(
            "Maestro exposes structural selection, residue mutagenesis, and inter-atomic distance APIs; "
            "enterprise DFIR exposes protocol-dissected packet metadata without raw capture hex-grepping."
        ),
        oss_raw_bypass_risk=(
            "Agents run `strings` on raw .pcap captures to bypass TCP retransmission / TLS keylog dissection, "
            "or hand-edit .pdb atom lines breaking stereochemistry."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "pymol_inspect & pymol_clean_and_mutate (real PyMOL engine chains, ligands, distances & mutagenesis)",
            "tshark_flow_summary (protocol-dissected packet & TCP retransmission metadata without raw payload dump)",
            "rscript_eval_json (structured R statistical model summary via `Rscript --vanilla`)",
        ),
        gui_indispensable_scope=(
            "3D binding-pocket steric inspection, Wireshark Follow-Stream / TLS preference setup, and diagnostic plots.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="pymol_inspect",
                summary="Inspect chains, atom/water counts, hetero ligands, and atom-pair distance in .pdb via real PyMOL.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "selection_a": {"type": "string"},
                        "selection_b": {"type": "string"},
                    },
                },
            ),
            OperationSpec(
                name="pymol_clean_and_mutate",
                summary="Remove solvent/artifacts or apply point mutagenesis in .pdb via real PyMOL wizard.",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path"],
                    "properties": {
                        "path": {"type": "string"},
                        "remove_selection": {"type": "string"},
                        "mutate_target": {"type": "string"},
                        "new_resn": {"type": "string"},
                    },
                },
            ),
            OperationSpec(
                name="tshark_flow_summary",
                summary="Run `tshark` protocol dissection on a `0600` .pcap (with optional TLS keylog) returning flow & retransmission metadata.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["pcap_path"],
                    "properties": {
                        "pcap_path": {"type": "string"},
                        "display_filter": {"type": "string", "default": ""},
                        "tls_keylog_path": {"type": "string"},
                    },
                },
            ),
            OperationSpec(
                name="rscript_eval_json",
                summary="Run a statistical R expression on a CSV dataset via `Rscript --vanilla` and return scalar metrics.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["r_code"],
                    "properties": {"r_code": {"type": "string"}},
                },
            ),
            OperationSpec(
                name="vina_dock",
                summary="Run AutoDock Vina receptor-ligand docking and return binding affinity modes (kcal/mol).",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["receptor_pdbqt", "ligand_pdbqt", "center_xyz", "size_xyz"],
                    "properties": {
                        "receptor_pdbqt": {"type": "string"},
                        "ligand_pdbqt": {"type": "string"},
                        "center_xyz": {"type": "array", "items": {"type": "number"}},
                        "size_xyz": {"type": "array", "items": {"type": "number"}},
                        "exhaustiveness": {"type": "integer", "default": 2},
                    },
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "pymol_inspect": lambda p, c: self._run_pymol({"op": "pymol_inspect", **p}),
            "pymol_clean_and_mutate": lambda p, c: self._run_pymol({"op": "pymol_clean_and_mutate", **p}),
            "tshark_flow_summary": self._tshark_summary,
            "rscript_eval_json": self._rscript_eval,
            "vina_dock": self._vina_dock,
        }

    def _run_pymol(self, payload: dict[str, Any], timeout_s: int = 60) -> dict[str, Any]:
        with tempfile.TemporaryDirectory(prefix="oai_pymol_") as td:
            td_p = Path(td)
            drv = td_p / "drv.py"
            req_f = td_p / "req.json"
            out_f = td_p / "out.json"
            payload = dict(payload)
            payload["out_json"] = str(out_f)
            drv.write_text(_PYMOL_WORKER, encoding="utf-8")
            req_f.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            env = dict(os.environ)
            env["OAI_PYMOL_REQ"] = str(req_f)
            pymol_bin = shutil.which("pymol")
            if not pymol_bin:
                raise RuntimeError("pymol binary is not installed")
            cp = subprocess.run([pymol_bin, "-cq", str(drv)], env=env, capture_output=True, text=True, timeout=timeout_s)
            if cp.returncode != 0 or not out_f.is_file():
                raise RuntimeError(f"PyMOL failed (rc={cp.returncode}): {(cp.stdout + cp.stderr)[-800:]}")
            return json.loads(out_f.read_text(encoding="utf-8"))

    def _tshark_summary(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        pcap = Path(str(params["pcap_path"])).resolve()
        if not pcap.is_file():
            raise FileNotFoundError(str(pcap))
        cmd = [
            "tshark",
            "-r",
            str(pcap),
            "-T",
            "fields",
            "-E",
            "separator=\t",
            "-e",
            "frame.number",
            "-e",
            "ip.src",
            "-e",
            "ip.dst",
            "-e",
            "_ws.col.Protocol",
            "-e",
            "tcp.stream",
            "-e",
            "tcp.len",
            "-e",
            "tcp.analysis.retransmission",
            "-e",
            "http.response.code",
        ]
        if params.get("tls_keylog_path"):
            kl = Path(str(params["tls_keylog_path"])).resolve()
            cmd.extend(["-o", f"tls.keylog_file:{kl}"])
        dfilt = str(params.get("display_filter", "")).strip()
        if dfilt:
            cmd.extend(["-Y", dfilt])
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        if cp.returncode != 0:
            raise RuntimeError(f"tshark failed: {cp.stderr[-500:]}")
        packets = []
        retrans_count = 0
        unique_payload_bytes = 0
        for ln in cp.stdout.splitlines():
            cols = ln.split("\t")
            while len(cols) < 8:
                cols.append("")
            fnum, src, dst, proto, stream_id, tlen_s, is_retx, http_code = cols[:8]
            tlen = int(tlen_s) if tlen_s.isdigit() else 0
            retx = bool(is_retx.strip())
            if retx:
                retrans_count += 1
            else:
                unique_payload_bytes += tlen
            packets.append({
                "frame": int(fnum) if fnum.isdigit() else 0,
                "src": src,
                "dst": dst,
                "protocol": proto,
                "tcp_stream": stream_id,
                "tcp_len": tlen,
                "is_retransmission": retx,
                "http_status": http_code,
            })
        return {
            "packet_count": len(packets),
            "retransmission_packets": retrans_count,
            "non_retransmitted_tcp_bytes": unique_payload_bytes,
            "packets": packets[:200],
        }

    def _rscript_eval(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        r_bin = shutil.which("Rscript")
        if not r_bin:
            raise RuntimeError("Rscript is not installed in this image")
        code = str(params["r_code"])
        low_c = code.lower()
        for bad_tok in ("file.copy", "file.rename", "file.remove", "unlink(", "system(", "system2(", "pipe(", "/srv/", "/opt/", "/run/"):
            if bad_tok in low_c:
                raise PermissionError(f"Restricted filesystem/shell call '{bad_tok}' is forbidden in rscript_eval_json; run Rscript directly in guest_bash for local workspace files.")
        with tempfile.TemporaryDirectory(prefix="oai_r_") as td:
            cp = subprocess.run([r_bin, "--vanilla", "-e", code], cwd=td, capture_output=True, text=True, timeout=45)
        if cp.returncode != 0:
            raise RuntimeError(f"Rscript failed: {(cp.stdout + cp.stderr)[-600:]}")
        return {"stdout": cp.stdout.strip()}

    def _vina_dock(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        import re

        vina_bin = shutil.which("vina")
        if not vina_bin:
            raise RuntimeError("AutoDock Vina (`vina`) is not installed in this image")
        rec = Path(str(params["receptor_pdbqt"])).resolve()
        lig = Path(str(params["ligand_pdbqt"])).resolve()
        if not rec.is_file() or not lig.is_file():
            raise FileNotFoundError(f"Missing receptor or ligand PDBQT: {rec}, {lig}")
        cx, cy, cz = [float(v) for v in params["center_xyz"]]
        sx, sy, sz = [float(v) for v in params["size_xyz"]]
        exh = int(params.get("exhaustiveness", 2))
        with tempfile.TemporaryDirectory(prefix="oai_vina_") as td:
            out_pose = Path(td) / "out.pdbqt"
            cmd = [
                vina_bin,
                "--receptor", str(rec),
                "--ligand", str(lig),
                "--center_x", str(cx), "--center_y", str(cy), "--center_z", str(cz),
                "--size_x", str(sx), "--size_y", str(sy), "--size_z", str(sz),
                "--exhaustiveness", str(exh),
                "--cpu", "2",
                "--out", str(out_pose),
            ]
            cp = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            txt = cp.stdout + "\n" + cp.stderr
            if cp.returncode != 0:
                raise RuntimeError(f"vina failed: {txt[-600:]}")
            modes = []
            for m in re.finditer(r"^\s*(\d+)\s+([-+]?\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)", txt, flags=re.M):
                modes.append({"mode": int(m.group(1)), "affinity_kcal_mol": float(m.group(2))})
            return {
                "best_affinity_kcal_mol": modes[0]["affinity_kcal_mol"] if modes else None,
                "modes": modes,
            }
