#!/usr/bin/env python3
"""Tests for build.py frame validation (including optional w/h free crop)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build.py"
EXAMPLE = ROOT / "example"


class FrameValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.site = Path(self.tmp.name) / "site"
        shutil.copytree(EXAMPLE, self.site)
        (self.site / "edits").mkdir(exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def build_site(self):
        return subprocess.run(
            [sys.executable, str(BUILD), str(self.site)],
            capture_output=True, text=True,
        )

    def test_legacy_frame_still_builds(self):
        (self.site / "edits" / "2021-001.json").write_text(
            json.dumps({"frame": {"rotate": 90, "zoom": 2, "x": 0.5, "y": 0.5}}),
            encoding="utf-8",
        )
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_free_crop_frame_with_w_h_builds(self):
        (self.site / "edits" / "2021-001.json").write_text(
            json.dumps({"frame": {"rotate": 270, "zoom": 1.25, "x": 0.5, "y": 0.45, "w": 0.8, "h": 0.6}}),
            encoding="utf-8",
        )
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_invalid_w_h_rejected(self):
        (self.site / "edits" / "2021-001.json").write_text(
            json.dumps({"frame": {"rotate": 0, "zoom": 1, "x": 0.5, "y": 0.5, "w": 1.5, "h": 0.5}}),
            encoding="utf-8",
        )
        r = self.build_site()
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
