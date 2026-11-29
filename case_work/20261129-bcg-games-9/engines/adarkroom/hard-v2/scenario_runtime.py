"""Strict, one-shot loader for host-provided immutable BCG scenario JSON."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def load(path: str | Path) -> tuple[dict[str, Any], str]:
    p = Path(path).resolve(strict=True)
    data = p.read_bytes()
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError("duplicate scenario key")
            out[key] = value
        return out
    cfg = json.loads(data, object_pairs_hook=pairs, parse_constant=lambda x: (_ for _ in ()).throw(ValueError("non-finite scenario number")))
    if type(cfg) is not dict:
        raise ValueError("scenario must be an object")
    payload = dict(cfg)
    declared = payload.pop('config_sha256', None)
    actual = hashlib.sha256(canonical(payload)).hexdigest()
    if declared is not None and declared != actual:
        raise ValueError("declared config_sha256 does not match canonical scenario")
    # The declaration is authenticated metadata, not an engine setting. Strip
    # it before passing the payload to strict per-engine schema validation.
    cfg.pop('config_sha256', None)
    return cfg, actual


def exact_keys(value, fields: set[str], label: str) -> None:
    if type(value) is not dict or set(value) != fields:
        raise ValueError(f"{label} schema mismatch")


def natural(value, low: int, high: int, label: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} out of range")
    return value


def readonly_authority_paths(case_dir: str | Path, workspace: str | Path) -> bool:
    """Preflight lexical/canonical path separation; OS/container ACLs are separate evidence."""
    a, w = Path(case_dir).resolve(), Path(workspace).resolve()
    return not a.is_relative_to(w) and not w.is_relative_to(a)
