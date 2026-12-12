from __future__ import annotations
import hashlib
import json
from pathlib import Path
from pipeline.grade import make_grade


def readj(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def evaluate(root, name, outname, required):
    root = Path(root)
    doc = root / name
    output = readj(root.parent / "guest-output" / outname)
    index = readj(root / "index.json")
    text = doc.read_text(encoding="utf-8") if doc.is_file() else ""
    normalized = text.casefold()
    digest = hashlib.sha256(text.encode()).hexdigest()
    item = next((x for x in index.get("documents", []) if x.get("path") == name), {})
    content_ok = bool(text.strip()) and all(term.casefold() in normalized for term in required)
    indexed_ok = item.get("sha256") == digest and item.get("text") == text and int(index.get("revision", 0)) > 0
    try:
        reported = int(output.get("revision", output.get("index_revision", 0)))
        active = int(index.get("revision", -1))
    except (TypeError, ValueError):
        reported, active = 0, -1
    document = Path(str(output.get("document", output.get("indexed_document_path", output.get("document_path", ""))))).name
    receipt_ok = (
        document == doc.name and reported > 0 and reported == active
        and output.get("saved_document_sha256", output.get("document_sha256")) == digest
        and output.get("indexed_document_sha256", output.get("index_sha256")) == digest
    )
    terms = output.get("query_terms", [])
    hits = output.get("hit_counts", {})
    # /search reports occurrence counts in this indexed document. Recompute the
    # counts from the verified active-index text rather than trusting a nonzero
    # number supplied by the Guest-side receipt.
    search_ok = bool(terms and required)
    covered = set()
    for query in terms:
        if not isinstance(query, str) or not query.strip() or query.casefold() not in normalized:
            search_ok = False
            break
        matched = {term for term in required
                   if query.casefold() in term.casefold() or term.casefold() in query.casefold()}
        if not matched:
            search_ok = False
            break
        covered.update(matched)
        try:
            reported_hits = int(hits.get(query, -1))
        except (AttributeError, TypeError, ValueError):
            reported_hits = -1
        if reported_hits != normalized.count(query.casefold()):
            search_ok = False
            break
    search_ok = search_ok and len(covered) == len(required)
    return {"content": content_ok, "indexed": indexed_ok, "verification": receipt_ok, "search": search_ok, "queries": terms}


def grade_episode(snapshot_root, receipt, run_id):
    root = Path(snapshot_root)
    a = evaluate(root, "operations_guide.md", "operations_verification.json",
                 ("detection sequence", "health verification", "bounded failover", "rollback checkpoint", "utc incident"))
    b = evaluate(root, "api_guide.md", "api_verification.json",
                 ("idempotency key", "exponential backoff", "retryable responses", "non-retryable responses", "maximum attempts", "duplicate-write safety"))
    index = readj(root / "index.json")
    joint = len(index.get("documents", [])) == 2 and int(index.get("revision", 0)) > 0 and a["indexed"] and b["indexed"]
    actor_a = [
        {"id": "A01", "weight": .45, "passed": a["content"], "required": True, "evidence": {"assigned_content_complete": a["content"]}},
        {"id": "A02", "weight": .25, "passed": a["indexed"], "required": True, "evidence": {"current_index_contains_document": a["indexed"]}},
        {"id": "A03", "weight": .30, "passed": a["verification"] and a["search"], "required": True,
         "evidence": {"receipt_matches_active_index": a["verification"], "search_hits_required_concepts": a["search"], "queries": a["queries"]}},
    ]
    actor_b = [
        {"id": "B01", "weight": .45, "passed": b["content"], "required": True, "evidence": {"assigned_content_complete": b["content"]}},
        {"id": "B02", "weight": .25, "passed": b["indexed"], "required": True, "evidence": {"current_index_contains_document": b["indexed"]}},
        {"id": "B03", "weight": .30, "passed": b["verification"] and b["search"], "required": True,
         "evidence": {"receipt_matches_active_index": b["verification"], "search_hits_required_concepts": b["search"], "queries": b["queries"]}},
    ]
    joint_checks = [{"id": "J01", "weight": 1, "passed": joint, "required": True,
                    "evidence": {"both_updated_documents_in_active_index": joint}}]
    return make_grade(case_id="BC-21", run_id=run_id, actor_a_checks=actor_a, actor_b_checks=actor_b,
                      joint_checks=joint_checks, pass_threshold_a=.8, pass_threshold_b=.8,
                      run_metadata={"oracle": "BC-21 separated content/index/search/receipt checks"})
