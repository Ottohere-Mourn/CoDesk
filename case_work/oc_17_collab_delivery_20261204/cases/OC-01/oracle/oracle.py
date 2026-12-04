from __future__ import annotations
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from pipeline.oc_full_oracles import grade_oc01

def grade_episode(snapshot_root, receipt, run_id):
    return grade_oc01(snapshot_root, receipt, run_id)
