"""Unit tests for Plan 13.1 persistent user taste store (`crsi_kit/user_taste.py`)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from crsi_kit.user_taste import (
    MAX_ORIENT_TOKENS,
    default_user_taste,
    estimate_tokens,
    format_taste_for_orient,
    load_user_taste,
    reset_user_taste,
    resolve_taste_paths,
    save_user_taste,
    update_user_taste,
    validate_user_taste,
)


class TestPlan13UserTaste(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.fake_home = self.tmp_root / "crsi_home"
        self.fake_home.mkdir(parents=True, exist_ok=True)
        self.project_dir = self.tmp_root / "sample_project"
        self.project_dir.mkdir(parents=True, exist_ok=True)
        self._prev_crsi_home = os.environ.get("CRSI_HOME")
        os.environ["CRSI_HOME"] = str(self.fake_home)

    def tearDown(self) -> None:
        if self._prev_crsi_home is None:
            os.environ.pop("CRSI_HOME", None)
        else:
            os.environ["CRSI_HOME"] = self._prev_crsi_home
        self._tmp.cleanup()

    def test_defaults_and_crsi_home_path_resolution(self) -> None:
        paths = resolve_taste_paths(project_dir=self.project_dir)
        self.assertEqual(paths["global"], self.fake_home.resolve() / ".crsi" / "user_taste.json")
        self.assertEqual(
            paths["local"], self.project_dir.resolve() / ".crsi_local" / "user_taste.json"
        )
        no_proj = resolve_taste_paths()
        self.assertIsNone(no_proj["local"])

        loaded = load_user_taste(project_dir=self.project_dir)
        defaults = default_user_taste()
        self.assertEqual(loaded["schema_version"], "1")
        self.assertEqual(loaded["response_style"], defaults["response_style"])
        self.assertTrue(loaded["skill_reuse_first"])
        self.assertFalse(paths["global"].exists())

    def test_global_and_project_override_merge(self) -> None:
        global_payload = default_user_taste()
        global_payload["response_style"] = ["direct", "concise"]
        global_payload["analogy_preferences"] = "short hardware analogies"
        saved_global = save_user_taste(global_payload, scope="global")
        self.assertTrue(saved_global.is_file())

        save_user_taste(
            {"analogy_preferences": "circuit diagrams only", "skill_reuse_first": False},
            scope="local",
            project_dir=self.project_dir,
        )

        merged = load_user_taste(project_dir=self.project_dir)
        self.assertEqual(merged["response_style"], ["direct", "concise"])
        self.assertEqual(merged["analogy_preferences"], "circuit diagrams only")
        self.assertFalse(merged["skill_reuse_first"])

        global_only = load_user_taste()
        self.assertEqual(global_only["analogy_preferences"], "short hardware analogies")
        self.assertTrue(global_only["skill_reuse_first"])

    def test_update_and_reset_scopes(self) -> None:
        updated = update_user_taste(
            {"response_style": "terse, zero fluff", "handoff_contract": True},
            scope="global",
        )
        self.assertEqual(updated["response_style"], ["terse", "zero fluff"])
        self.assertIs(updated["handoff_contract"], True)

        update_user_taste(
            {"handoff_contract": "custom local handoff"},
            scope="local",
            project_dir=self.project_dir,
        )
        self.assertEqual(
            load_user_taste(project_dir=self.project_dir)["handoff_contract"],
            "custom local handoff",
        )

        after_local_reset = reset_user_taste(scope="local", project_dir=self.project_dir)
        self.assertIs(after_local_reset["handoff_contract"], True)
        self.assertFalse((self.project_dir / ".crsi_local" / "user_taste.json").exists())

        after_global_reset = reset_user_taste(scope="global")
        self.assertEqual(
            after_global_reset["response_style"], default_user_taste()["response_style"]
        )

    def test_schema_validation_rejects_bad_keys_and_types(self) -> None:
        with self.assertRaises(ValueError):
            validate_user_taste({"unknown_key": "nope"})
        with self.assertRaises(ValueError):
            validate_user_taste({"schema_version": "99"})
        with self.assertRaises(ValueError):
            validate_user_taste({"skill_reuse_first": "yes"})
        with self.assertRaises(ValueError):
            validate_user_taste({"analogy_preferences": ["not", "a", "string"]})
        with self.assertRaises(ValueError):
            validate_user_taste({"handoff_contract": 123})
        with self.assertRaises(ValueError):
            update_user_taste({"schema_version": "1"}, scope="global")
        with self.assertRaises(ValueError):
            save_user_taste({"skill_reuse_first": True}, scope="local")

    def test_sanitizer_rejects_secrets_emails_and_home_paths(self) -> None:
        fake_email = "alice" + "@example.com"
        fake_secret = "sk-" + "1234567890" + "abcdefghijklmnop"
        fake_home_path = "/" + "home/" + "someuser/private/notes.txt"
        fake_drive_url = "https://drive.google." + "com/file/d/" + "1234567890" + "abcdefghij"
        bad_values = [
            {"analogy_preferences": f"contact {fake_email} for feedback"},
            {"analogy_preferences": f"token {fake_secret}"},
            {"analogy_preferences": f"read {fake_home_path}"},
            {"verification_rules": [f"check {fake_drive_url}"]},
        ]
        for bad in bad_values:
            with self.assertRaises(ValueError):
                update_user_taste(bad, scope="global")

        # Even if a file is hand-edited with a leak, format_taste_for_orient redacts it.
        global_file = self.fake_home / ".crsi" / "user_taste.json"
        global_file.parent.mkdir(parents=True, exist_ok=True)
        global_file.write_text(
            json.dumps(
                {
                    "schema_version": "1",
                    "analogy_preferences": f"email {fake_email} and {fake_home_path}",
                }
            ),
            encoding="utf-8",
        )
        formatted = format_taste_for_orient()
        self.assertNotIn(fake_email, formatted)
        self.assertNotIn("someuser", formatted)
        self.assertIn("[REDACTED_EMAIL]", formatted)

    def test_format_taste_for_orient_enforces_200_token_hard_cap(self) -> None:
        bloated = default_user_taste()
        bloated["response_style"] = [f"rule_{i}_" + ("x" * 100) for i in range(12)]
        bloated["verification_rules"] = [f"verify_{i}_" + ("y" * 100) for i in range(12)]
        bloated["analogy_preferences"] = " ".join(["analogy"] * 80)
        bloated["handoff_contract"] = " ".join(["handoff"] * 80)

        out_a = format_taste_for_orient(bloated)
        out_b = format_taste_for_orient(bloated)
        self.assertEqual(out_a, out_b)
        self.assertLessEqual(estimate_tokens(out_a), MAX_ORIENT_TOKENS)
        self.assertTrue(out_a.endswith("..."))

        tight = format_taste_for_orient(default_user_taste(), max_tokens=20)
        self.assertLessEqual(estimate_tokens(tight), 20)


if __name__ == "__main__":
    unittest.main()
