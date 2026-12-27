#!/usr/bin/env python3
"""Offline contract tests for scripts/setup.sh, scripts/setup.ps1, and scripts/_setup_impl.py."""

from __future__ import annotations

import base64
import csv
import hashlib
import http.server
import io
import json
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

TEMPLATE_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _setup_impl as setup_impl  # noqa: E402

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
FAKE_PLUGIN_CLI_SOURCE = '''"""Minimal offline turboism-plugin CLI stub for setup contract tests."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes", "y")


def _cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.dir).resolve()
    manifest_path = root / "plugin.json"
    prev_entry = None
    if manifest_path.is_file():
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        raw = str(old.get("entry") or "")
        if ":" in raw:
            prev_entry = raw.split(":", 1)[0].strip()

    module_rel = args.module if args.module.endswith(".py") else f"{args.module}.py"
    requires_cubism = bool(args.requires_cubism)
    ui = args.ui or ("swing" if requires_cubism else "none")
    manifest = {
        "format": "turboism.plugin.meta",
        "schemaVersion": 3,
        "id": args.id,
        "name": args.name,
        "version": "0.1.0",
        "description": args.description or "Starter plugin.",
        "language": "py",
        "entry": f"{module_rel}:{args.class_name}",
        "turboismApi": args.turboism_api or "[0.70.19,)",
        "authors": [{"name": args.author}],
        "license": args.license or "MIT",
        "category": args.category or "workflow",
        "tags": ["python"],
        "permissions": [
            {
                "id": "turboism.action.register",
                "scope": "application",
                "reason": "Register starter plugin action.",
            }
        ],
        "environment": {
            "requiresCubism": requires_cubism,
            "ui": ui,
        },
        "lifecycle": {"hotReload": True},
        "python": {
            "requiresPython": args.requires_python or ">=3.10",
            "vendorDir": args.vendor_dir or "vendor",
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\\n", encoding="utf-8")

    if args.cubism_versions:
        versions = [v.strip() for v in args.cubism_versions.split(",") if v.strip()]
        sidecar = {
            "format": "turboism.plugin-cubism-versions/v1",
            "plugin": args.id,
            "supportedVersions": versions,
        }
        if args.full_feature_versions:
            sidecar["fullFeatureVersions"] = [
                v.strip() for v in args.full_feature_versions.split(",") if v.strip()
            ]
        (root / "cubism-versions.json").write_text(
            json.dumps(sidecar, indent=2) + "\\n", encoding="utf-8"
        )

    if prev_entry and prev_entry != module_rel:
        old_path = root / prev_entry
        if old_path.is_file():
            old_path.unlink()

    target_mod = root / module_rel
    target_mod.parent.mkdir(parents=True, exist_ok=True)
    target_mod.write_text(
        f"class {args.class_name}:\\n    pass\\n",
        encoding="utf-8",
    )

    tests_dir = root / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    mod_import = module_rel[:-3].replace("/", ".")
    (tests_dir / "test_plugin.py").write_text(
        f"from {mod_import} import {args.class_name}\\n",
        encoding="utf-8",
    )
    (root / (args.vendor_dir or "vendor")).mkdir(parents=True, exist_ok=True)
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    target = Path(args.target).resolve()
    manifest = json.loads((target / "plugin.json").read_text(encoding="utf-8"))
    if not isinstance(manifest.get("environment", {}).get("requiresCubism"), bool):
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="turboism-plugin")
    sub = parser.add_subparsers(dest="command", required=True)
    p_init = sub.add_parser("init")
    p_init.add_argument("--dir", default=".")
    p_init.add_argument("--id", required=True)
    p_init.add_argument("--name", required=True)
    p_init.add_argument("--description", default="")
    p_init.add_argument("--module", default="main.py")
    p_init.add_argument("--class-name", default="StarterPlugin")
    p_init.add_argument("--author", default="Your Name")
    p_init.add_argument("--license", default="MIT")
    p_init.add_argument("--requires-cubism", type=_parse_bool, default=True)
    p_init.add_argument("--ui", default="")
    p_init.add_argument("--requires-python", default=">=3.10")
    p_init.add_argument("--vendor-dir", default="vendor")
    p_init.add_argument("--turboism-api", default="")
    p_init.add_argument("--category", default="workflow")
    p_init.add_argument("--cubism-versions", default="")
    p_init.add_argument("--full-feature-versions", default="")
    p_init.add_argument("-y", "--yes", "--non-interactive", action="store_true")
    p_init.set_defaults(func=_cmd_init)

    p_val = sub.add_parser("validate")
    p_val.add_argument("target", nargs="?", default=".")
    p_val.set_defaults(func=_cmd_validate)

    ns = parser.parse_args(argv)
    return int(ns.func(ns))
'''


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_fake_sdk_wheel(dest_dir: Path, version: str, *, include_cli: bool = True) -> Path:
    """Create a valid offline pure-Python PEP 427 wheel for setup testing."""
    pep440 = setup_impl.to_pep440_version(version)
    wheel_name = f"turboism_sdk-{pep440}-py3-none-any.whl"
    wheel_path = dest_dir / wheel_name
    dist_info = f"turboism_sdk-{pep440}.dist-info"

    entries: list[tuple[str, bytes]] = [
        ("turboism/__init__.py", f'__version__ = "{pep440}"\n'.encode("utf-8")),
        (
            "turboism/action.py",
            b"class Action:\n    @staticmethod\n    def of(aid, label, fn):\n        return (aid, label, fn)\n",
        ),
        (
            "turboism/cubism/__init__.py",
            b"",
        ),
        (
            "turboism/cubism/id.py",
            b"class ParameterId:\n    def __init__(self, value: str) -> None:\n        self.value = value\n",
        ),
        (
            "turboism/plugin.py",
            b"class PluginContext:\n    pass\n",
        ),
        (
            f"{dist_info}/METADATA",
            (
                "Metadata-Version: 2.1\n"
                "Name: turboism-sdk\n"
                f"Version: {pep440}\n"
            ).encode("utf-8"),
        ),
        (
            f"{dist_info}/WHEEL",
            (
                "Wheel-Version: 1.0\n"
                "Generator: test-setup\n"
                "Root-Is-Purelib: true\n"
                "Tag: py3-none-any\n"
            ).encode("utf-8"),
        ),
    ]
    if include_cli:
        entries.append(("turboism/plugin_cli.py", FAKE_PLUGIN_CLI_SOURCE.encode("utf-8")))
        entries.append(
            (
                f"{dist_info}/entry_points.txt",
                b"[console_scripts]\nturboism-plugin = turboism.plugin_cli:main\n",
            )
        )

    record_rows: list[tuple[str, str, str]] = []
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(wheel_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, payload in entries:
            info = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_TIME)
            zf.writestr(info, payload)
            digest = (
                base64.urlsafe_b64encode(hashlib.sha256(payload).digest())
                .rstrip(b"=")
                .decode("ascii")
            )
            record_rows.append((arcname, f"sha256={digest}", str(len(payload))))

        record_arcname = f"{dist_info}/RECORD"
        record_rows.append((record_arcname, "", ""))
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerows(record_rows)
        zf.writestr(zipfile.ZipInfo(record_arcname, date_time=FIXED_ZIP_TIME), buf.getvalue())

    return wheel_path


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


