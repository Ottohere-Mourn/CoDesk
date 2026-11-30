"""Actor-scoped action cadence limiter and chained audit for the Hard pilot."""
from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

COOLDOWN_SECONDS = 1.5


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


class ActorCooldown:
    """Every committed world-time action (including a costed 422) starts a cooldown."""

    def __init__(self, state_path: str | Path, cooldown_seconds: float = COOLDOWN_SECONDS):
        if type(cooldown_seconds) not in (int, float) or cooldown_seconds != COOLDOWN_SECONDS:
            raise ValueError("Hard pilot cadence must be exactly 1.5 seconds")
        self.cooldown_seconds = float(cooldown_seconds)
        path = Path(state_path)
        self.audit_path = path.with_name(path.name + ".cooldown.jsonl")
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        self.last_accepted: dict[str, float] = {}
        self.sequence = 0
        self.chain_head = "0" * 64
        if self.audit_path.exists():
            # Verify existing audit records instead of appending to a corrupt chain.
            for raw in self.audit_path.read_text(encoding="utf-8").splitlines():
                item = json.loads(raw)
                claimed = item.pop("hash")
                if item.get("seq") != self.sequence + 1 or item.get("previous_hash") != self.chain_head or digest(item) != claimed:
                    raise ValueError("cooldown audit chain is corrupt")
                self.sequence += 1
                self.chain_head = claimed

    def retry_after(self, actor: str, now: float | None = None) -> float:
        now = time.monotonic() if now is None else now
        previous = self.last_accepted.get(actor)
        if previous is None:
            return 0.0
        return max(0.0, self.cooldown_seconds - (now - previous))

    def accepted(self, actor: str, now: float | None = None) -> None:
        self.last_accepted[actor] = time.monotonic() if now is None else now

    def log_throttle(self, request: dict, remaining: float) -> None:
        self._log(request, 429, "actor_cooldown", retry_after_sec=round(remaining, 3))

    def log_conflict(self, request: dict, current_revision: int) -> None:
        self._log(request, 409, "expected_revision_conflict", current_revision=current_revision)

    def log_rule_rejection(self, request: dict, new_revision: int) -> None:
        self._log(request, 422, "costed_rule_rejection", new_revision=new_revision)

    def _log(self, request: dict, status: int, code: str, **extra) -> None:
        record = {
            "seq": self.sequence + 1,
            "time_utc": datetime.now(timezone.utc).isoformat(),
            "actor": request["actor"],
            "request_id": request["request_id"],
            "request_sha256": digest(request),
            "http_status": status,
            "code": code,
            "previous_hash": self.chain_head,
        }
        record.update(extra)
        record["hash"] = digest(record)
        with self.audit_path.open("a", encoding="utf-8", newline="\n") as out:
            out.write(canonical(record) + "\n")
            out.flush()
            os.fsync(out.fileno())
        self.sequence = record["seq"]
        self.chain_head = record["hash"]
