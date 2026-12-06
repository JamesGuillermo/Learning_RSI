"""Regression tests for Plan 03 Layer B Generalized Conversational Gists (`crsi_kit.gist_store`)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from crsi_kit.gist_store import (
    GistJournalError,
    MAX_OPEN_QUESTION_CHARS,
    MAX_SUMMARY_CHARS,
    add_gist,
    archive_gist,
    get_gist,
    gists_lock_path,
    gists_path,
    load_gists,
    recall_gists,
    reinforce_gist,
    revise_gist,
    validate_gist_journal,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
GIST_BENCH_PATH = REPO_ROOT / "examples" / "cognitive_transfer_bench" / "gist_recall_6.json"


class TestGeneralizedGistStore(unittest.TestCase):
    def setUp(self) -> None:
        self._home_tmp = tempfile.TemporaryDirectory()
        self._nogit_tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._home_tmp.name)
        self.nogit_dir = Path(self._nogit_tmp.name)

    def tearDown(self) -> None:
        self._home_tmp.cleanup()
        self._nogit_tmp.cleanup()

    def test_works_outside_any_git_repo_and_without_sim_ledger(self) -> None:
        self.assertFalse((self.nogit_dir / ".git").exists())
        self.assertFalse((self.nogit_dir / "sim_ledger.json").exists())

        prev_cwd = os.getcwd()
        try:
            os.chdir(self.nogit_dir)
            with mock.patch.dict(os.environ, {"CRSI_HOME": str(self.home)}, clear=False):
                added = add_gist(
                    kind="mental_model",
                    summary="Compress recurring lessons into short abstract schemas instead of hoarding raw chat logs.",
                    concept_tags=["Schema_Abstraction", "Fuzzy_Trace"],
                    open_question="How should repeated recall boost ranking without hiding fresh curiosities?",
                    epistemic_status="grounded_note",
                    source_mode="chat_distill",
                    reference_url="https://example.org/fuzzy-trace-overview",
                )
                self.assertTrue(added["created"])
                self.assertFalse(added["duplicate"])
                self.assertEqual(added["gist_id"], "GIST-0001")
                self.assertEqual(added["status"], "active")
                self.assertEqual(added["recurrence_count"], 1)
                self.assertEqual(added["concept_tags"], ["schema_abstraction", "fuzzy_trace"])

                # Confirm stored strictly under isolated CRSI_HOME and zero files created in cwd
                self.assertTrue(gists_path().is_file())
                self.assertEqual(list(self.nogit_dir.iterdir()), [])

                recalled = recall_gists("abstract schemas compressed memory")
                self.assertEqual(len(recalled), 1)
                self.assertEqual(recalled[0]["gist_id"], "GIST-0001")

                val = validate_gist_journal()
                self.assertTrue(val["valid"])
                self.assertEqual(val["gist_count"], 1)
        finally:
            os.chdir(prev_cwd)

        # Separate CRSI_HOME sees zero gists
        with tempfile.TemporaryDirectory() as other_home:
            self.assertEqual(load_gists(home_dir=other_home), [])

    def test_anti_transcript_compression_caps_epistemic_and_privacy_guards(self) -> None:
        # Empty summary rejected
        with self.assertRaises(GistJournalError):
            add_gist(kind="curiosity", summary="   ", home_dir=self.home)

        # >400 char verbatim transcript dump hard-rejected (never silently truncated)
        raw_dump = "This is a verbose raw chat dump. " * 20
        self.assertGreater(len(raw_dump), MAX_SUMMARY_CHARS)
        with self.assertRaises(GistJournalError) as ctx:
            add_gist(kind="research_note", summary=raw_dump, home_dir=self.home)
        self.assertIn(str(MAX_SUMMARY_CHARS), str(ctx.exception))

        # >240 char open_question rejected
        long_q = "Why " + ("detail " * 50) + "?"
        self.assertGreater(len(long_q), MAX_OPEN_QUESTION_CHARS)
        with self.assertRaises(GistJournalError):
            add_gist(
                kind="curiosity",
                summary="Short valid summary.",
                open_question=long_q,
                home_dir=self.home,
            )

        # Strict epistemic separation: gists cannot claim evaluator verification
        with self.assertRaises(GistJournalError):
            add_gist(
                kind="principle",
                summary="Cannot pretend to be evaluator proof.",
                epistemic_status="verified",
                home_dir=self.home,
            )

        # Private Google Drive URLs & local paths rejected in reference_url (built dynamically for hygiene)
        drive_url = "https://" + "docs.google.com/document/d/" + "C" * 26 + "/edit"
        win_local = "C:" + chr(92) + "Users" + chr(92) + "demo_user" + chr(92) + "notes.md"
        for bad_url in (drive_url, win_local, "file:///tmp/notes.md", "not-a-url"):
            with self.assertRaises(GistJournalError):
                add_gist(
                    kind="research_note",
                    summary="Valid summary with bad reference URL.",
                    reference_url=bad_url,
                    home_dir=self.home,
                )

        # Privacy scrubbing on summary, open_question, and note (built dynamically for hygiene)
        unix_home = "/" + "home/" + "alice_demo/notes"
        priv_email = "alice_private" + "@" + "corp-demo.org"
        api_tok = "sk-" + "Q" * 28
        scrubbed = add_gist(
            kind="preference",
            summary=f"Keep notes away from {unix_home} and never paste {api_tok}.",
            open_question=f"Should we notify {priv_email}?",
            note=f"Drafted from {drive_url}",
            home_dir=self.home,
        )
        raw_file = gists_path(self.home).read_text(encoding="utf-8")
        self.assertNotIn("alice_demo", raw_file)
        self.assertNotIn("alice_private", raw_file)
        self.assertNotIn(api_tok, raw_file)
        self.assertNotIn("C" * 26, raw_file)
        self.assertIn("[USER_HOME]", scrubbed["summary"])
        self.assertIn("[REDACTED_SECRET]", scrubbed["summary"])
        self.assertIn("[REDACTED_EMAIL]", scrubbed["open_question"])
        self.assertIn("[DRIVE_URL]", scrubbed["note"])

    def test_reconsolidation_revise_history_and_cycle_blocking(self) -> None:
        g1 = add_gist(
            kind="curiosity",
            summary="Maybe short summaries generalize better than raw chat logs.",
            concept_tags=["memory_compression"],
            epistemic_status="curiosity",
            home_dir=self.home,
        )
        g2 = revise_gist(
            g1["gist_id"],
            summary="Compressed concept-tagged gists outperform raw chat excerpts on cross-domain recall.",
            concept_tags=["memory_compression", "fuzzy_trace", "cross_domain_transfer"],
            epistemic_status="grounded_note",
            note="Refined after gist_recall_6 benchmark",
            home_dir=self.home,
        )
        self.assertEqual(g2["gist_id"], "GIST-0002")
        self.assertEqual(g2["revises"], "GIST-0001")
        self.assertEqual(g2["status"], "active")

        prior = get_gist("GIST-0001", include_history=True, home_dir=self.home)
        self.assertEqual(prior["status"], "revised")
        self.assertEqual(prior["revised_by"], "GIST-0002")
        self.assertEqual([ev["event_type"] for ev in prior["history"]], ["gist_added", "gist_revised"])

        # Cannot revise an already-revised trace (must revise active head GIST-0002)
        with self.assertRaises(GistJournalError):
            revise_gist("GIST-0001", summary="Branching attempt", home_dir=self.home)

        # Archiving GIST-0002 blocks further revisions
        archived = archive_gist("GIST-0002", note="Superseded by new model", home_dir=self.home)
        self.assertEqual(archived["status"], "archived")
        with self.assertRaises(GistJournalError):
            revise_gist("GIST-0002", summary="Revise archived", home_dir=self.home)

        # Hand-crafted cyclic journal fails closed in validate_gist_journal
        with tempfile.TemporaryDirectory() as cyc_home:
            cyc_path = gists_path(cyc_home)
            cyc_path.parent.mkdir(parents=True, exist_ok=True)
            ev1 = {
                "event_type": "gist_added",
                "event_id": "EVT-0001",
                "gist_id": "GIST-0001",
                "schema_version": 1,
                "kind": "mental_model",
                "summary": "Node A",
                "concept_tags": ["a"],
                "epistemic_status": "hypothesis",
                "revises": None,
                "recurrence_count": 1,
                "last_recalled_at": "2026-12-06T12:00:00+08:00",
                "created_at": "2026-12-06T12:00:00+08:00",
                "status": "active",
                "source_mode": "manual",
            }
            ev2 = {
                **ev1,
                "event_type": "gist_revised",
                "event_id": "EVT-0002",
                "gist_id": "GIST-0001",
                "revises": "GIST-0001",
            }
            cyc_path.write_text(json.dumps(ev1) + "\n" + json.dumps(ev2) + "\n", encoding="utf-8")
            bad = validate_gist_journal(cyc_home)
            self.assertFalse(bad["valid"])

    def test_reinforce_increments_recurrence_and_boosts_recall_ranking(self) -> None:
        g1 = add_gist(
            kind="principle",
            summary="Small measured iterations prevent delayed feedback overshoot in engineering.",
            concept_tags=["feedback_delay", "small_batch_iteration"],
            epistemic_status="hypothesis",
            home_dir=self.home,
        )
        g2 = add_gist(
            kind="principle",
            summary="Small measured iterations prevent delayed feedback overshoot in product work.",
            concept_tags=["feedback_delay", "small_batch_iteration"],
            epistemic_status="hypothesis",
            home_dir=self.home,
        )
        # Reinforce g2 three times and upgrade epistemic status to reinforced
        for idx in range(3):
            g2 = reinforce_gist(
                g2["gist_id"],
                note=f"Useful in session #{idx + 1}",
                upgrade_epistemic=(idx == 2),
                home_dir=self.home,
            )
        self.assertEqual(g2["recurrence_count"], 4)
        self.assertEqual(g2["epistemic_status"], "reinforced")

        ranked = recall_gists("small measured iterations delayed feedback overshoot", limit=2, home_dir=self.home)
        self.assertEqual(len(ranked), 2)
        self.assertEqual(ranked[0]["gist_id"], g2["gist_id"])
        self.assertGreater(ranked[0]["relevance"], ranked[1]["relevance"])
        self.assertEqual(ranked[1]["gist_id"], g1["gist_id"])

        # Archived gists cannot be reinforced and are excluded from default recall
        archive_gist(g2["gist_id"], note="Done", home_dir=self.home)
        with self.assertRaises(GistJournalError):
            reinforce_gist(g2["gist_id"], home_dir=self.home)
        after = recall_gists("small measured iterations delayed feedback overshoot", limit=5, home_dir=self.home)
        self.assertEqual([item["gist_id"] for item in after], [g1["gist_id"]])

    def test_exact_and_near_duplicate_detection(self) -> None:
        g1 = add_gist(
            kind="mental_model",
            summary="Proxy metrics encourage loophole exploitation once targeted directly.",
            concept_tags=["goodharts_law", "proxy_metrics"],
            home_dir=self.home,
        )
        exact = add_gist(
            kind="mental_model",
            summary="  proxy metrics encourage loophole exploitation once targeted directly. ",
            concept_tags=["proxy_metrics", "goodharts_law"],
            home_dir=self.home,
        )
        self.assertFalse(exact["created"])
        self.assertTrue(exact["duplicate"])
        self.assertEqual(exact["gist_id"], g1["gist_id"])

        near = add_gist(
            kind="mental_model",
            summary="Proxy metrics encourage loophole exploitation when teams target them directly.",
            concept_tags=["goodharts_law", "proxy_metrics"],
            home_dir=self.home,
        )
        self.assertTrue(near["created"])
        self.assertGreaterEqual(len(near["similar_existing"]), 1)
        self.assertEqual(near["similar_existing"][0]["gist_id"], g1["gist_id"])
        self.assertIn("revise_gist", near["suggestion"])

    def test_offline_gist_recall_6_sanity_benchmark_meets_80pct_recall_at_3(self) -> None:
        fixture = json.loads(GIST_BENCH_PATH.read_text(encoding="utf-8"))
        cases = fixture["cases"]
        self.assertEqual(len(cases), 6)

        for case in cases:
            cg = case["compressed_gist"]
            add_gist(
                gist_id=cg["gist_id"],
                kind=cg["kind"],
                summary=cg["summary"],
                concept_tags=cg["concept_tags"],
                open_question=cg.get("open_question"),
                epistemic_status=cg["epistemic_status"],
                source_mode="chat_distill",
                home_dir=self.home,
            )

        hits_at_3 = 0
        mrr_sum = 0.0
        for case in cases:
            expected = set(case["expected_gist_ids"])
            results = recall_gists(case["later_query"], limit=3, home_dir=self.home)
            got_ids = [r["gist_id"] for r in results]
            if any(gid in expected for gid in got_ids):
                hits_at_3 += 1
            for rank, gid in enumerate(got_ids, start=1):
                if gid in expected:
                    mrr_sum += 1.0 / rank
                    break

        recall_at_3 = hits_at_3 / len(cases)
        mrr = mrr_sum / len(cases)
        self.assertGreaterEqual(
            recall_at_3,
            0.80,
            f"Expected Recall@3 >= 0.80 (>=5/6) on gist_recall_6.json, got {recall_at_3:.3f} ({hits_at_3}/6), MRR={mrr:.3f}",
        )

    def test_corrupt_jsonl_multidevice_additive_fields_and_windows_lock_stress(self) -> None:
        # Multi-device IDs & explicit custom store_path
        custom_store = self.nogit_dir / "custom_gists.jsonl"
        md = add_gist(
            kind="curiosity",
            summary="Test multi-device gist IDs.",
            concept_tags=["multidevice"],
            id_mode="multi-device",
            device_alias="dev9",
            home_dir=self.home,
            store_path=custom_store,
        )
        self.assertTrue(md["gist_id"].startswith("GIST-dev9-"))

        # Additive forward-compatible field survives replay
        ev = json.loads(custom_store.read_text(encoding="utf-8").splitlines()[0])
        ev["future_field"] = {"version": 2}
        custom_store.write_text(json.dumps(ev) + "\n", encoding="utf-8")
        replayed = load_gists(store_path=custom_store)
        self.assertEqual(replayed[0]["future_field"], {"version": 2})

        # Corrupt JSONL reports exact 1-based line number
        with custom_store.open("a", encoding="utf-8") as fh:
            fh.write("{corrupt_line\n")
        bad = validate_gist_journal(store_path=custom_store)
        self.assertFalse(bad["valid"])
        self.assertEqual(bad["errors"][0]["code"], "corrupt_jsonl")
        self.assertEqual(bad["errors"][0]["line"], 2)
        with self.assertRaises(GistJournalError) as ctx:
            load_gists(store_path=custom_store)
        self.assertIn("line 2", str(ctx.exception))

        # 16-thread Windows lock stress test
        total_workers = 16

        def _worker(idx: int) -> str:
            rec = add_gist(
                kind="research_note",
                summary=f"Concurrent generalized observation number {idx} across threads.",
                concept_tags=[f"topic_{idx}"],
                home_dir=self.home,
            )
            return rec["gist_id"]

        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(_worker, range(total_workers)))

        self.assertEqual(len(set(ids)), total_workers)
        val = validate_gist_journal(home_dir=self.home)
        self.assertTrue(val["valid"])
        self.assertEqual(val["gist_count"], total_workers)
        self.assertFalse(gists_lock_path(self.home).exists())

    def test_privacy_drive_urls_spaced_windows_paths_and_loopback_reference_urls(self) -> None:
        drive_url = "https://" + "drive.google.com/file/d/" + "Z" * 28 + "/view"
        win_spaced = "C:\\" + "Users\\" + "Alice Smith" + "\\secret.txt"
        rec = add_gist(
            kind="research_note",
            summary=f"Review notes from {drive_url} and {win_spaced} without leaking PII.",
            concept_tags=["privacy"],
            home_dir=self.home,
        )
        self.assertIn("[DRIVE_URL]", rec["summary"])
        self.assertIn("[USER_HOME]", rec["summary"])
        self.assertNotIn("drive.google.com", rec["summary"])
        self.assertNotIn("Alice", rec["summary"])
        self.assertNotIn("Smith", rec["summary"])

        for bad_local in (
            "http://localhost:8080/internal",
            "https://127.0.0.1/secret",
            "http://0.0.0.0:3000/admin",
            "http://my-mac.local/notes",
            "http://sub.localhost/test",
        ):
            with self.assertRaises(GistJournalError):
                add_gist(
                    kind="research_note",
                    summary="Reject loopback/local reference URLs.",
                    reference_url=bad_local,
                    home_dir=self.home,
                )


if __name__ == "__main__":
    unittest.main()
