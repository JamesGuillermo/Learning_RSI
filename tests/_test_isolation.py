"""Shared hermetic test isolation mixin for CRSI unit tests.

Isolates `CRSI_HOME` and `CRSI_CONTROLLER_DIR` into per-test temporary directories so
running `python -m unittest discover -s tests` never modifies host `~/.crsi/lessons.jsonl`
or `~/.crsi/sessions/`.
"""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest


class IsolatedCRSITestCase(unittest.TestCase):
    """TestCase base class that isolates CRSI_HOME and CRSI_CONTROLLER_DIR per test method."""

    _iso_tmp: tempfile.TemporaryDirectory[str] | None = None
    _iso_prev_env: dict[str, str | None] | None = None
    isolated_home: Path
    isolated_controller_dir: Path

    def setUp(self) -> None:
        super().setUp()
        self._iso_tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        base = Path(self._iso_tmp.name)
        self.isolated_home = base / "crsi_home"
        self.isolated_controller_dir = base / "crsi_controller"
        self.isolated_home.mkdir(parents=True, exist_ok=True)
        self.isolated_controller_dir.mkdir(parents=True, exist_ok=True)
        self._iso_prev_env = {
            "CRSI_HOME": os.environ.get("CRSI_HOME"),
            "CRSI_CONTROLLER_DIR": os.environ.get("CRSI_CONTROLLER_DIR"),
        }
        os.environ["CRSI_HOME"] = str(self.isolated_home)
        os.environ["CRSI_CONTROLLER_DIR"] = str(self.isolated_controller_dir)

    def tearDown(self) -> None:
        try:
            if self._iso_prev_env is not None:
                for key, prev in self._iso_prev_env.items():
                    if prev is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = prev
        finally:
            if self._iso_tmp is not None:
                self._iso_tmp.cleanup()
                self._iso_tmp = None
            super().tearDown()
