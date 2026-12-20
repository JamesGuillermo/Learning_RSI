"""Proof UI, Human Approval Queue, and Data Ownership APIs for crsi-ui (Plan 11, Phase 11.2a).

100% zero-dependency Python 3.11+ stdlib (`< 450` lines):
- Serves validated auditable scorecards exclusively via `build_auditable_scorecard(...)`.
- Enforces zero-mutation fail-closed promotion firewall (`verify_promotion_gates`) for the
  `global_candidate -> global_verified` Human Approval Queue.
- Provides Data Ownership inspect / export / supersede / delete controls with best-effort
  `redaction_caveat`, locked atomic writes, and derived SQLite index sync.
"""
from __future__ import annotations

from http import HTTPStatus
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from crsi_kit.aegl_feed import build_aegl_feed
from crsi_kit.aegl_promotion import rollback_promotion
from crsi_kit.control_observer import load_observer_records
from crsi_kit.convo_quarantine import _lock_path_for, scan_conversations
from crsi_kit.convo_store import conversations_path, load_conversations
from crsi_kit.gist_store import archive_gist, get_gist, gists_path, load_gists, revise_gist
from crsi_kit.memory_index import sync_index
from crsi_kit.promotion_firewall import (
    COALA_STORE_CLASSIFICATION, UNVERIFIED_CANDIDATE_TAG, tag_unverified_candidate, verify_promotion_gates,
)
from crsi_kit.rule_store import (
    RuleJournalError, _retract_global_rule_if_present, approve_rule, archive_rule, contest_rule, get_rule,
    global_rules_lock_path, global_rules_path, load_global_rules, load_rules, promote_rule_to_global,
    rules_path_for, supersede_rule,
)
from crsi_kit.scorecard_export import (
    build_auditable_scorecard, export_scorecard_csv, export_scorecard_json, export_scorecard_markdown,
)
from crsi_kit.sim_store import (
    atomic_write_text, file_lock, global_lessons_path, load_ledger, resolve_home_dir, sanitize_text,
)

PROOF_UI_JS_PLACEHOLDER = "/* __CRSI_PROOF_UI_JS__ */"
OWNERSHIP_EXPORT_SCHEMA = "crsi.data_ownership_export.v1"
REDACTION_CAVEAT = (
    "Best-effort regex/pattern sanitization applied; manual review is required before sharing "
    "externally because novel secrets, proprietary identifiers, or domain-specific PII may remain."
)
_FORBIDDEN_OBSERVER_FILENAMES = frozenset({
    "conversations.jsonl", "conversations_quarantine.jsonl", "crsi_rules.jsonl",
    "global_rules.jsonl", "gists.jsonl", "lessons.jsonl", ".crsi_events.jsonl",
})
_VALID_OWNERSHIP_STORES = ("local_rules", "global_rules", "gists", "conversations")
_SCORECARD_ROUTES = {
    "/api/proof/scorecard.json": ("application/json; charset=utf-8", export_scorecard_json, "scorecard.json"),
    "/api/proof/scorecard.csv": ("text/csv; charset=utf-8", export_scorecard_csv, "scorecard.csv"),
    "/api/proof/scorecard.md": ("text/markdown; charset=utf-8", export_scorecard_markdown, "SCORECARD.md"),
}

__all__ = [
    "OWNERSHIP_EXPORT_SCHEMA", "PROOF_UI_JS_PLACEHOLDER", "REDACTION_CAVEAT",
    "collect_approval_queue", "collect_ownership_inventory", "handle_proof_get", "handle_proof_post",
]


def _sync_derived_index(root: Path, home_dir: str | Path | None) -> bool:
    try:
        sync_index(root, include_global=True, home_dir=home_dir, force=True)
        return True
    except Exception:  # noqa: BLE001
        return False


def _parse_json_body(body_bytes: bytes) -> dict[str, Any]:
    if not body_bytes or not body_bytes.strip():
        return {}
    try:
        parsed = json.loads(body_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON request body: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("JSON request body must be an object.")
    return parsed


def _sanitize_recursive(value: Any) -> Any:
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, list):
        return [_sanitize_recursive(item) for item in value]
    return {str(k): _sanitize_recursive(v) for k, v in value.items()} if isinstance(value, dict) else value


