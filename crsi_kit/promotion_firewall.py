"""Cross-project promotion firewall, lineage audit, and rebuild integrity checks (Plan 4 Phase 4.4).

Enforces the ratified CoALA 4x3 Data Authority Table & Decision 2 contract from
`docs/COGNITIVE_MEMORY_ARCHITECTURE.md` (§5) and `docs/adr/0002-memory-authority.md`:
- `$CRSI_HOME/.crsi/lessons.jsonl` is `episodic` / `global_candidate` (advisory/unverified only).
- `$CRSI_HOME/.crsi/global_rules.jsonl` is `procedural` / `global_verified`.
- No `project_private` record may enter `global_verified` without:
  (a) secret/PII scrubbing (`sanitize_text()` + relative-only `path_patterns`),
  (b) verifiable provenance linking to real `SIM-XXXX` entries in `sim_ledger.json`, and
  (c) an explicit human approval gate (`status == "active"`, `reviewed_at`, `rule_approved` event).
- Rebuilding `.crsi_index.sqlite` from canonical files must leave all canonical files bit-identical.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from crsi_kit.convo_store import conversations_path, load_conversations
from crsi_kit.gist_store import gists_path, load_gists
from crsi_kit.memory_index import index_path_for, sync_index
from crsi_kit.rule_store import (
    _ABS_WIN_PATH_RE,
    _REDACTED_TOKEN_RE,
    get_rule,
    global_rules_path,
    load_global_rules,
    load_rules,
    rules_path_for,
    validate_rule_journal,
)
from crsi_kit.sim_store import (
    global_lessons_path,
    load_ledger,
    resolve_home_dir,
    sanitize_text,
)

UNVERIFIED_CANDIDATE_TAG = "[UNVERIFIED CANDIDATE]"

COALA_STORE_CLASSIFICATION: dict[str, dict[str, str]] = {
    "sim_ledger.json": {
        "memory_type": "episodic",
        "scope": "project_private",
        "authority": "canonical",
    },
    "SIM_LEDGER.md": {
        "memory_type": "episodic",
        "scope": "project_private",
        "authority": "derived",
    },
    "lessons.jsonl": {
        "memory_type": "episodic",
        "scope": "global_candidate",
        "authority": "canonical",
    },
    "conversations.jsonl": {
        "memory_type": "episodic",
        "scope": "user_profile",
        "authority": "canonical",
    },
    "gists.jsonl": {
        "memory_type": "semantic",
        "scope": "user_profile",
        "authority": "canonical",
    },
    "crsi_rules.jsonl": {
        "memory_type": "procedural",
        "scope": "project_private",
        "authority": "canonical",
    },
    "global_rules.jsonl": {
        "memory_type": "procedural",
        "scope": "global_verified",
        "authority": "canonical",
    },
    ".crsi_index.sqlite": {
        "memory_type": "working",
        "scope": "project_private",
        "authority": "derived",
    },
}


def tag_unverified_candidate(record: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy of a `lessons.jsonl` record tagged as an unverified global candidate."""
    tagged = dict(record)
    tagged["scope"] = "global_candidate"
    tagged["verification_status"] = "unverified_candidate"
    return tagged


def _is_strictly_relative_pattern(pattern: str) -> bool:
    cleaned = str(pattern or "").replace("\\", "/").strip()
    if not cleaned:
        return False
    if (
        cleaned.startswith("/")
        or _ABS_WIN_PATH_RE.match(cleaned)
        or ".." in Path(cleaned).parts
        or _REDACTED_TOKEN_RE.search(cleaned)
    ):
        return False
    return sanitize_text(cleaned) == cleaned


def _check_text_scrubbed(label: str, value: Any, violations: list[str]) -> None:
    text = str(value or "")
    if sanitize_text(text) != text:
        violations.append(f"unscrubbed_secret_or_pii:{label}")


