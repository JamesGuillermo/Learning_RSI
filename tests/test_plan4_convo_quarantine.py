"""Plan 4 Phase 4.2 tests: Fail-Loud Conversation Journal Quarantine.

Verifies ratified CoALA 4x3 §5.3 Decision 1 & ADR 0002 §2.1:
1. Quarantine sidecar lives at `$CRSI_HOME/.crsi/conversations.quarantine.jsonl`
   (strictly local, out of Git, preserving `CRSI_HOME` and `--store` isolation).
2. Read-only `load_conversations()` reports exact 1-based corrupt line numbers
   (malformed JSON, non-object JSON, missing/empty `turn_id`) WITHOUT mutating disk.
3. Explicit repair (`repair_conversations()` / `crsi-sim convo repair`) preserves
   all original corrupt lines non-destructively in the quarantine sidecar with strict
   SHA-256 deduplication so repeated repairs never append duplicate junk.
"""

from __future__ import annotations

from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from crsi_kit.convo_store import (
    CONVO_QUARANTINE_REL,
    ConvoCorruptionError,
    ConvoJournalError,
    add_conversation_turn,
    conversations_path,
    conversations_quarantine_path,
    inspect_conversations,
    load_conversations,
    promote_turn_to_gist,
    query_conversations,
    repair_conversations,
)
from crsi_kit.sim_cli import main as sim_cli_main
from tests._test_isolation import IsolatedCRSITestCase


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestPlan4ConvoQuarantine(IsolatedCRSITestCase):
    def _seed_mixed_journal(self, home: Path) -> tuple[Path, Path, str, str]:
        """Write a journal with valid turns on lines 1 and 7, blank line 3, and corrupt lines 2, 4, 5, 6."""
        t1 = add_conversation_turn(
            prompt="First valid turn prompt",
            insight="First valid insight",
            pareto_80_20="Keep canonical JSONL intact",
            project="DemoProj",
            thinking_effort="medium",
            home_dir=home,
        )
        t2 = add_conversation_turn(
            prompt="Second valid turn prompt",
            insight="Second valid insight",
            pareto_80_20="Fail loud on corruption",
            project="DemoProj",
            thinking_effort="low",
            home_dir=home,
        )
        cpath = conversations_path(home_dir=home)
        qpath = conversations_quarantine_path(home_dir=home)
        valid_lines = cpath.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(valid_lines), 2)

        mixed_lines = [
            valid_lines[0],  # line 1: valid
            "{truncated malformed json",  # line 2: malformed_json
            "",  # line 3: blank (ignored)
            json.dumps(["not", "an", "object"]),  # line 4: not_object
            json.dumps({"project": "DemoProj", "insight": "missing id"}),  # line 5: missing_turn_id
            json.dumps({"turn_id": "   ", "project": "DemoProj"}),  # line 6: missing_turn_id (blank)
            valid_lines[1],  # line 7: valid
        ]
        cpath.write_text("\n".join(mixed_lines) + "\n", encoding="utf-8")
        return cpath, qpath, t1["turn_id"], t2["turn_id"]

    def test_quarantine_path_respects_crsi_home_and_store_path(self) -> None:
        expected_home_q = (self.isolated_home / CONVO_QUARANTINE_REL).resolve()
        self.assertEqual(conversations_quarantine_path().resolve(), expected_home_q)
        self.assertEqual(conversations_quarantine_path(home_dir=self.isolated_home).resolve(), expected_home_q)

        with tempfile.TemporaryDirectory() as tmp:
            custom_store = Path(tmp) / "custom_dir" / "conversations.jsonl"
            expected_custom_q = (Path(tmp) / "custom_dir" / "conversations.quarantine.jsonl").resolve()
            self.assertEqual(conversations_quarantine_path(store_path=custom_store), expected_custom_q)

    def test_read_only_load_fails_loud_with_exact_lines_and_zero_disk_mutation(self) -> None:
        home = self.isolated_home
        cpath, qpath, t1_id, _t2_id = self._seed_mixed_journal(home)
        before_hash = _sha256(cpath)
        self.assertFalse(qpath.exists())

        with self.assertRaises(ConvoCorruptionError) as ctx:
            load_conversations(home_dir=home)

        exc = ctx.exception
        self.assertIsInstance(exc, ConvoJournalError)
        self.assertEqual(exc.line_numbers, [2, 4, 5, 6])
        self.assertEqual(
            [c["reason"] for c in exc.corrupt_lines],
            ["malformed_json", "not_object", "missing_turn_id", "missing_turn_id"],
        )
        msg = str(exc)
        for num in ("2", "4", "5", "6"):
            self.assertIn(num, msg)
        self.assertIn("crsi-sim convo repair", msg)

        # Read-only guarantee: main journal bit-identical and no sidecar created
        self.assertEqual(_sha256(cpath), before_hash)
        self.assertFalse(qpath.exists())

        # inspect_conversations also reports exact counts & lines without mutating disk
        diag = inspect_conversations(home_dir=home)
        self.assertEqual(diag["valid_count"], 2)
        self.assertEqual(diag["corrupt_count"], 4)
        self.assertEqual(diag["corrupt_line_numbers"], [2, 4, 5, 6])
        self.assertEqual(_sha256(cpath), before_hash)
        self.assertFalse(qpath.exists())

        # Downstream readers/writers also fail loud instead of silently dropping or overwriting corrupt lines
        with self.assertRaises(ConvoCorruptionError):
            query_conversations("valid insight", home_dir=home)
        with self.assertRaises(ConvoCorruptionError):
            add_conversation_turn(
                prompt="Third prompt",
                insight="Third insight",
                pareto_80_20="Should fail before appending",
                home_dir=home,
            )
        with self.assertRaises(ConvoCorruptionError):
            promote_turn_to_gist(t1_id, home_dir=home)

        self.assertEqual(_sha256(cpath), before_hash)
        self.assertFalse(qpath.exists())

    def test_repair_dry_run_apply_preservation_and_deduplication(self) -> None:
        home = self.isolated_home
        cpath, qpath, t1_id, t2_id = self._seed_mixed_journal(home)
        before_hash = _sha256(cpath)

        # 1. Dry-run reports exact lines and performs zero disk writes
        dry = repair_conversations(home_dir=home, dry_run=True)
        self.assertTrue(dry["dry_run"])
        self.assertFalse(dry["repaired"])
        self.assertEqual(dry["corrupt_count"], 4)
        self.assertEqual(dry["would_quarantine_count"], 4)
        self.assertEqual(dry["corrupt_line_numbers"], [2, 4, 5, 6])
        self.assertEqual(_sha256(cpath), before_hash)
        self.assertFalse(qpath.exists())

        # 2. Explicit repair moves corrupt lines non-destructively into quarantine sidecar
        rep1 = repair_conversations(home_dir=home)
        self.assertTrue(rep1["repaired"])
        self.assertEqual(rep1["valid_count"], 2)
        self.assertEqual(rep1["corrupt_count"], 4)
        self.assertEqual(rep1["quarantined_count"], 4)
        self.assertEqual(rep1["skipped_duplicates"], 0)
        self.assertTrue(qpath.exists())

        # All original corrupt lines preserved verbatim in sidecar
        q_records = [json.loads(line) for line in qpath.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(q_records), 4)
        self.assertEqual([r["line_number"] for r in q_records], [2, 4, 5, 6])
        self.assertEqual(q_records[0]["raw_line"], "{truncated malformed json")
        self.assertEqual(q_records[1]["reason"], "not_object")
        self.assertEqual(q_records[2]["reason"], "missing_turn_id")
        self.assertEqual(q_records[3]["reason"], "missing_turn_id")

        # Main journal now loads cleanly with both original valid turns intact
        loaded = load_conversations(home_dir=home)
        self.assertEqual([r["turn_id"] for r in loaded], [t1_id, t2_id])

        # 3. Repeated repair on clean journal is a no-op
        q_hash_after_first = _sha256(qpath)
        rep2 = repair_conversations(home_dir=home)
        self.assertFalse(rep2["repaired"])
        self.assertEqual(rep2["corrupt_count"], 0)
        self.assertEqual(rep2["quarantined_count"], 0)
        self.assertEqual(_sha256(qpath), q_hash_after_first)

        # 4. Re-injecting an identical corrupt line (twice!) deduplicates against existing sidecar
        existing_clean = cpath.read_text(encoding="utf-8")
        cpath.write_text(
            existing_clean + "{truncated malformed json\n{truncated malformed json\n",
            encoding="utf-8",
        )
        rep3 = repair_conversations(home_dir=home)
        self.assertTrue(rep3["repaired"])
        self.assertEqual(rep3["corrupt_count"], 2)
        self.assertEqual(rep3["quarantined_count"], 0)
        self.assertEqual(rep3["skipped_duplicates"], 2)
        self.assertEqual(_sha256(qpath), q_hash_after_first, "Duplicate corrupt lines must not bloat quarantine sidecar")
        self.assertEqual(len(load_conversations(home_dir=home)), 2)

    def test_cli_convo_list_fails_loud_and_convo_repair_recovers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "CliProj"
            root.mkdir()
            store = Path(tmp) / "store" / "conversations.jsonl"
            qpath = conversations_quarantine_path(store_path=store)

            add_conversation_turn(
                prompt="CLI valid turn",
                insight="CLI valid insight",
                pareto_80_20="CLI repair recovers cleanly",
                project="CliProj",
                store_path=store,
            )
            with store.open("a", encoding="utf-8", newline="\n") as fh:
                fh.write("{broken cli line\n")
                fh.write(json.dumps({"project": "CliProj", "insight": "no turn_id"}) + "\n")
            before_hash = _sha256(store)

            # `convo list --json` fails loud with exit code 1 and reports exact lines 2, 3
            buf_list = io.StringIO()
            with redirect_stdout(buf_list):
                rc_list = sim_cli_main(
                    ["--ledger", str(root / "sim_ledger.json"), "convo", "list", "--store", str(store), "--json"]
                )
            self.assertEqual(rc_list, 1)
            err_payload = json.loads(buf_list.getvalue())
            self.assertIn("2, 3", err_payload["error"])
            self.assertEqual(_sha256(store), before_hash)
            self.assertFalse(qpath.exists())

            # `convo repair --dry-run --json` succeeds without mutating disk
            buf_dry = io.StringIO()
            with redirect_stdout(buf_dry):
                rc_dry = sim_cli_main(
                    [
                        "--ledger",
                        str(root / "sim_ledger.json"),
                        "convo",
                        "repair",
                        "--dry-run",
                        "--store",
                        str(store),
                        "--json",
                    ]
                )
            self.assertEqual(rc_dry, 0)
            dry_payload = json.loads(buf_dry.getvalue())
            self.assertTrue(dry_payload["dry_run"])
            self.assertEqual(dry_payload["corrupt_line_numbers"], [2, 3])
            self.assertEqual(_sha256(store), before_hash)
            self.assertFalse(qpath.exists())

            # `convo repair --json` quarantines lines 2, 3 and makes `convo list` pass
            buf_rep = io.StringIO()
            with redirect_stdout(buf_rep):
                rc_rep = sim_cli_main(
                    ["--ledger", str(root / "sim_ledger.json"), "convo", "repair", "--store", str(store), "--json"]
                )
            self.assertEqual(rc_rep, 0)
            rep_payload = json.loads(buf_rep.getvalue())
            self.assertTrue(rep_payload["repaired"])
            self.assertEqual(rep_payload["quarantined_count"], 2)
            self.assertTrue(qpath.exists())

            buf_ok = io.StringIO()
            with redirect_stdout(buf_ok):
                rc_ok = sim_cli_main(
                    ["--ledger", str(root / "sim_ledger.json"), "convo", "list", "--store", str(store), "--json"]
                )
            self.assertEqual(rc_ok, 0)
            rows = json.loads(buf_ok.getvalue())
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["insight"], "CLI valid insight")


if __name__ == "__main__":
    unittest.main()