def _resolve_allowed_observer_logs(root: Path, home_dir: str | Path | None, raw_logs: list[str]) -> list[Path]:
    """Allowlist `log=` strictly to `.jsonl` observer files under `project_dir` or `$CRSI_HOME/.crsi/`."""
    resolved_root = root.resolve()
    crsi_dir = (resolve_home_dir(home_dir) / ".crsi").resolve()
    approved: list[Path] = []
    for raw in raw_logs:
        text = str(raw or "").strip()
        if not text:
            continue
        candidate = Path(text)
        if ".." in candidate.parts:
            raise ValueError(f"Path traversal is forbidden in log parameter: {text!r}")
        resolved = candidate.resolve() if candidate.is_absolute() else (resolved_root / candidate).resolve()
        if not (resolved.is_relative_to(resolved_root) or resolved.is_relative_to(crsi_dir)):
            raise ValueError("Observer log path must reside inside the project directory or $CRSI_HOME/.crsi/.")
        if resolved.suffix.lower() != ".jsonl":
            raise ValueError("Observer log path must be a .jsonl file.")
        if resolved.name.lower() in _FORBIDDEN_OBSERVER_FILENAMES:
            raise ValueError(f"Non-observer store file '{resolved.name}' is forbidden as an observer log.")
        if not resolved.is_file():
            raise ValueError(f"Observer log file not found: {resolved.name}")
        if not load_observer_records(resolved):
            raise ValueError(f"Observer log '{resolved.name}' contains no valid observer records.")
        approved.append(resolved)
    return approved


def _build_validated_scorecard_from_query(root: Path, home_dir: str | Path | None, qs: dict[str, list[str]]) -> dict[str, Any]:
    raw_logs = [part.strip() for item in (qs.get("log") or []) for part in item.split(",") if part.strip()]
    observer_logs = _resolve_allowed_observer_logs(root, home_dir, raw_logs) if raw_logs else None
    raw_tier = (qs.get("evidence_tier") or [""])[0].strip() or None
    return build_auditable_scorecard(
        observer_logs=observer_logs, project_dir=root, include_ledger=True, evidence_tier_override=raw_tier,
    )


def _load_unverified_candidate_lessons(home_dir: str | Path | None, limit: int = 50) -> list[dict[str, Any]]:
    lpath = global_lessons_path(home_dir)
    if not lpath.is_file():
        return []
    out: list[dict[str, Any]] = []
    try:
        for line in lpath.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                out.append({
                    **tag_unverified_candidate(obj),
                    "advisory_tag": UNVERIFIED_CANDIDATE_TAG,
                    "promotion_policy": "Advisory only; requires SIM-XXXX provenance, secret scrubbing, and explicit rule approval.",
                })
    except OSError:
        return []
    return list(reversed(out))[:limit]


def collect_approval_queue(
    project_dir: str | Path, *, home_dir: str | Path | None = None, ledger_name: str = "sim_ledger.json",
) -> dict[str, Any]:
    """Collect `global_candidate -> global_verified` queue items with live firewall gate status."""
    root = Path(project_dir).resolve()
    origin_project = root.name
    local_rules = load_rules(root, ledger_name=ledger_name) if rules_path_for(root).is_file() else []
    global_rules = load_global_rules(home_dir=home_dir) if global_rules_path(home_dir).is_file() else []
    promoted_keys = {
        str(gr.get("global_key") or f"{gr.get('origin_project', '')}:{gr.get('rule_id', '')}")
        for gr in global_rules
    }
    pending_rules: list[dict[str, Any]] = []
    for rule in local_rules:
        status, rid = str(rule.get("status") or ""), str(rule.get("rule_id") or "")
        if status in ("archived", "superseded") or f"{origin_project}:{rid}" in promoted_keys:
            continue
        gate_report = verify_promotion_gates(root, rid, home_dir=home_dir, ledger_name=ledger_name)
        gates = gate_report["gates"]
        pending_rules.append({
            "rule_id": rid, "status": status, "current_scope": "project_private",
            "target_scope": "global_verified", "when": rule.get("when", ""),
            "action_do": rule.get("action_do", ""), "action_avoid": rule.get("action_avoid", ""),
            "because": rule.get("because", ""), "source_refs": list(rule.get("source_refs") or []),
            "scope": dict(rule.get("scope") or {}), "gates": gates,
            "pre_approval_ready": bool(gates["secret_scrubbed"] and gates["verifiable_provenance"]),
            "violations": list(gate_report.get("violations") or []),
        })
    pending_rules.sort(key=lambda r: (0 if r["pre_approval_ready"] else 1, str(r["rule_id"])))
    verified_global = [{**gr, "scope_class": "global_verified", "authority": "canonical"} for gr in global_rules]
    unverified_lessons = _load_unverified_candidate_lessons(home_dir)
    return {
        "project": origin_project, "pending_count": len(pending_rules),
        "verified_count": len(verified_global), "unverified_lessons_count": len(unverified_lessons),
        "pending_rules": pending_rules, "global_verified_rules": verified_global,
        "unverified_candidate_lessons": unverified_lessons,
    }