class PythonTemplateSetupTests(unittest.TestCase):
    """Verifies release API resolution, SHA-256 checks, CLI init delegation, and idempotency."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="turboism-py-setup-test-")
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)

    def copy_template(self, name: str = "project") -> Path:
        dest = self.work / name
        for src in sorted(TEMPLATE_DIR.rglob("*")):
            if not src.is_file():
                continue
            rel = src.relative_to(TEMPLATE_DIR)
            if rel.parts[0] in (".git", ".venv", "dist", "vendor", "__pycache__", ".mypy_cache"):
                continue
            if "__pycache__" in rel.parts:
                continue
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
        return dest

    def populate_release_fixture(
        self,
        serve_root: Path,
        *,
        version: str,
        channel: str,
        compat_versions: list[str],
        include_wheel: bool = True,
        include_cli: bool = True,
        tamper_hash: bool = False,
    ) -> None:
        tag = f"v{version}"
        dl_dir = serve_root / "releases" / "download" / tag
        dl_dir.mkdir(parents=True, exist_ok=True)

        assets = []
        if include_wheel:
            wheel_path = make_fake_sdk_wheel(dl_dir, version, include_cli=include_cli)
            wheel_bytes = wheel_path.read_bytes()
            digest = "0" * 64 if tamper_hash else sha256_hex(wheel_bytes)
            sha_path = dl_dir / f"{wheel_path.name}.sha256"
            sha_path.write_text(f"{digest}  {wheel_path.name}\n", encoding="utf-8")
            assets = [
                {"name": wheel_path.name, "browser_download_url": wheel_path.as_uri()},
                {"name": sha_path.name, "browser_download_url": sha_path.as_uri()},
            ]

        api_dir = serve_root / "v1" / "releases"
        api_dir.mkdir(parents=True, exist_ok=True)
        release_doc = {
            "schemaVersion": 1,
            "channel": channel,
            "status": "ready",
            "release": {
                "version": version,
                "tag": tag,
                "channel": channel,
                "compatibility": {
                    "cubismEditor": {
                        "versions": compat_versions,
                    }
                },
            },
        }
        (api_dir / f"{channel}.json").write_text(json.dumps(release_doc), encoding="utf-8")

        gh_dir = serve_root / "repos" / "turboism" / "Turboism" / "releases"
        gh_dir.mkdir(parents=True, exist_ok=True)
        marker = json.dumps({"schemaVersion": 1, "cubismEditor": {"versions": compat_versions}})
        gh_release = {
            "id": 1,
            "tag_name": tag,
            "draft": False,
            "prerelease": channel != "stable",
            "body": f"Release notes\n<!-- turboism-compatibility-v1 {marker} -->\n",
            "assets": assets,
        }
        (gh_dir / "latest").write_text(json.dumps(gh_release), encoding="utf-8")
        tags_dir = gh_dir / "tags"
        tags_dir.mkdir(parents=True, exist_ok=True)
        (tags_dir / tag).write_text(json.dumps(gh_release), encoding="utf-8")

    def _run_native_setup(
        self, project: Path, args: list[str], env: dict[str, str]
    ) -> subprocess.CompletedProcess[str]:
        if os.name == "nt":
            pwsh_bin = shutil.which("pwsh") or shutil.which("powershell")
            self.assertIsNotNone(pwsh_bin, "PowerShell is required to test setup.ps1 on Windows")
            cmd = [
                str(pwsh_bin),
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(project / "scripts" / "setup.ps1"),
                "-Python",
                sys.executable,
                *args,
            ]
        else:
            cmd = [
                "bash",
                str(project / "scripts" / "setup.sh"),
                "--python",
                sys.executable,
                *args,
            ]
        return subprocess.run(cmd, cwd=project, env=env, capture_output=True, text=True)

    def test_release_api_rename_preserves_template_files_and_is_idempotent(self) -> None:
        serve = self.work / "serve-main"
        self.populate_release_fixture(
            serve,
            version="0.70.20-beta.1",
            channel="beta",
            compat_versions=["5.2.03", "5.3.04", "5.3.05"],
        )
        project = self.copy_template("renamed-project")
        env = os.environ.copy()
        env["TURBOISM_SETUP_RELEASE_API_URL"] = (serve / "v1" / "releases").as_uri()
        env["TURBOISM_SETUP_GITHUB_API_URL"] = (
            serve / "repos" / "turboism" / "Turboism" / "releases"
        ).as_uri()
        env["TURBOISM_SETUP_DOWNLOAD_BASE_URL"] = (serve / "releases" / "download").as_uri()

        res = self._run_native_setup(
            project,
            [
                "--channel",
                "beta",
                "--id",
                "com.acme.demo-plugin",
                "--name",
                "Demo Plugin",
                "--module",
                "demo_entry.py",
                "--class-name",
                "DemoPlugin",
                "--author",
                "Ada Lovelace",
                "--requires-cubism",
                "false",
                "--non-interactive",
            ],
            env,
        )
        self.assertEqual(res.returncode, 0, res.stderr + "\n" + res.stdout)

        manifest = json.loads((project / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schemaVersion"], 3)
        self.assertEqual(manifest["id"], "com.acme.demo-plugin")
        self.assertEqual(manifest["name"], "Demo Plugin")
        self.assertEqual(manifest["entry"], "demo_entry.py:DemoPlugin")
        self.assertEqual(manifest["authors"], [{"name": "Ada Lovelace"}])
        self.assertEqual(manifest["turboismApi"], "[0.70.20,)")
        self.assertFalse(manifest["environment"]["requiresCubism"])
        self.assertEqual(manifest["environment"]["ui"], "none")

        self.assertTrue((project / "demo_entry.py").is_file())
        self.assertFalse((project / "main.py").exists())
        self.assertIn(
            "from demo_entry import DemoPlugin",
            (project / "tests" / "test_plugin.py").read_text(encoding="utf-8"),
        )

        sidecar = json.loads((project / "cubism-versions.json").read_text(encoding="utf-8"))
        self.assertEqual(sidecar["format"], "turboism.plugin-cubism-versions/v1")
        self.assertEqual(sidecar["plugin"], "com.acme.demo-plugin")
        self.assertEqual(sidecar["supportedVersions"], ["5.2.03", "5.3.04", "5.3.05"])
        self.assertEqual(sidecar["fullFeatureVersions"], ["5.2.03", "5.3.04", "5.3.05"])

        # Template scaffolding files must remain intact after init rename.
        for preserved in (
            project / "scripts" / "build.py",
            project / ".github" / "workflows" / "build.yml",
            project / "README.md",
            project / "README.zh-CN.md",
            project / "pyproject.toml",
            project / "pyrightconfig.json",
        ):
            self.assertTrue(preserved.is_file(), f"Missing preserved file: {preserved}")

        # Edit plugin source, advance release fixture, and verify idempotent re-run preserves user code.
        custom_marker = "# custom-user-logic\n"
        entry_path = project / "demo_entry.py"
        entry_path.write_text(
            entry_path.read_text(encoding="utf-8") + custom_marker, encoding="utf-8"
        )
        self.populate_release_fixture(
            serve,
            version="0.70.21-beta.1",
            channel="beta",
            compat_versions=["5.3.04", "5.3.05"],
        )
        res2 = self._run_native_setup(project, ["--channel", "beta", "--non-interactive"], env)
        self.assertEqual(res2.returncode, 0, res2.stderr + "\n" + res2.stdout)

        self.assertIn(custom_marker, entry_path.read_text(encoding="utf-8"))
        manifest2 = json.loads((project / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest2["id"], "com.acme.demo-plugin")
        self.assertEqual(manifest2["turboismApi"], "[0.70.21,)")
        sidecar2 = json.loads((project / "cubism-versions.json").read_text(encoding="utf-8"))
        self.assertEqual(sidecar2["supportedVersions"], ["5.3.04", "5.3.05"])

    def test_github_fallback_and_sha256_mismatch_rejection(self) -> None:
        serve = self.work / "http-serve"
        self.populate_release_fixture(
            serve,
            version="0.70.20-beta.2",
            channel="beta",
            compat_versions=["5.3.04", "5.3.05"],
            tamper_hash=True,
        )

        handler = lambda *a, **kw: _QuietHandler(*a, directory=str(serve), **kw)  # noqa: E731
        with socketserver.TCPServer(("127.0.0.1", 0), handler) as httpd:
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                project = self.copy_template("hash-mismatch")
                env = os.environ.copy()
                env["TURBOISM_SETUP_RELEASE_API_URL"] = f"http://127.0.0.1:{port}/missing"
                env["TURBOISM_SETUP_GITHUB_API_URL"] = (
                    f"http://127.0.0.1:{port}/repos/turboism/Turboism/releases"
                )
                env["TURBOISM_SETUP_DOWNLOAD_BASE_URL"] = (
                    f"http://127.0.0.1:{port}/releases/download"
                )

                res = self._run_native_setup(
                    project,
                    ["--version", "0.70.20-beta.2", "--non-interactive"],
                    env,
                )
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("SHA-256 mismatch", res.stderr)
                self.assertFalse((project / ".venv").exists())
            finally:
                httpd.shutdown()

    def test_missing_wheel_and_legacy_wheel_without_cli_fail_actionably(self) -> None:
        serve = self.work / "missing-wheel-serve"
        self.populate_release_fixture(
            serve,
            version="0.70.16",
            channel="stable",
            compat_versions=["5.3.05"],
            include_wheel=False,
        )
        project_missing = self.copy_template("missing-wheel-project")
        env = os.environ.copy()
        env["TURBOISM_SETUP_RELEASE_API_URL"] = (serve / "v1" / "releases").as_uri()
        env["TURBOISM_SETUP_GITHUB_API_URL"] = (
            serve / "repos" / "turboism" / "Turboism" / "releases"
        ).as_uri()
        env["TURBOISM_SETUP_DOWNLOAD_BASE_URL"] = (serve / "releases" / "download").as_uri()

        res = self._run_native_setup(
            project_missing, ["--channel", "stable", "--non-interactive"], env
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("predates standalone Python SDK wheel distribution", res.stderr)

        legacy_wheel = make_fake_sdk_wheel(
            self.work / "legacy-whl", "0.70.19-beta.1", include_cli=False
        )
        project_legacy = self.copy_template("legacy-wheel-project")
        res_legacy = self._run_native_setup(
            project_legacy, ["--wheel", str(legacy_wheel), "--non-interactive"], os.environ.copy()
        )
        self.assertNotEqual(res_legacy.returncode, 0)
        self.assertIn("predates CLI bundling", res_legacy.stderr)

    def test_url_policy_rejects_non_https_without_local_override(self) -> None:
        with self.assertRaises(setup_impl.SetupError) as ctx_local:
            setup_impl.validate_url("http://127.0.0.1:8000/beta.json", allow_local_override=False)
        self.assertIn("refusing non-HTTPS URL", str(ctx_local.exception))

        with self.assertRaises(setup_impl.SetupError) as ctx_remote:
            setup_impl.validate_url("http://example.com/beta.json", allow_local_override=True)
        self.assertIn("refusing non-HTTPS URL", str(ctx_remote.exception))

    def test_wrappers_and_workflows_maintain_contract_parity(self) -> None:
        sh_text = (TEMPLATE_DIR / "scripts" / "setup.sh").read_text(encoding="utf-8")
        ps1_text = (TEMPLATE_DIR / "scripts" / "setup.ps1").read_text(encoding="utf-8")
        for flag in (
            "--channel",
            "--version",
            "--wheel",
            "--id",
            "--name",
            "--module",
            "--class-name",
            "--author",
            "--requires-cubism",
            "--cubism-versions",
            "--non-interactive",
        ):
            self.assertIn(flag, sh_text)
            self.assertIn(flag, ps1_text)

        build_yml = (TEMPLATE_DIR / ".github" / "workflows" / "build.yml").read_text(
            encoding="utf-8"
        )
        for token in (
            "scripts/test_build.py",
            "scripts/test_setup.py",
            "mypy",
            "unittest discover -s tests",
            "turboism-plugin validate",
            "scripts/build.py",
            ".sha256",
        ):
            self.assertIn(token, build_yml)

        sync_yml = (TEMPLATE_DIR / ".github" / "workflows" / "sync-sdk-version.yml").read_text(
            encoding="utf-8"
        )
        for token in (
            "SDK_SYNC_APP_ID",
            "SDK_SYNC_APP_PRIVATE_KEY",
            "https://api.turboism.dev/v1/releases/",
            "plugin.json",
            "cubism-versions.json",
            "workflow_dispatch",
            "schedule:",
        ):
            self.assertIn(token, sync_yml)


if __name__ == "__main__":
    unittest.main(verbosity=2)
