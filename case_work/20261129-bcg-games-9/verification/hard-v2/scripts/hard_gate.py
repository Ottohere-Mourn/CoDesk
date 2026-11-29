"""Narrow RAID hard-gate predicate. Never infer a mount failure from substrings."""
from pathlib import PurePosixPath
import json

RAID_FAILURE_CODES={
    'RAID_BIND_MISSING','RAID_BIND_NOT_WRITABLE','RAID_SOURCE_OUTSIDE_MOUNT',
    'RAID_MOUNT_UNAVAILABLE','RAID_MOUNT_RECEIPT_INVALID','GUEST_STORAGE_NOT_ON_RAID',
    'GUEST_VM_OVERLAY_NOT_ON_RAID','GUEST_WRITABLE_LAYER_NOT_ON_RAID',
}

def is_raid_hard_gate_failure(*, error_code=None, mount_receipt=None, marker_text=None):
    """Require a known structured failure or an exact tagged marker.

    Incidental text such as ``/mnt/raid1/...FileNotFoundError`` is not a RAID
    failure. Mount paths are validated as path components, not substring matches.
    """
    if error_code in RAID_FAILURE_CODES:
        return True
    if isinstance(marker_text,str) and marker_text.strip() in {f'[HARD_GATE:{code}]' for code in RAID_FAILURE_CODES}:
        return True
    if not isinstance(mount_receipt,dict):
        return False
    if mount_receipt.get('ok') is not True or mount_receipt.get('verified_by')!='docker inspect':
        return True
    by_target={row.get('destination'):row for row in mount_receipt.get('mounts',[]) if isinstance(row,dict)}
    for target in ('/storage','/vm-overlay'):
        row=by_target.get(target)
        if not row or row.get('type')!='bind' or row.get('rw') is not True:
            return True
        resolved=PurePosixPath(str(row.get('source','')))
        if not resolved.is_absolute() or not resolved.is_relative_to(PurePosixPath('/mnt/raid1')):
            return True
    return False

def hard_gate_error(*args,**kwargs):
    """Compatibility spelling for the prior queue helper; returns bool only."""
    return is_raid_hard_gate_failure(*args,**kwargs)
