"""Open-source privacy and repository hygiene checks.

Ensures publishable (non-gitignored) files do not contain personal home paths,
personal email addresses, hardcoded Google Drive IDs, or common API keys.
"""

from __future__ import annotations

from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent

IGNORED_DIRS = {
    ".git",
    "__pycache__",
    ".crsi_local",
    ".crsi_sync",
    ".crsi_backups",
    ".crsi_worktrees",
    "other_models_opinion_add_this_folder_to_git_ignore",
    "human_test_perfomed_by_the_creator_of_this_system",
    "build",
    "dist",
    ".ruff_cache",
    "git_diagram",
}

IGNORED_ROOT_FILES = {
    "crsi_cloud_config.json",
    ".crsi_state.json",
    ".crsi_worktree_state.json",
    ".crsi_events.jsonl",
    ".crsi_ledger.lock",
    ".crsi_rules.lock",
    ".crsi_eval_cache.json",
    ".crsi_eval_cache.lock",
    ".crsi_index.sqlite",
    ".crsi_index.lock",
    ".crsi_index.sqlite-wal",
    ".crsi_index.sqlite-shm",
    ".crsi_index.sqlite-journal",
    ".coverage",
    ".env",
}

ALLOWED_EXAMPLE_EMAILS = {
    "you@example.com",
    "user@example.com",
    "alice@example.com",
    "bob@example.com",
    "client@acme.com",
    "noreply@digest.com",
    "peer@team.org",
    "legal@partner.org",
}

PATTERNS = [
    ("windows_user_path", re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"'`]+", re.IGNORECASE)),
    ("unix_home_path", re.compile(r"(?:/Users/|/home/)[A-Za-z0-9._-]+")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b")),
    ("github_pat", re.compile(r"\bghp_[0-9A-Za-z]{20,}\b")),
    ("openai_key", re.compile(r"\bsk-[0-9A-Za-z]{20,}\b")),
    (
        "drive_url_id",
        re.compile(
            r"(?:(?:docs|sheets|slides)\.google\.com/(?:spreadsheets|document|presentation)/d/"
            r"|drive\.google\.com/(?:file/d/|drive/folders/|open\?id=))[A-Za-z0-9_-]{20,}",
            re.IGNORECASE,
        ),
    ),
    ("drive_parent_id", re.compile(r"--parent\s+[A-Za-z0-9_-]{20,}")),
]

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


BINARY_EXTENSIONS = frozenset({
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".ico",
    ".bmp",
    ".pdf",
    ".zip",
})


def iter_publishable_files(root: Path = REPO_ROOT) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() in BINARY_EXTENSIONS:
            continue
        rel = path.relative_to(root)
        if rel.parts[:2] == ("docs", "my_prompts"):
            continue
        if any(part in IGNORED_DIRS or part.endswith(".egg-info") for part in rel.parts):
            continue
        if len(rel.parts) == 1 and rel.name in IGNORED_ROOT_FILES:
            continue
        if rel.as_posix() in (
            "examples/real_transfer_trial/trial_runs.jsonl",
            "examples/cognitive_transfer_bench/bench_runs.jsonl",
        ):
            continue
        if rel.name.startswith(".env"):
            continue
        files.append(path)
    return files


class TestOpenSourceHygiene(unittest.TestCase):
    def test_no_personal_paths_secrets_or_drive_ids(self) -> None:
        violations: list[str] = []
        for path in iter_publishable_files():
            rel = path.relative_to(REPO_ROOT).as_posix()
            text = path.read_text(encoding="utf-8", errors="ignore")
            for label, regex in PATTERNS:
                for match in regex.finditer(text):
                    # Ignore regex definition lines inside this test file itself
                    if rel == "tests/test_hygiene.py":
                        continue
                    violations.append(f"{rel} [{label}]: {match.group(0)}")

            if rel != "tests/test_hygiene.py":
                for match in EMAIL_RE.finditer(text):
                    email = match.group(0).lower()
                    if email not in ALLOWED_EXAMPLE_EMAILS and not email.endswith("@example.com"):
                        violations.append(f"{rel} [email]: {email}")

        self.assertEqual(violations, [], "Privacy hygiene violations found:\n" + "\n".join(violations))

    def test_required_oss_files_present(self) -> None:
        for required in ("LICENSE", "pyproject.toml", "CONTRIBUTING.md", "sim_ledger.example.json", "crsi_cloud_config.example.json"):
            self.assertTrue((REPO_ROOT / required).exists(), f"Missing required OSS file: {required}")


if __name__ == "__main__":
    unittest.main()
