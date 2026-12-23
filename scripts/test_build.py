#!/usr/bin/env python3
"""Contract tests for scripts/build.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import build  # noqa: E402

SAMPLE_MANIFEST = {
    "schemaVersion": 2,
    "id": "com.example.sample-plugin",
    "name": "Sample Plugin",
    "version": "1.2.3",
    "language": "py",
    "entry": "main.py:StarterPlugin",
    "python": {
        "requiresPython": ">=3.10",
        "vendorDir": "vendor",
    },
}


class BuildPluginZipTests(unittest.TestCase):
    """Verifies archive packaging layout and manifest guardrails."""

    def test_packages_plugin_files_and_excludes_tooling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "plugin.json").write_text(json.dumps(SAMPLE_MANIFEST), encoding="utf-8")
            (root / "main.py").write_text("class StarterPlugin:\n    pass\n", encoding="utf-8")
            (root / "requirements.txt").write_text("# comment\n\n", encoding="utf-8")
            (root / "scripts").mkdir()
            (root / "scripts" / "build.py").write_text("# excluded\n", encoding="utf-8")
            (root / ".venv").mkdir()
            (root / ".venv" / "marker.txt").write_text("excluded\n", encoding="utf-8")
            (root / ".github").mkdir()
            (root / ".github" / "ci.yml").write_text("excluded\n", encoding="utf-8")

            zip_path = build.build_plugin_zip(root, skip_vendor=True)
            self.assertEqual(zip_path.name, "com.example.sample-plugin-1.2.3.zip")

            with zipfile.ZipFile(zip_path, "r") as archive:
                names = set(archive.namelist())
            self.assertIn("plugin.json", names)
            self.assertIn("main.py", names)
            self.assertNotIn("requirements.txt", names)
            self.assertFalse(any(name.startswith(("scripts/", ".venv/", ".github/")) for name in names))

    def test_rejects_vendor_dir_escaping_project_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = json.loads(json.dumps(SAMPLE_MANIFEST))
            manifest["python"]["vendorDir"] = "../outside"
            (root / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
            (root / "main.py").write_text("pass\n", encoding="utf-8")

            with self.assertRaises(SystemExit):
                build.build_plugin_zip(root, skip_vendor=True)

    def test_read_requirements_ignores_comments_and_blanks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            req = Path(tmp) / "requirements.txt"
            req.write_text("# header\n\n  packaging==24.2  \n# trailing\n", encoding="utf-8")
            self.assertEqual(build.read_requirements(req), ["packaging==24.2"])


if __name__ == "__main__":
    unittest.main()
