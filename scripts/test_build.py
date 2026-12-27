#!/usr/bin/env python3
"""Contract tests for the thin scripts/build.py CLI wrapper."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import build  # noqa: E402

SAMPLE_MANIFEST = {
    "format": "turboism.plugin.meta",
    "schemaVersion": 3,
    "id": "com.example.sample-plugin",
    "name": "Sample Plugin",
    "version": "1.2.3",
    "language": "py",
    "entry": "main.py:StarterPlugin",
    "turboismApi": "[0.70.19,)",
    "environment": {
        "requiresCubism": True,
        "ui": "swing",
    },
    "lifecycle": {
        "hotReload": True,
    },
    "python": {
        "requiresPython": ">=3.10",
        "vendorDir": "vendor",
    },
}


class BuildWrapperTests(unittest.TestCase):
    """Verifies cross-platform CLI resolution and delegation behavior in scripts/build.py."""

    def test_resolve_plugin_cli_supports_posix_and_windows_layouts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            posix_root = Path(tmp) / "posix-proj"
            posix_cli = posix_root / ".venv" / "bin" / "turboism-plugin"
            posix_cli.parent.mkdir(parents=True)
            posix_cli.write_text("#!/bin/sh\n", encoding="utf-8")

            self.assertEqual(
                build.resolve_plugin_cli(posix_root, is_windows=False),
                posix_cli,
            )

            win_root = Path(tmp) / "win-proj"
            win_cli = win_root / ".venv" / "Scripts" / "turboism-plugin.exe"
            win_cli.parent.mkdir(parents=True)
            win_cli.write_bytes(b"stub")

            self.assertEqual(
                build.resolve_plugin_cli(win_root, is_windows=True),
                win_cli,
            )

    def test_missing_venv_exits_with_setup_guidance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(SystemExit) as ctx:
                build.resolve_plugin_cli(root)
            message = str(ctx.exception)
            self.assertIn("./scripts/setup.sh", message)
            self.assertIn("setup.ps1", message)

    def test_missing_cli_in_venv_exits_with_actionable_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".venv" / "bin").mkdir(parents=True)
            with self.assertRaises(SystemExit) as ctx:
                build.resolve_plugin_cli(root, is_windows=False)
            self.assertIn("turboism-plugin", str(ctx.exception))

    def test_delegates_validate_then_package_with_forwarded_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "plugin.json").write_text(json.dumps(SAMPLE_MANIFEST), encoding="utf-8")
            fake_cli = root / ".venv" / "bin" / "turboism-plugin"
            fake_cli.parent.mkdir(parents=True)
            fake_cli.write_text("", encoding="utf-8")
            output_zip = root / "out" / "custom.zip"

            recorded: list[list[str]] = []

            def fake_run(cmd: list[str], cwd: Path, check: bool) -> subprocess.CompletedProcess[str]:
                self.assertEqual(cwd, root)
                self.assertFalse(check)
                recorded.append(list(cmd))
                return subprocess.CompletedProcess(cmd, 0)

            with patch.object(build.subprocess, "run", side_effect=fake_run):
                rc = build.build_plugin(
                    root,
                    skip_vendor=True,
                    output=output_zip,
                    no_sha256=True,
                    cli_path=fake_cli,
                )

            self.assertEqual(rc, 0)
            self.assertTrue((root / "vendor").is_dir())
            self.assertEqual(
                recorded,
                [
                    [str(fake_cli), "validate", str(root)],
                    [
                        str(fake_cli),
                        "package",
                        str(root),
                        "--skip-vendor",
                        "--output",
                        str(output_zip),
                        "--no-sha256",
                    ],
                ],
            )

    def test_stops_before_package_when_validate_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fake_cli = root / ".venv" / "bin" / "turboism-plugin"
            fake_cli.parent.mkdir(parents=True)
            fake_cli.write_text("", encoding="utf-8")

            recorded: list[list[str]] = []

            def fake_run(cmd: list[str], cwd: Path, check: bool) -> subprocess.CompletedProcess[str]:
                recorded.append(list(cmd))
                return subprocess.CompletedProcess(cmd, 1)

            with patch.object(build.subprocess, "run", side_effect=fake_run):
                rc = build.build_plugin(root, skip_vendor=True, cli_path=fake_cli)

            self.assertEqual(rc, 1)
            self.assertEqual(recorded, [[str(fake_cli), "validate", str(root)]])

    def test_ensure_safe_vendor_dir_ignores_escaping_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            root = parent / "plugin"
            root.mkdir()
            manifest = json.loads(json.dumps(SAMPLE_MANIFEST))
            manifest["python"]["vendorDir"] = "../outside"
            (root / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")

            build.ensure_safe_vendor_dir(root)
            self.assertFalse((parent / "outside").exists())


if __name__ == "__main__":
    unittest.main()
