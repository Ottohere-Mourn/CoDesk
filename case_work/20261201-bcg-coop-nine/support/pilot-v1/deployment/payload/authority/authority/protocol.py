"""Shared Token REST authority for the three Coop pilot games.

The guest receives only this HTTP surface. Scenario secrets, credentials,
full state and Oracle code remain host-side. Events are hash chained and
record the actor derived from the bearer token, never a body-supplied role.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any

COOLDOWN_SECONDS = 1.5


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("ascii")).hexdigest()


class RuleError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class GameAuthority:
    """One deterministic world with role-filtered views and strict tokens."""

    def __init__(self, scenario: dict, engine: Any, credentials: dict,
                 state_path: str | Path | None = None, cooldown_seconds: float = COOLDOWN_SECONDS):
        if cooldown_seconds != COOLDOWN_SECONDS:
            raise ValueError("Coop pilot action cadence must be exactly 1.5 seconds")
        self.scenario = copy.deepcopy(scenario)
        self.engine = engine
        self.tokens = {"A": str(credentials["token_a"]), "B": str(credentials["token_b"])}
        if not all(self.tokens.values()) or self.tokens["A"] == self.tokens["B"]:
            raise ValueError("Two distinct non-empty role tokens are required")
        self.state_path = Path(state_path) if state_path else None
        self.cooldown_seconds = float(cooldown_seconds)
        self.last_committed: dict[str, float] = {}
        self.lock = threading.RLock()
        if self.state_path and self.state_path.exists():
            self.doc = json.loads(self.state_path.read_text(encoding="utf-8"))
            self.replay(self.doc)
        else:
            self.doc = {"state": engine.initial_state(self.scenario), "events": [], "chain_head": "0" * 64}
            self._persist()

    def actor_for(self, authorization: str | None) -> str | None:
        if not isinstance(authorization, str) or not authorization.startswith("Bearer "):
            return None
        supplied = authorization[7:]
        for actor, token in self.tokens.items():
            if hmac.compare_digest(supplied, token):
                return actor
        return None

    def get_state(self, authorization: str | None) -> tuple[int, dict]:
        actor = self.actor_for(authorization)
        if actor is None:
            return 401, {"error": "unauthorized"}
        view = self.engine.project_view(self.doc["state"], actor, self.scenario)
        # Defensive invariant: the API never exposes the full host authority document.
        if "events" in view or "chain_head" in view or "credentials" in view:
            raise RuntimeError("engine view attempted to expose authority internals")
        return 200, view

    def post_action(self, authorization: str | None, body: Any,
                    now: float | None = None) -> tuple[int, dict]:
        with self.lock:
            return self._post_action_locked(authorization, body, now)

    def _post_action_locked(self, authorization: str | None, body: Any,
                            now: float | None = None) -> tuple[int, dict]:
        actor = self.actor_for(authorization)
        if actor is None:
            return 401, {"error": "unauthorized"}
        if type(body) is not dict or set(body) != {"request_id", "expected_revision", "action"}:
            return 400, {"error": "invalid_envelope", "message": "Expected request_id, expected_revision, action; actor is token-bound"}
        request_id, revision, action = body["request_id"], body["expected_revision"], body["action"]
        if type(request_id) is not str or not request_id.isascii() or not 1 <= len(request_id) <= 80:
            return 400, {"error": "invalid_request_id"}
        if type(revision) is not int or revision < 0 or type(action) is not dict:
            return 400, {"error": "invalid_envelope"}
        previous = next((e for e in self.doc["events"] if e["actor"] == actor and
                         e["request_id"] == request_id and e["http_status"] in (200, 422)), None)
        if previous is not None:
            if previous["expected_revision"] != revision or previous["action"] != action:
                return 400, {"error": "request_id_reused", "message": "A committed request id cannot be reused for another command"}
            return previous["http_status"], {"ok": previous["http_status"] == 200, "replayed": True,
                "code": previous["code"], "step": self.doc["state"]["step"],
                "revision": self.doc["state"]["revision"]}
        now = time.monotonic() if now is None else now
        wait = self.cooldown_seconds - (now - self.last_committed[actor]) if actor in self.last_committed else 0.0
        if wait > 0:
            self._append_event(actor, body, 429, "actor_cooldown", "Wait before the next world action",
                               self.doc["state"], self.doc["state"], retry_after_sec=round(wait, 3))
            self._persist()
            return 429, {"error": "actor_cooldown", "message": "Wait before the next world action",
                         "retry_after_sec": round(wait, 3), "revision": self.doc["state"]["revision"]}
        state = self.doc["state"]
        if revision != state["revision"]:
            self._append_event(actor, body, 409, "revision_conflict", "World revision changed; fetch your role-filtered view",
                               state, state)
            self._persist()
            return 409, {"error": "revision_conflict", "message": "World revision changed; fetch your role-filtered view",
                         "revision": state["revision"]}
        if state.get("done"):
            self._append_event(actor, body, 409, "world_terminal", "The world is terminal", state, state)
            self._persist()
            return 409, {"error": "world_terminal", "revision": state["revision"]}
        if state["step"] >= self.scenario["step_budget"]:
            return 410, {"error": "step_budget_exhausted", "revision": state["revision"]}
        before = copy.deepcopy(state)
        try:
            updated = self.engine.transition(copy.deepcopy(state), actor, action, self.scenario)
            updated["step"] += 1
            updated["revision"] += 1
            status, code, message = 200, "ok", "Action applied"
        except RuleError as exc:
            updated = self.engine.on_rejection(copy.deepcopy(state), actor, action, self.scenario, exc)
            updated["step"] += 1
            updated["revision"] += 1
            status, code, message = 422, exc.code, exc.message
        self._append_event(actor, body, status, code, message, before, updated)
        self.doc["state"] = updated
        self._persist()
        self.last_committed[actor] = now
        if status == 422:
            return status, {"error": code, "message": message, "step": updated["step"], "revision": updated["revision"]}
        return 200, {"ok": True, "revision": updated["revision"], "step": updated["step"],
                     "accepted": True, "view": self.engine.project_view(updated, actor, self.scenario)}

    def _append_event(self, actor: str, body: dict, status: int, code: str, message: str,
                      before_state: dict, after_state: dict, **extra: Any) -> None:
        event = {"seq": len(self.doc["events"]) + 1, "actor": actor,
                 "request_id": body.get("request_id"), "expected_revision": body.get("expected_revision"),
                 "action": copy.deepcopy(body.get("action")), "http_status": status,
                 "code": code, "message": message,
                 "before_hash": digest(before_state), "after_hash": digest(after_state),
                 "previous_hash": self.doc["chain_head"]}
        event.update(extra)
        event["hash"] = digest(event)
        self.doc["events"].append(event)
        self.doc["chain_head"] = event["hash"]

    def _persist(self) -> None:
        if not self.state_path:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.state_path.parent, 0o700)
        except OSError:
            pass
        tmp = self.state_path.with_name("." + self.state_path.name + ".tmp")
        tmp.write_text(json.dumps(self.doc, ensure_ascii=True, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.state_path)

    def replay(self, document: dict | None = None) -> dict:
        """Check event hashes, deterministic accepted/rejected transitions and final snapshot."""
        doc = self.doc if document is None else document
        state = self.engine.initial_state(self.scenario)
        chain = "0" * 64
        rebuilt = []
        for record in doc["events"]:
            raw = dict(record)
            claimed = raw.pop("hash")
            if record["previous_hash"] != chain or digest(raw) != claimed:
                raise ValueError("event hash chain mismatch")
            before = digest(state)
            if before != record["before_hash"]:
                raise ValueError("event before-state hash mismatch")
            status = record["http_status"]
            if status == 200:
                state = self.engine.transition(copy.deepcopy(state), record["actor"], record["action"], self.scenario)
                state["step"] += 1
                state["revision"] += 1
            elif status == 422:
                state = self.engine.on_rejection(copy.deepcopy(state), record["actor"], record["action"], self.scenario,
                                                 RuleError(record["code"], record["message"]))
                state["step"] += 1
                state["revision"] += 1
            elif status not in (409, 429):
                raise ValueError("unknown event status in authority log")
            if digest(state) != record["after_hash"]:
                raise ValueError("event after-state hash mismatch")
            chain = claimed
            rebuilt.append(record)
        if chain != doc["chain_head"] or state != doc["state"]:
            raise ValueError("state snapshot diverges from deterministic replay")
        return copy.deepcopy(state)
