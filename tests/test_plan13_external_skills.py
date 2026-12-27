"""Unit tests for Plan 13.2C reference-only external skill router (`crsi_kit/external_skills.py`)."""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from crsi_kit.external_skills import (
    EXTERNAL_ROOTS_ENV_VAR,
    default_external_registry,
    discover_external_skill_roots,
    list_external_skills,
    load_external_registry,
    parse_frontmatter_lines,
    read_skill_frontmatter,
    register_external_skill,
    resolve_external_db_path,
    search_external_skills,
    sync_external_skills_index,
    unregister_external_skill,
)


def _write_skill(root: Path, rel_dir: str, frontmatter: str, body: str) -> Path:
    skill_dir = root / rel_dir
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_file = skill_dir / "SKILL.md"
    skill_file.write_text(f"---\n{frontmatter.strip()}\n---\n\n{body}\n", encoding="utf-8")
    return skill_file


class TestPlan13ExternalSkills(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.fake_home = self.tmp_root / "crsi_home"
        self.fake_home.mkdir(parents=True, exist_ok=True)
        self.project_dir = self.tmp_root / "sample_project"
        self.project_dir.mkdir(parents=True, exist_ok=True)
        self._prev_crsi_home = os.environ.get("CRSI_HOME")
        self._prev_ext_roots = os.environ.get(EXTERNAL_ROOTS_ENV_VAR)
        os.environ["CRSI_HOME"] = str(self.fake_home)
        os.environ.pop(EXTERNAL_ROOTS_ENV_VAR, None)

    def tearDown(self) -> None:
        if self._prev_crsi_home is None:
            os.environ.pop("CRSI_HOME", None)
        else:
            os.environ["CRSI_HOME"] = self._prev_crsi_home
        if self._prev_ext_roots is None:
            os.environ.pop(EXTERNAL_ROOTS_ENV_VAR, None)
        else:
            os.environ[EXTERNAL_ROOTS_ENV_VAR] = self._prev_ext_roots
        self._tmp.cleanup()

    def test_frontmatter_only_parsing_ignores_body_tokens(self) -> None:
        skills_root = self.project_dir / ".agents" / "skills"
        body_sentinel = "BODY_ONLY_QUANTUM_ZEBRA_SENTINEL_98765"
        skill_path = _write_skill(
            skills_root,
            "deploy-helper",
            (
                "name: deploy-helper\n"
                "description: >\n"
                "  Safely validate release artifacts before pushing.\n"
                "tags: [release, checklist]\n"
                "triggers:\n"
                "  - preflight\n"
                "  - publish\n"
            ),
            f"# Body\nNever index {body_sentinel} or any third-party code here.\n",
        )

        fm = read_skill_frontmatter(skill_path)
        self.assertIsNotNone(fm)
        assert fm is not None
        self.assertEqual(fm["name"], "deploy-helper")
        self.assertIn("validate release artifacts", fm["description"])
        self.assertEqual(fm["tags"], ["release", "checklist"])
        self.assertEqual(fm["triggers"], ["preflight", "publish"])

        # Search finds frontmatter tokens, but NEVER matches body-only sentinel tokens.
        hits = search_external_skills("release artifacts", k=3, project_dir=self.project_dir, include_registry=False)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["name"], "deploy-helper")
        self.assertEqual(hits[0]["location"], str(skill_path.resolve()))
        self.assertNotIn("body", hits[0])

        body_hits = search_external_skills(body_sentinel, k=3, project_dir=self.project_dir, include_registry=False)
        self.assertEqual(body_hits, [])

        # Confirm zero body tokens leaked into SQLite database rows.
        db_path = resolve_external_db_path()
        self.assertEqual(db_path, self.fake_home.resolve() / ".crsi" / "external_skills.db")
        con = sqlite3.connect(str(db_path))
        try:
            dump = " ".join(str(row) for row in con.execute("SELECT * FROM skills").fetchall())
        finally:
            con.close()
        self.assertNotIn(body_sentinel, dump)

    def test_unclosed_or_missing_frontmatter_returns_none(self) -> None:
        self.assertIsNone(parse_frontmatter_lines(["# No frontmatter", "body text"]))
        self.assertIsNone(parse_frontmatter_lines(["---", "name: broken", "description: missing closer"]))

    def test_multi_root_discovery_and_env_override(self) -> None:
        proj_root = self.project_dir / ".agents" / "skills"
        home_root = self.fake_home / ".gemini" / "config" / "skills"
        plugin_root = self.fake_home / ".gemini" / "config" / "plugins" / "demo-plugin" / "skills"
        env_root = self.tmp_root / "cursor_skills"

        _write_skill(proj_root, "proj-lint", "name: proj-lint\ndescription: Project lint helper.", "body")
        _write_skill(home_root, "home-notes", "name: home-notes\ndescription: Global notes helper.", "body")
        _write_skill(plugin_root, "plug-audit", "name: plug-audit\ndescription: Plugin security auditor.", "body")
        _write_skill(env_root, "env-sql", "name: env-sql\ndescription: External SQL query planner.", "body")

        missing_root = self.tmp_root / "does_not_exist"
        os.environ[EXTERNAL_ROOTS_ENV_VAR] = os.pathsep.join([str(env_root), str(missing_root)])

        roots = discover_external_skill_roots(project_dir=self.project_dir)
        sources = {src for src, _ in roots}
        self.assertEqual(sources, {"project_skills", "home_skills", "plugin_skills", "env_root"})

        listed = list_external_skills(project_dir=self.project_dir, include_registry=False)
        names = {item["name"] for item in listed}
        self.assertEqual(names, {"proj-lint", "home-notes", "plug-audit", "env-sql"})

        hits = search_external_skills("SQL query planner", k=2, project_dir=self.project_dir, include_registry=False)
        self.assertGreaterEqual(len(hits), 1)
        self.assertEqual(hits[0]["name"], "env-sql")
        self.assertEqual(hits[0]["source"], "env_root")

    def test_incremental_cache_refresh_reuses_unchanged_and_tracks_updates(self) -> None:
        root = self.project_dir / ".agents" / "skills"
        f1 = _write_skill(root, "alpha", "name: alpha\ndescription: Alpha caching workflow.", "body1")
        f2 = _write_skill(root, "beta", "name: beta\ndescription: Beta testing workflow.", "body2")

        first = sync_external_skills_index(project_dir=self.project_dir, include_registry=False)
        self.assertEqual(first["indexed"], 2)
        self.assertEqual(first["parsed"], 2)
        self.assertEqual(first["reused"], 0)

        second = sync_external_skills_index(project_dir=self.project_dir, include_registry=False)
        self.assertEqual(second["indexed"], 2)
        self.assertEqual(second["parsed"], 0)
        self.assertEqual(second["reused"], 2)

        # Modify one file's description (changes size + mtime) -> only 1 re-parsed.
        f1.write_text(
            "---\nname: alpha\ndescription: Alpha updated incremental workflow.\n---\nbody\n",
            encoding="utf-8",
        )
        third = sync_external_skills_index(project_dir=self.project_dir, include_registry=False)
        self.assertEqual(third["indexed"], 2)
        self.assertEqual(third["parsed"], 1)
        self.assertEqual(third["reused"], 1)

        # Remove second file -> stale entry pruned.
        f2.unlink()
        fourth = sync_external_skills_index(project_dir=self.project_dir, include_registry=False)
        self.assertEqual(fourth["indexed"], 1)
        self.assertEqual(fourth["removed"], 1)

    def test_curated_registry_seed_and_crud_privacy(self) -> None:
        seed = default_external_registry()
        self.assertGreaterEqual(len(seed), 3)

        grill_hits = search_external_skills("grill interview", k=3)
        self.assertGreaterEqual(len(grill_hits), 1)
        self.assertEqual(grill_hits[0]["name"], "grill-me")
        self.assertIn("github.com/mattpocock/skills", grill_hits[0]["location"])

        # Add custom entry, verify searchable, then unregister.
        added = register_external_skill(
            {
                "id": "ext:custom-profiler",
                "name": "cpu-profiler",
                "location": "https://example.org/skills/cpu-profiler",
                "description": "Reference pointer for flamegraph CPU bottleneck profiling.",
                "tags": ["profiling", "flamegraph"],
                "triggers": ["slow cpu", "flamegraph"],
            }
        )
        self.assertEqual(added["id"], "ext:custom-profiler")
        self.assertTrue(any(e["id"] == "ext:custom-profiler" for e in load_external_registry()))

        prof_hits = search_external_skills("flamegraph bottleneck", k=2)
        self.assertGreaterEqual(len(prof_hits), 1)
        self.assertEqual(prof_hits[0]["id"], "ext:custom-profiler")

        self.assertTrue(unregister_external_skill("ext:custom-profiler"))
        self.assertFalse(unregister_external_skill("ext:custom-profiler"))
        self.assertFalse(any(e["id"] == "ext:custom-profiler" for e in load_external_registry()))

        # Privacy sanitizer rejects secrets and emails in registry descriptions.
        fake_secret = "sk-" + "1234567890" + "abcdefghijklmnop"
        with self.assertRaises(ValueError):
            register_external_skill(
                {
                    "name": "bad-skill",
                    "location": "https://example.org/bad",
                    "description": f"Uses secret {fake_secret}",
                }
            )

    def test_python_fallback_engine_matches_sparse_top_k(self) -> None:
        root = self.project_dir / ".agents" / "skills"
        _write_skill(root, "sql-tune", "name: sql-tune\ndescription: Optimize SQLite WAL indexing speed.", "body")
        _write_skill(root, "css-grid", "name: css-grid\ndescription: Responsive CSS layout grid patterns.", "body")

        hits = search_external_skills(
            "SQLite WAL indexing",
            k=1,
            project_dir=self.project_dir,
            include_registry=False,
            force_rebuild=True,
            _use_fts5=False,
        )
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["name"], "sql-tune")
        self.assertGreater(hits[0]["score"], 0.0)


if __name__ == "__main__":
    unittest.main()
