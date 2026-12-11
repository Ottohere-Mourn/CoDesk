"""Case-local bridge to the bundled deterministic C13-C24 judge."""
from __future__ import annotations
from pathlib import Path
import importlib.util

CASE_NUMBER=16
try:
    from .c13c24_grade import score_desktop
except ImportError:
    _path=Path(__file__).with_name("c13c24_grade.py")
    _spec=importlib.util.spec_from_file_location("conc_c13c24_grade",_path)
    _module=importlib.util.module_from_spec(_spec)
    assert _spec and _spec.loader
    _spec.loader.exec_module(_module)
    score_desktop=_module.score_desktop

def grade(files:dict,metrics:dict,extra:dict|None=None)->dict:
    return score_desktop(CASE_NUMBER,files,metrics,extra or {})
