#!/usr/bin/env python3
"""Fail-closed BCG wrapper proving hooks are active before OSWorld starts."""
from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path


if os.environ.get("CODEDESK_BCG_BOOTSTRAP_REQUIRED") != "1":
    raise SystemExit("BCG bootstrap guard was not enabled")
if not os.environ.get("CODEDESK_BC_CAPTURE_PLAN"):
    raise SystemExit("BCG capture plan is missing")
if not os.environ.get("CODEDESK_BCG_MOUNT_RECEIPT"):
    raise SystemExit("BCG pre-Actor mount gate receipt path is missing")

# sitecustomize executes before this script.  Require both the synchronous
# screenshot gate and Docker /storage bind hook to be installed; otherwise a
# Python startup import warning must not degrade into an unguarded run.
from pipeline.runner_hooks import formal_capture
if not getattr(formal_capture._stage_and_setup, "_bcg_preflight_gate", False):
    raise SystemExit("BCG synchronous preflight hook was not installed")
from docker.models.containers import ContainerCollection

def _contains_storage_patch(function, seen=None):
    seen = seen or set()
    if id(function) in seen:
        return False
    seen.add(id(function))
    if getattr(function, "_bc_raid_storage_patch", False):
        return True
    for cell in getattr(function, "__closure__", None) or ():
        try:
            value = cell.cell_contents
        except ValueError:
            continue
        if callable(value) and _contains_storage_patch(value, seen):
            return True
    return False

if not _contains_storage_patch(ContainerCollection.run):
    raise SystemExit("BCG explicit /storage RAID bind hook was not installed")

if len(sys.argv) < 2 or sys.argv[1] != "run":
    raise SystemExit("BCG bootstrap only permits the formal oscombo run entrypoint")
sys.argv[0] = "oscombo"
runpy.run_module("oscombo", run_name="__main__")