def verify_promotion_gates(
    project_dir: str | Path,
    rule_id: str,
    *,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
) -> dict[str, Any]:
    """Audit all three promotion firewall gates for a project rule before/after global promotion."""
    _ = home_dir  # reserved for future global cross-checks while keeping uniform signature
    root = Path(project_dir).resolve()
    violations: list[str] = []

    validation = validate_rule_journal(root, ledger_name=ledger_name)
    provenance_ok = bool(validation.get("valid"))
    if not provenance_ok:
        for err in validation.get("errors") or []:
            violations.append(f"journal_invalid:{err.get('code')}:{err.get('message')}")

    try:
        rule = get_rule(root, rule_id, include_history=True, ledger_name=ledger_name)
    except (KeyError, ValueError) as exc:
        return {
            "eligible": False,
            "rule_id": str(rule_id),
            "gates": {
                "secret_scrubbed": False,
                "verifiable_provenance": False,
                "explicit_approval": False,
            },
            "violations": [*violations, f"rule_unavailable:{exc}"],
        }

    # Gate (a): Secret/PII scrubbing + strictly relative path_patterns
    scrub_violations: list[str] = []
    for field in ("when", "action_do", "action_avoid", "because", "proposed_by", "review_note"):
        _check_text_scrubbed(field, rule.get(field), scrub_violations)
    for idx, exc_text in enumerate(rule.get("exceptions") or []):
        _check_text_scrubbed(f"exceptions[{idx}]", exc_text, scrub_violations)
    scope = rule.get("scope") if isinstance(rule.get("scope"), dict) else {}
    for idx, tag in enumerate(scope.get("stack_tags") or []):
        _check_text_scrubbed(f"scope.stack_tags[{idx}]", tag, scrub_violations)
    for idx, tag in enumerate(scope.get("concept_tags") or []):
        _check_text_scrubbed(f"scope.concept_tags[{idx}]", tag, scrub_violations)
    for idx, pat in enumerate(scope.get("path_patterns") or []):
        if not _is_strictly_relative_pattern(str(pat)):
            scrub_violations.append(f"non_relative_path_pattern:scope.path_patterns[{idx}]")
    secret_scrubbed = len(scrub_violations) == 0
    violations.extend(scrub_violations)

    # Gate (b): Verifiable SIM-XXXX provenance in sim_ledger.json
    ledger_path = root / ledger_name
    ledger_ids: set[str] = set()
    if ledger_path.is_file():
        ledger_data = load_ledger(ledger_path)
        ledger_ids = {
            str(e.get("id") or "").strip()
            for e in (ledger_data.get("entries") or [])
            if isinstance(e, dict) and str(e.get("id") or "").strip()
        }
    source_refs = [str(r).strip() for r in (rule.get("source_refs") or []) if str(r).strip()]
    if not source_refs:
        provenance_ok = False
        violations.append("missing_source_refs")
    missing_refs = [r for r in source_refs if r not in ledger_ids]
    if missing_refs:
        provenance_ok = False
        violations.append(f"unverified_sim_refs:{','.join(missing_refs)}")

    # Gate (c): Explicit human approval gate
    history = rule.get("history") if isinstance(rule.get("history"), list) else []
    has_approval_event = any(ev.get("event_type") == "rule_approved" for ev in history if isinstance(ev, dict))
    approval_ok = (
        rule.get("status") == "active"
        and bool(str(rule.get("reviewed_at") or "").strip())
        and has_approval_event
    )
    if not approval_ok:
        violations.append(
            f"missing_explicit_approval:status={rule.get('status')}:reviewed_at={bool(rule.get('reviewed_at'))}:approved_event={has_approval_event}"
        )

    return {
        "eligible": secret_scrubbed and provenance_ok and approval_ok,
        "rule_id": rule["rule_id"],
        "gates": {
            "secret_scrubbed": secret_scrubbed,
            "verifiable_provenance": provenance_ok,
            "explicit_approval": approval_ok,
        },
        "violations": violations,
    }