def _decide_approval_queue(root: Path, home_dir: str | Path | None, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    rule_id = str(payload.get("rule_id") or "").strip()
    decision = str(payload.get("decision") or "").strip().lower()
    review_note = str(payload.get("review_note") or "").strip()
    if not rule_id:
        return HTTPStatus.BAD_REQUEST, {"error": "Missing required field 'rule_id'."}
    if decision not in ("approve", "reject"):
        return HTTPStatus.BAD_REQUEST, {"error": "Field 'decision' must be 'approve' or 'reject'."}
    if decision == "approve":
        # Zero-mutation fail-closed check BEFORE calling approve_rule(...)
        pre_gate = verify_promotion_gates(root, rule_id, home_dir=home_dir)
        gates = pre_gate["gates"]
        if not (gates["secret_scrubbed"] and gates["verifiable_provenance"]):
            return HTTPStatus.BAD_REQUEST, {
                "error": "Promotion firewall blocked approval before mutation: secret_scrubbed and verifiable_provenance gates must both pass.",
                "rule_id": rule_id, "mutated": False, "gates": gates, "violations": pre_gate["violations"],
            }
        try:
            rule = get_rule(root, rule_id)
        except (KeyError, ValueError, RuleJournalError) as exc:
            return HTTPStatus.NOT_FOUND, {"error": str(exc), "mutated": False}
        if rule["status"] in ("candidate", "contested"):
            approve_rule(root, rule_id, review_note=review_note, promote_global=False, home_dir=home_dir)
        elif rule["status"] != "active":
            return HTTPStatus.BAD_REQUEST, {"error": f"Rule '{rule_id}' in status '{rule['status']}' cannot be promoted.", "mutated": False}
        post_gate = verify_promotion_gates(root, rule_id, home_dir=home_dir)
        if not post_gate["eligible"]:
            return HTTPStatus.BAD_REQUEST, {
                "error": "Promotion firewall rejected global promotion after verification.",
                "rule_id": rule_id, "gates": post_gate["gates"], "violations": post_gate["violations"],
            }
        promoted = promote_rule_to_global(root, rule_id, home_dir=home_dir)
        return HTTPStatus.OK, {
            "ok": True, "decision": "approve", "rule_id": rule_id, "scope": "global_verified",
            "gates": post_gate["gates"], "promoted": promoted, "index_synced": _sync_derived_index(root, home_dir),
        }
    try:
        rule = get_rule(root, rule_id)
    except (KeyError, ValueError, RuleJournalError) as exc:
        return HTTPStatus.NOT_FOUND, {"error": str(exc)}
    try:
        if rule["status"] == "active" and payload.get("contradicting_refs"):
            updated = contest_rule(root, rule_id, source_refs=payload["contradicting_refs"], review_note=review_note, home_dir=home_dir)
            action_taken = "contested"
        else:
            updated = archive_rule(root, rule_id, review_note=review_note, home_dir=home_dir)
            action_taken = "archived"
    except (KeyError, ValueError, RuleJournalError) as exc:
        return HTTPStatus.BAD_REQUEST, {"error": str(exc)}
    return HTTPStatus.OK, {
        "ok": True, "decision": "reject", "action": action_taken, "rule_id": rule_id,
        "status": updated.get("status"), "global_retracted": bool(updated.get("global_retracted")),
        "index_synced": _sync_derived_index(root, home_dir),
    }


def _retract_global_rule_by_key(home_dir: str | Path | None, target_key: str) -> bool:
    gpath = global_rules_path(home_dir)
    if not gpath.is_file():
        return False
    with file_lock(global_rules_lock_path(home_dir), timeout=15.0):
        if not gpath.is_file():
            return False
        kept, removed = [], False
        for line in gpath.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            key = str(item.get("global_key") or f"{item.get('origin_project', '')}:{item.get('rule_id', '')}")
            if key == target_key or str(item.get("rule_id") or "") == target_key:
                removed = True
            else:
                kept.append(item)
        if not removed:
            return False
        atomic_write_text(gpath, ("\n".join(json.dumps(it, ensure_ascii=False) for it in kept) + "\n") if kept else "")
        return True


def _delete_conversation_turn_atomic(home_dir: str | Path | None, turn_id: str) -> bool:
    """Atomically remove a conversation turn under `file_lock` via temp-file replace."""
    cpath = conversations_path(home_dir=home_dir)
    if not cpath.is_file():
        return False
    with file_lock(_lock_path_for(cpath), timeout=15.0):
        if not cpath.is_file():
            return False
        valid_rows, _, issues = scan_conversations(cpath)
        if issues:
            raise ValueError(f"Conversation journal has {len(issues)} corrupt line(s); repair before delete.")
        kept = [row for row in valid_rows if str(row.get("turn_id") or "") != turn_id]
        if len(kept) == len(valid_rows):
            return False
        atomic_write_text(cpath, ("\n".join(json.dumps(row, ensure_ascii=False) for row in kept) + "\n") if kept else "")
        return True


def collect_ownership_inventory(
    project_dir: str | Path, *, home_dir: str | Path | None = None, store: str = "all", include_all_projects: bool = False,
) -> dict[str, Any]:
    """Inspect canonical memory records with CoALA classification for Data Ownership UI."""
    root = Path(project_dir).resolve()
    stores_req = list(_VALID_OWNERSHIP_STORES) if store in ("", "all") else [store]
    for s in stores_req:
        if s not in _VALID_OWNERSHIP_STORES:
            raise ValueError(f"Unknown store {s!r}; expected one of: all, {', '.join(_VALID_OWNERSHIP_STORES)}")
    records: dict[str, list[dict[str, Any]]] = {}
    if "local_rules" in stores_req:
        meta = COALA_STORE_CLASSIFICATION["crsi_rules.jsonl"]
        records["local_rules"] = [{**r, "id": r["rule_id"], "store": "local_rules", **meta} for r in (load_rules(root) if rules_path_for(root).is_file() else [])]
    if "global_rules" in stores_req:
        meta = COALA_STORE_CLASSIFICATION["global_rules.jsonl"]
        records["global_rules"] = [{**r, "id": str(r.get("global_key") or r.get("rule_id") or ""), "store": "global_rules", **meta} for r in (load_global_rules(home_dir=home_dir) if global_rules_path(home_dir).is_file() else [])]
    if "gists" in stores_req:
        meta = COALA_STORE_CLASSIFICATION["gists.jsonl"]
        records["gists"] = [{**g, "id": g["gist_id"], "store": "gists", **meta} for g in (load_gists(home_dir=home_dir) if gists_path(home_dir).is_file() else [])]
    if "conversations" in stores_req:
        meta = COALA_STORE_CLASSIFICATION["conversations.jsonl"]
        rows = load_conversations(project=None if include_all_projects else root.name, home_dir=home_dir) if conversations_path(home_dir).is_file() else []
        records["conversations"] = [{**t, "id": t["turn_id"], "store": "conversations", **meta} for t in reversed(rows)]
    ledger_path = root / "sim_ledger.json"
    return {
        "project": root.name, "store_filter": store or "all",
        "counts": {k: len(v) for k, v in records.items()},
        "sim_ledger_entries": len((load_ledger(ledger_path).get("entries") or [])) if ledger_path.is_file() else 0,
        "records": records,
    }


def _export_ownership_bundle(root: Path, home_dir: str | Path | None, *, store: str, record_id: str | None = None) -> dict[str, Any]:
    inv = collect_ownership_inventory(root, home_dir=home_dir, store=store)
    exported: dict[str, list[dict[str, Any]]] = {}
    matched = 0
    for s_name, items in inv["records"].items():
        filtered = [it for it in items if str(it.get("id") or "") == record_id] if record_id else items
        matched += len(filtered)
        exported[s_name] = [_sanitize_recursive(it) for it in filtered]
    if record_id and matched == 0:
        raise KeyError(f"Record '{record_id}' not found in store '{store}'.")
    return {
        "schema": OWNERSHIP_EXPORT_SCHEMA, "project": root.name, "store": store or "all",
        "record_id": record_id, "record_count": matched, "redaction_caveat": REDACTION_CAVEAT, "records": exported,
    }


def _handle_ownership_supersede(root: Path, home_dir: str | Path | None, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    store, record_id = str(payload.get("store") or "").strip(), str(payload.get("id") or "").strip()
    if not record_id:
        return HTTPStatus.BAD_REQUEST, {"error": "Missing required field 'id'."}
    if store == "local_rules":
        try:
            updated = supersede_rule(
                root, record_id, by_rule_id=str(payload.get("by_rule_id") or "").strip(),
                review_note=str(payload.get("review_note") or "").strip(), home_dir=home_dir,
            )
        except (KeyError, ValueError, RuleJournalError) as exc:
            return HTTPStatus.BAD_REQUEST, {"error": str(exc)}
        return HTTPStatus.OK, {"ok": True, "store": store, "record": updated, "index_synced": _sync_derived_index(root, home_dir)}
    if store == "gists":
        try:
            revised = revise_gist(
                record_id, summary=payload.get("summary"), concept_tags=payload.get("concept_tags"),
                note=str(payload.get("note") or "").strip(), home_dir=home_dir,
            )
        except (KeyError, ValueError) as exc:
            return HTTPStatus.BAD_REQUEST, {"error": str(exc)}
        return HTTPStatus.OK, {"ok": True, "store": store, "record": revised, "index_synced": _sync_derived_index(root, home_dir)}
    return HTTPStatus.BAD_REQUEST, {"error": "Supersede is supported only for 'local_rules' and 'gists'."}


def _handle_ownership_delete(root: Path, home_dir: str | Path | None, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    store, record_id = str(payload.get("store") or "").strip(), str(payload.get("id") or "").strip()
    note = str(payload.get("note") or payload.get("review_note") or "").strip()
    if not record_id:
        return HTTPStatus.BAD_REQUEST, {"error": "Missing required field 'id'."}
    if store == "local_rules":
        try:
            updated = archive_rule(root, record_id, review_note=note, home_dir=home_dir)
        except (KeyError, ValueError, RuleJournalError) as exc:
            return HTTPStatus.BAD_REQUEST, {"error": str(exc)}
        return HTTPStatus.OK, {"ok": True, "store": store, "action": "archived", "record": updated, "index_synced": _sync_derived_index(root, home_dir)}
    if store == "global_rules":
        if not (_retract_global_rule_by_key(home_dir, record_id) or _retract_global_rule_if_present(root, record_id, home_dir=home_dir)):
            return HTTPStatus.NOT_FOUND, {"error": f"Global rule '{record_id}' not found."}
        return HTTPStatus.OK, {"ok": True, "store": store, "action": "retracted", "id": record_id, "index_synced": _sync_derived_index(root, home_dir)}
    if store == "gists":
        try:
            get_gist(record_id, home_dir=home_dir)
            updated = archive_gist(record_id, note=note, home_dir=home_dir)
        except (KeyError, ValueError) as exc:
            return HTTPStatus.BAD_REQUEST, {"error": str(exc)}
        return HTTPStatus.OK, {"ok": True, "store": store, "action": "archived", "record": updated, "index_synced": _sync_derived_index(root, home_dir)}
    if store == "conversations":
        try:
            removed = _delete_conversation_turn_atomic(home_dir, record_id)
        except ValueError as exc:
            return HTTPStatus.BAD_REQUEST, {"error": str(exc)}
        if not removed:
            return HTTPStatus.NOT_FOUND, {"error": f"Conversation turn '{record_id}' not found."}
        return HTTPStatus.OK, {"ok": True, "store": store, "action": "deleted", "id": record_id, "index_synced": _sync_derived_index(root, home_dir)}
    return HTTPStatus.BAD_REQUEST, {"error": f"Unknown store {store!r}; expected one of: {', '.join(_VALID_OWNERSHIP_STORES)}"}


def handle_proof_get(handler: Any, path: str, parsed: Any) -> bool:
    """Handle authenticated Proof UI GET routes; return True if handled."""
    root, home_dir, qs = handler.server.project_dir, handler.server.home_dir, parse_qs(parsed.query or "")
    if path == "/api/proof/scorecard" or path in _SCORECARD_ROUTES:
        try:
            scorecard = _build_validated_scorecard_from_query(root, home_dir, qs)
        except (ValueError, OSError) as exc:
            handler._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return True
        if path == "/api/proof/scorecard":
            handler._send_json(HTTPStatus.OK, scorecard)
        else:
            ctype, exporter, fname = _SCORECARD_ROUTES[path]
            handler._send_bytes(HTTPStatus.OK, ctype, exporter(scorecard).encode("utf-8"), extra_headers=[("Content-Disposition", f'attachment; filename="{fname}"')])
        return True
    if path == "/api/proof/aegl-feed":
        raw_dir = (qs.get("aegl_dir") or [""])[0].strip() or None
        try:
            handler._send_json(HTTPStatus.OK, build_aegl_feed(root, home_dir=home_dir, aegl_dir=raw_dir))
        except (ValueError, OSError) as exc:
            handler._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        return True
    if path == "/api/proof/approval-queue":
        handler._send_json(HTTPStatus.OK, collect_approval_queue(root, home_dir=home_dir))
        return True
    if path == "/api/proof/ownership":
        store, all_proj = (qs.get("store") or ["all"])[0].strip() or "all", (qs.get("scope") or ["project"])[0].strip().lower() == "global"
        try:
            handler._send_json(HTTPStatus.OK, collect_ownership_inventory(root, home_dir=home_dir, store=store, include_all_projects=all_proj))
        except ValueError as exc:
            handler._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        return True
    if path == "/api/proof/ownership/export":
        store, rec_id = (qs.get("store") or ["all"])[0].strip() or "all", (qs.get("id") or [""])[0].strip() or None
        try:
            bundle = _export_ownership_bundle(root, home_dir, store=store, record_id=rec_id)
        except (KeyError, ValueError) as exc:
            handler._send_json(HTTPStatus.NOT_FOUND if isinstance(exc, KeyError) else HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return True
        body = (json.dumps(bundle, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        handler._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", body, extra_headers=[("Content-Disposition", f'attachment; filename="crsi_ownership_{store}.json"')])
        return True
    return False


def _handle_aegl_rollback(root: Path, home_dir: str | Path | None, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    reason = str(payload.get("reason") or "ui_manual_rollback").strip() or "ui_manual_rollback"
    try:
        res = rollback_promotion(root, reason=reason)
    except ValueError as exc:
        return HTTPStatus.BAD_REQUEST, {"error": str(exc)}
    return HTTPStatus.OK, {"ok": True, **res}


def handle_proof_post(handler: Any, path: str, body_bytes: bytes = b"") -> bool:
    """Handle CSRF-protected Proof UI POST routes; return True if handled."""
    dispatch = {
        "/api/proof/approval-queue/decide": _decide_approval_queue,
        "/api/proof/ownership/supersede": _handle_ownership_supersede,
        "/api/proof/ownership/delete": _handle_ownership_delete,
        "/api/proof/aegl/rollback": _handle_aegl_rollback,
    }
    fn = dispatch.get(path)
    if fn is None:
        return False
    try:
        payload = _parse_json_body(body_bytes)
    except ValueError as exc:
        handler._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        return True
    status, resp = fn(handler.server.project_dir, handler.server.home_dir, payload)
    handler._send_json(status, resp)
    return True
