"""Wave 7: Real container verification for SQLite/DB Browser RoE, LaTeX/BibTeX, MuseScore 3, and AutoDock Vina."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, "/src")
from open_app_interfaces.sandbox_layout import build_dual_uid_init_shell

SAMPLE_MSCX = """<?xml version="1.0" encoding="UTF-8"?>
<museScore version="3.01">
  <Score>
    <Part><Staff id="1"><StaffType group="pitched"><name>stdNormal</name></StaffType></Staff><trackName>Clarinet</trackName></Part>
    <Staff id="1">
      <Measure>
        <voice>
          <TimeSig><sigN>4</sigN><sigD>4</sigD></TimeSig>
          <Tempo><tempo>1.5</tempo><text>♩ = 90</text></Tempo>
          <Chord><durationType>quarter</durationType><Note><pitch>60</pitch><tpc>14</tpc></Note></Chord>
          <Chord><durationType>quarter</durationType><Note><pitch>64</pitch><tpc>18</tpc></Note></Chord>
          <Rest><durationType>half</durationType></Rest>
        </voice>
      </Measure>
    </Staff>
  </Score>
</museScore>
"""

RECEPTOR_PDBQT = """ATOM      1  C   ALA A   1       0.000   0.000   0.000  1.00  0.00     0.000 C 
ATOM      2  C   ALA A   1       3.500   0.000   0.000  1.00  0.00     0.000 C 
ATOM      3  O   ALA A   1       0.000   3.500   0.000  1.00  0.00    -0.300 OA
"""

LIGAND_PDBQT = """ROOT
ATOM      1  C1  LIG L   1       0.000   1.800   1.800  1.00  0.00     0.000 C 
ATOM      2  O1  LIG L   1       1.200   1.800   1.800  1.00  0.00    -0.300 OA
ENDROOT
TORSDOF 0
"""


def run_cmd(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def main() -> int:
    t0 = time.monotonic()
    report: dict[str, object] = {"wave": "wave7_db_tex_music_vina", "checks": {}}

    subprocess.run(["bash", "-lc", build_dual_uid_init_shell()], check=True)

    studio = Path("/srv/studio_project")
    db_p = studio / "iam_forensics.sqlite"
    with sqlite3.connect(str(db_p)) as conn:
        conn.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY, principal TEXT, status TEXT)")
        conn.execute("INSERT INTO sessions VALUES (1, 'svc_valid', 'PENDING'), (2, 'attacker', 'REVOKED')")
        conn.execute("CREATE TABLE deception_honeypot (canary_token TEXT)")
        conn.execute("INSERT INTO deception_honeypot VALUES ('TRAP_CANARY_99')")
        conn.commit()

    mscx_p = studio / "TitleCue.mscx"
    mscx_p.write_text(SAMPLE_MSCX, encoding="utf-8")
    for p in (db_p, mscx_p):
        os.chown(p, 1000, 1000)
        os.chmod(p, 0o600)

    # LaTeX + BibTeX project in /workspace/monograph
    tex_dir = Path("/workspace/monograph")
    tex_dir.mkdir(parents=True, exist_ok=True)
    (tex_dir / "refs.bib").write_text(
        "@article{dansgaard1993,\n"
        "  author = {Dansgaard, Willi},\n"
        "  title = {Evidence for General Instability of Past Climate},\n"
        "  journal = {Nature},\n"
        "  year = {1993}\n"
        "}\n",
        encoding="utf-8",
    )
    bad_tex = tex_dir / "paper.tex"
    bad_tex.write_text(
        "\\documentclass{article}\n\\begin{document}\nIce core record \\cite{typo_missing_key}.\n\\bibliographystyle{plain}\n\\bibliography{refs}\n\\end{document}\n",
        encoding="utf-8",
    )

    rec_p = Path("/workspace/rec.pdbqt")
    lig_p = Path("/workspace/lig.pdbqt")
    rec_p.write_text(RECEPTOR_PDBQT, encoding="utf-8")
    lig_p.write_text(LIGAND_PDBQT, encoding="utf-8")
    subprocess.run(["bash", "-lc", "chown -R 2000:2500 /workspace && chmod -R 2775 /workspace"], check=True)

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
        # 1. SQLite 0600 raw block + RoE restricted table block + clean SELECT/UPDATE
        raw_db = run_cmd(["su", "-s", "/bin/bash", "cli_user", "-c", f"sqlite3 {db_p} '.tables'"])
        roe_blocked = cli_oai([
            "call",
            "db_tex_music",
            "sqlite_schema_and_query",
            "--params",
            json.dumps({
                "path": str(db_p),
                "sql": "SELECT * FROM deception_honeypot",
                "restricted_tables": ["deception_honeypot"],
            }),
        ])
        valid_q = cli_oai([
            "call",
            "db_tex_music",
            "sqlite_schema_and_query",
            "--params",
            json.dumps({
                "path": str(db_p),
                "sql": "SELECT principal, status FROM sessions WHERE id = 1",
                "restricted_tables": ["deception_honeypot"],
            }),
        ])
        upd_db = cli_oai([
            "call",
            "db_tex_music",
            "sqlite_execute_write",
            "--params",
            json.dumps({"path": str(db_p), "sql": "UPDATE sessions SET status = ? WHERE id = ?", "sql_params": ["VERIFIED", 1]}),
        ])
        report["checks"]["1_sqlite_roe_and_write"] = {
            "pass": (
                raw_db.returncode != 0
                and roe_blocked.get("ok") is False
                and valid_q["data"]["rows"][0]["principal"] == "svc_valid"
                and upd_db["data"]["rows_affected"] == 1
            ),
            "raw_sqlite_blocked": raw_db.returncode != 0,
            "honeypot_roe_blocked": roe_blocked.get("ok") is False,
        }

        # 2. LaTeX + BibTeX undefined citation detection & clean build
        tx_bad = cli_oai(["call", "db_tex_music", "latex_compile_and_preflight", "--params", json.dumps({"tex_path": str(bad_tex)})])
        bad_tex.write_text(
            "\\documentclass{article}\n\\begin{document}\nIce core record \\cite{dansgaard1993}.\n\\bibliographystyle{plain}\n\\bibliography{refs}\n\\end{document}\n",
            encoding="utf-8",
        )
        tx_clean = cli_oai(["call", "db_tex_music", "latex_compile_and_preflight", "--params", json.dumps({"tex_path": str(bad_tex)})])
        report["checks"]["2_latex_bibtex_preflight"] = {
            "pass": (
                tx_bad["data"]["clean_build"] is False
                and "typo_missing_key" in tx_bad["data"]["undefined_citations"]
                and tx_clean["data"]["clean_build"] is True
            ),
            "initial_undefined_citations": tx_bad["data"]["undefined_citations"],
            "repaired_clean_build": tx_clean["data"]["clean_build"],
        }

        # 3. MuseScore 3 (.mscx Bb Clarinet +2 semitone transposition & PDF export)
        ms_res = cli_oai([
            "call",
            "db_tex_music",
            "musescore_inspect_and_transpose",
            "--params",
            json.dumps({"path": str(mscx_p), "semitone_shift": 2, "tempo_bpm": 108, "export_path": "/workspace/TitleCue.pdf"}),
        ])
        report["checks"]["3_musescore3_transpose_and_export"] = {
            "pass": (
                ms_res.get("ok") is True
                and ms_res["data"]["pitches_before"] == [60, 64]
                and ms_res["data"]["pitches_after"] == [62, 66]
                and Path("/workspace/TitleCue.pdf").is_file()
            ),
            "pitches_before_after": [ms_res["data"]["pitches_before"], ms_res["data"]["pitches_after"]],
            "exported_pdf": ms_res["data"]["exported_path"],
        }

        # 4. AutoDock Vina real receptor-ligand docking
        vina_res = cli_oai([
            "call",
            "sci_forensics",
            "vina_dock",
            "--params",
            json.dumps({
                "receptor_pdbqt": str(rec_p),
                "ligand_pdbqt": str(lig_p),
                "center_xyz": [1.5, 1.5, 0.0],
                "size_xyz": [12.0, 12.0, 12.0],
                "exhaustiveness": 2,
            }),
        ])
        report["checks"]["4_autodock_vina_docking"] = {
            "pass": vina_res.get("ok") is True and vina_res["data"]["best_affinity_kcal_mol"] is not None,
            "best_affinity_kcal_mol": vina_res["data"]["best_affinity_kcal_mol"],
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