def verify_memory_lineage(
    project_dir: str | Path,
    *,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
) -> dict[str, Any]:
    """Verify cross-store lineage links (conversation -> SIM -> rule -> global rule, convo -> gist)."""
    root = Path(project_dir).resolve()
    home = resolve_home_dir(home_dir)
    broken_links: list[dict[str, str]] = []
    firewall_violations: list[str] = []

    # 1. SIM Ledger
    ledger_path = root / ledger_name
    sim_entries: list[dict[str, Any]] = []
    project_name = root.name
    if ledger_path.is_file():
        ledger_data = load_ledger(ledger_path)
        project_name = str(ledger_data.get("project") or root.name)
        sim_entries = [e for e in (ledger_data.get("entries") or []) if isinstance(e, dict)]
    sim_ids = {str(e.get("id") or "").strip() for e in sim_entries if str(e.get("id") or "").strip()}
    for entry in sim_entries:
        eid = str(entry.get("id") or "")
        for ref in entry.get("resolves_ids") or []:
            if str(ref) not in sim_ids:
                broken_links.append({"store": "sim_ledger", "source_id": eid, "field": "resolves_ids", "target_id": str(ref)})

    # 2. Local Rules
    local_rules = load_rules(root, include_history=True, ledger_name=ledger_name) if rules_path_for(root).is_file() else []
    rule_by_id = {r["rule_id"]: r for r in local_rules}
    for rule in local_rules:
        rid = rule["rule_id"]
        for ref in rule.get("source_refs") or []:
            if ref not in sim_ids:
                broken_links.append({"store": "crsi_rules", "source_id": rid, "field": "source_refs", "target_id": ref})
        ev = rule.get("evidence") if isinstance(rule.get("evidence"), dict) else {}
        for field in ("supporting_refs", "contradicting_refs"):
            for ref in ev.get(field) or []:
                if ref not in sim_ids:
                    broken_links.append({"store": "crsi_rules", "source_id": rid, "field": field, "target_id": ref})
        for field in ("supersedes", "superseded_by"):
            target = rule.get(field)
            if target and target not in rule_by_id:
                broken_links.append({"store": "crsi_rules", "source_id": rid, "field": field, "target_id": str(target)})

    # 3. Global Rules (global_verified firewall audit)
    global_rules = load_global_rules(home_dir=home) if global_rules_path(home).is_file() else []
    for gr in global_rules:
        gid = str(gr.get("global_key") or gr.get("rule_id") or "")
        if not gr.get("rule_id") or not gr.get("source_refs") or gr.get("status") != "active":
            firewall_violations.append(f"invalid_global_verified_record:{gid}")
        if gr.get("origin_project") in (root.name, project_name):
            rid = str(gr.get("rule_id") or "")
            local = rule_by_id.get(rid)
            if local is None:
                broken_links.append({"store": "global_rules", "source_id": gid, "field": "rule_id", "target_id": rid})
            elif local.get("status") != "active":
                firewall_violations.append(f"non_active_rule_in_global_verified:{gid}:status={local.get('status')}")

    # 4. Gists
    gists = load_gists(home_dir=home) if gists_path(home).is_file() else []
    gist_ids = {g["gist_id"] for g in gists}
    for g in gists:
        rev = g.get("revises")
        if rev and rev not in gist_ids:
            broken_links.append({"store": "gists", "source_id": g["gist_id"], "field": "revises", "target_id": str(rev)})

    # 5. Conversations (Layer C)
    convo_path = conversations_path(home_dir=home)
    turns = load_conversations(home_dir=home) if convo_path.is_file() else []
    for turn in turns:
        tid = str(turn.get("turn_id") or "")
        if turn.get("project") in (project_name, root.name):
            for sid in turn.get("linked_sim_ids") or []:
                if str(sid) not in sim_ids:
                    broken_links.append({"store": "conversations", "source_id": tid, "field": "linked_sim_ids", "target_id": str(sid)})
        pgid = turn.get("promoted_gist_id")
        if pgid and str(pgid) not in gist_ids:
            broken_links.append({"store": "conversations", "source_id": tid, "field": "promoted_gist_id", "target_id": str(pgid)})

    return {
        "valid": len(broken_links) == 0 and len(firewall_violations) == 0,
        "checked_counts": {
            "sim_entries": len(sim_entries),
            "local_rules": len(local_rules),
            "global_rules": len(global_rules),
            "gists": len(gists),
            "conversations": len(turns),
        },
        "broken_links": broken_links,
        "firewall_violations": firewall_violations,
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_index_rebuild_integrity(
    project_dir: str | Path,
    *,
    home_dir: str | Path | None = None,
    ledger_name: str = "sim_ledger.json",
) -> dict[str, Any]:
    """Prove deleting and rebuilding `.crsi_index.sqlite` leaves all canonical files bit-identical."""
    root = Path(project_dir).resolve()
    home = resolve_home_dir(home_dir)

    candidates: dict[str, Path] = {
        "sim_ledger.json": root / ledger_name,
        "SIM_LEDGER.md": root / "SIM_LEDGER.md",
        "crsi_rules.jsonl": rules_path_for(root),
        "lessons.jsonl": global_lessons_path(home),
        "global_rules.jsonl": global_rules_path(home),
        "gists.jsonl": gists_path(home),
        "conversations.jsonl": conversations_path(home_dir=home),
    }
    before: dict[str, str] = {
        name: _sha256_file(path) for name, path in candidates.items() if path.is_file()
    }

    db_path = index_path_for(root)
    if db_path.exists():
        db_path.unlink()
    sync_res = sync_index(
        root,
        ledger_name=ledger_name,
        include_global=True,
        home_dir=home,
        force=True,
    )

    mismatches: list[str] = []
    after: dict[str, str] = {}
    for name, before_hash in before.items():
        path = candidates[name]
        if not path.is_file():
            mismatches.append(f"missing_after_rebuild:{name}")
            continue
        after_hash = _sha256_file(path)
        after[name] = after_hash
        if after_hash != before_hash:
            mismatches.append(f"sha256_changed:{name}")

    return {
        "bit_identical": len(mismatches) == 0,
        "checked_files": after,
        "mismatches": mismatches,
        "sync_result": sync_res,
    }
