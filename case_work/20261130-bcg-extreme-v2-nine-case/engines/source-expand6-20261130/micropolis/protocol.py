"""Deterministic operation-log protocol; derived from the local Gridworks template."""

import copy

import hashlib

import json



def canonical(value):

    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)





def digest(value):

    return hashlib.sha256(canonical(value).encode()).hexdigest()





class RuleError(ValueError):

    def __init__(self, code, message):

        super().__init__(message)

        self.code, self.message = code, message





def require(condition, code, message):

    if not condition:

        raise RuleError(code, message)





def keys(obj, expected):

    require(type(obj) is dict and set(obj) == set(expected), "invalid_schema", "Unexpected or missing fields")





def integer(value):

    return type(value) is int





def new_document():

    return {"state": __import__("engine").initial_state(), "events": [], "chain_head": "0" * 64}





def validate_request(req):

    keys(req, ("actor", "request_id", "expected_revision", "action"))

    require(type(req["actor"]) is str and req["actor"] in ("A", "B"), "invalid_schema", "Actor must be A or B")

    require(type(req["request_id"]) is str and 1 <= len(req["request_id"]) <= 64 and req["request_id"].isascii(), "invalid_schema", "Invalid request id")

    require(integer(req["expected_revision"]) and req["expected_revision"] >= 0, "invalid_schema", "Revision must be a non-negative integer")

    require(type(req["action"]) is dict, "invalid_schema", "Action must be an object")





def apply_request(doc, req):

    """Return (new document, HTTP status, response). No mutation on exceptions.



    Rule/CAS rejections are audited; 422 rule failures burn one ordinary world step.
    Malformed
    envelopes are rejected at the protocol boundary. Idempotent retries add no log.

    """

    validate_request(req)

    prior = next((e for e in doc["events"] if e["request"]["actor"] == req["actor"] and e["request"]["request_id"] == req["request_id"]), None)

    if prior:

        if prior["request"] != req:

            raise RuleError("request_id_reused", "A request id cannot identify a different command")

        return doc, prior["http_status"], {"ok": prior["accepted"], "code": prior["code"], "message": prior["message"],

                                           "replayed": True, "applied_revision": prior["revision"], "state": copy.deepcopy(doc["state"])}

    state, before = doc["state"], digest(doc["state"])

    try:

        require(req["expected_revision"] == state["revision"], "revision_conflict", "World changed. Review fresh state before resubmitting.")

        new_state = __import__("engine").transition(state, req["action"])

        accepted, code, message, status = True, "ok", "Applied", 200

    except RuleError as exc:
        accepted, code, message = False, exc.code, exc.message
        status = 409 if code == "revision_conflict" else 422
        new_state = state if status == 409 else __import__("engine").transition(state, {"type":"advance"})
    event = {"seq": len(doc["events"]) + 1, "t": new_state["step"], "revision": new_state["revision"],

             "request": copy.deepcopy(req), "accepted": accepted, "code": code, "message": message,

             "http_status": status, "before_hash": before, "after_hash": digest(new_state), "previous_hash": doc["chain_head"]}

    event["hash"] = digest(event)

    updated = {"state": new_state, "events": doc["events"] + [event], "chain_head": event["hash"]}

    return updated, status, {"ok": accepted, "code": code, "message": message, "replayed": False,

                             "applied_revision": new_state["revision"], "state": copy.deepcopy(new_state)}





def replay(document):

    """Re-execute every accepted AND rejected request, verify entire final state."""

    keys(document, ("state", "events", "chain_head"))

    require(type(document["events"]) is list and len(document["events"]) <= 10000, "invalid_log", "Invalid event log")

    rebuilt = new_document()

    for event in document["events"]:

        require(type(event) is dict and "request" in event, "invalid_log", "Invalid event")

        rebuilt, _, _ = apply_request(rebuilt, event["request"])

        require(rebuilt["events"][-1] == event, "invalid_log", "Event diverges from deterministic replay")

    require(rebuilt == document, "state_mismatch", "Snapshot or chain does not match replay")

    return copy.deepcopy(rebuilt["state"])

