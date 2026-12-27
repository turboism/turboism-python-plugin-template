#!/usr/bin/env python3
"""Validate and package a Turboism Python plugin via the turboism-plugin CLI."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Sequence

VENV_DIR_NAME = ".venv"
MANIFEST_FILE_NAME = "plugin.json"
POSIX_BIN_DIR_NAME = "bin"
WINDOWS_SCRIPTS_DIR_NAME = "Scripts"
WINDOWS_CLI_NAMES = (
    "turboism-plugin.exe",
    "turboism-plugin.cmd",
    "turboism-plugin.bat",
    "turboism-plugin",
)
POSIX_CLI_NAMES = ("turboism-plugin",)
SETUP_GUIDANCE = (
    "Run './scripts/setup.sh' (Linux/macOS) or '.\\scripts\\setup.ps1' (Windows) first."
)
VALIDATE_SUBCOMMAND = "validate"
PACKAGE_SUBCOMMAND = "package"
FLAG_SKIP_VENDOR = "--skip-vendor"
FLAG_OUTPUT = "--output"
FLAG_NO_SHA256 = "--no-sha256"


def _candidate_cli_paths(venv_dir: Path, *, is_windows: bool) -> list[Path]:
    """Build ordered candidate paths for the turboism-plugin console script."""
    windows_candidates = [
        venv_dir / WINDOWS_SCRIPTS_DIR_NAME / name for name in WINDOWS_CLI_NAMES
    ]
    posix_candidates = [
        venv_dir / POSIX_BIN_DIR_NAME / name for name in POSIX_CLI_NAMES
    ]
    if is_windows:
        return [*windows_candidates, *posix_candidates]
    return [*posix_candidates, *windows_candidates]


def resolve_plugin_cli(project_root: Path, *, is_windows: bool | None = None) -> Path:
    """Locate the turboism-plugin CLI executable inside the project virtual environment."""
    venv_dir = project_root / VENV_DIR_NAME
    if not venv_dir.is_dir():
        raise SystemExit(
            f"error: virtual environment '{VENV_DIR_NAME}' was not found in {project_root}. "
            f"{SETUP_GUIDANCE}"
        )

    effective_windows = (os.name == "nt") if is_windows is None else is_windows
    for candidate in _candidate_cli_paths(venv_dir, is_windows=effective_windows):
        if candidate.is_file():
            return candidate

    raise SystemExit(
        f"error: 'turboism-plugin' CLI was not found inside '{venv_dir}'. "
        "Install a turboism_sdk release that bundles turboism-plugin. "
        f"{SETUP_GUIDANCE}"
    )


def ensure_safe_vendor_dir(project_root: Path) -> None:
    """Create a declared relative vendorDir inside project_root when missing.

    Invalid or escaping paths remain untouched so turboism-plugin validate reports
    the authoritative contract violation.
    """
    manifest_path = project_root / MANIFEST_FILE_NAME
    if not manifest_path.is_file() or manifest_path.is_symlink():
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return
    if not isinstance(manifest, dict):
        return
    python_cfg = manifest.get("python")
    if not isinstance(python_cfg, dict):
        return
    raw_vendor = python_cfg.get("vendorDir")
    if not isinstance(raw_vendor, str):
        return
    normalized = raw_vendor.strip().replace("\\", "/")
    if not normalized or normalized.startswith("/") or ":" in normalized:
        return
    segments = [seg for seg in normalized.split("/") if seg not in ("", ".")]
    if not segments or any(seg == ".." for seg in segments):
        return

    root_resolved = project_root.resolve()
    vendor_path = project_root.joinpath(*segments)
    if vendor_path.is_symlink():
        return
    vendor_resolved = vendor_path.resolve()
    if vendor_resolved == root_resolved or not vendor_resolved.is_relative_to(root_resolved):
        return
    if not vendor_path.exists():
        vendor_path.mkdir(parents=True, exist_ok=True)


def build_plugin(
    project_root: Path,
    *,
    skip_vendor: bool = False,
    output: Path | None = None,
    no_sha256: bool = False,
    cli_path: Path | None = None,
) -> int:
    """Delegate plugin validation and deterministic packaging to turboism-plugin."""
    resolved_root = project_root.resolve()
    cli = cli_path if cli_path is not None else resolve_plugin_cli(resolved_root)

    ensure_safe_vendor_dir(resolved_root)

    validate_cmd = [str(cli), VALIDATE_SUBCOMMAND, str(resolved_root)]
    validate_result = subprocess.run(validate_cmd, cwd=resolved_root, check=False)
    if validate_result.returncode != 0:
        return validate_result.returncode

    package_cmd = [str(cli), PACKAGE_SUBCOMMAND, str(resolved_root)]
    if skip_vendor:
        package_cmd.append(FLAG_SKIP_VENDOR)
    if output is not None:
        package_cmd.extend([FLAG_OUTPUT, str(output)])
    if no_sha256:
        package_cmd.append(FLAG_NO_SHA256)

    package_result = subprocess.run(package_cmd, cwd=resolved_root, check=False)
    return package_result.returncode


def build_parser() -> argparse.ArgumentParser:
    """Construct the command-line parser for scripts/build.py."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        FLAG_SKIP_VENDOR,
        action="store_true",
        help="Skip running pip install into vendorDir and package existing files as-is.",
    )
    parser.add_argument(
        "-o",
        FLAG_OUTPUT,
        type=Path,
        default=None,
        help="Optional output .zip path (defaults to dist/<id>-<version>.zip).",
    )
    parser.add_argument(
        FLAG_NO_SHA256,
        action="store_true",
        help="Skip writing the .zip.sha256 checksum sidecar.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for scripts/build.py."""
    args = build_parser().parse_args(argv)
    project_root = Path(__file__).resolve().parent.parent
    return build_plugin(
        project_root,
        skip_vendor=bool(args.skip_vendor),
        output=args.output,
        no_sha256=bool(args.no_sha256),
    )


if __name__ == "__main__":
    raise SystemExit(main())
