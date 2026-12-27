#!/usr/bin/env python3
"""Cross-platform setup implementation for Turboism Python plugin templates.

Resolves Turboism releases via api.turboism.dev (falling back to GitHub Releases),
downloads and verifies the turboism_sdk wheel against its SHA-256 sidecar, creates
or updates .venv, and delegates project scaffolding to turboism-plugin init.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import build as build_script  # noqa: E402

DEFAULT_REPO = "turboism/Turboism"
DEFAULT_CHANNEL = "beta"
VALID_CHANNELS = ("beta", "stable")
DEFAULT_RELEASE_API_BASE = "https://api.turboism.dev/v1/releases"
GITHUB_API_RELEASES_TEMPLATE = "https://api.github.com/repos/{repo}/releases"
GITHUB_DOWNLOAD_BASE_TEMPLATE = "https://github.com/{repo}/releases/download"

ENV_TURBOISM_REPO = "TURBOISM_REPO"
ENV_RELEASE_API_URL = "TURBOISM_SETUP_RELEASE_API_URL"
ENV_GITHUB_API_URL = "TURBOISM_SETUP_GITHUB_API_URL"
ENV_DOWNLOAD_BASE_URL = "TURBOISM_SETUP_DOWNLOAD_BASE_URL"
ENV_GITHUB_TOKEN = "GITHUB_TOKEN"
ENV_CI = "CI"

HTTP_USER_AGENT = "turboism-python-plugin-template-setup/2"
HTTP_TIMEOUT_SECONDS = 30
DOWNLOAD_TIMEOUT_SECONDS = 120
GITHUB_RELEASES_PER_PAGE = 30
HTTP_STATUS_NOT_FOUND = 404

WHEEL_PREFIX = "turboism_sdk-"
WHEEL_SUFFIX = "-py3-none-any.whl"
SHA256_SUFFIX = ".sha256"
WHEEL_REQUIRED_PACKAGE_PREFIX = "turboism/"

MANIFEST_FILE = "plugin.json"
CUBISM_SIDECAR_FILE = "cubism-versions.json"
CUBISM_SIDECAR_FORMAT = "turboism.plugin-cubism-versions/v1"
UNIT_TEST_REL_PATH = Path("tests") / "test_plugin.py"
VENV_DIR_NAME = ".venv"
MIN_SCHEMA_VERSION = 3

DEFAULT_PLUGIN_ID = "com.example.my-python-plugin"
DEFAULT_PLUGIN_NAME = "My Python Plugin"
DEFAULT_DESCRIPTION = "Starter full-lifecycle Python plugin for Turboism."
DEFAULT_MODULE = "main.py"
DEFAULT_CLASS_NAME = "StarterPlugin"
DEFAULT_AUTHOR = "Your Name"
DEFAULT_LICENSE = "MIT"
DEFAULT_CATEGORY = "workflow"
DEFAULT_REQUIRES_PYTHON = ">=3.10"
DEFAULT_VENDOR_DIR = "vendor"
DEFAULT_TURBOISM_API = "[0.70.19,)"
DEFAULT_UI_WITH_CUBISM = "swing"
DEFAULT_UI_WITHOUT_CUBISM = "none"

DEFAULT_REVIEWED_CUBISM_VERSIONS: tuple[str, ...] = (
    "5.0.00",
    "5.0.01",
    "5.0.02",
    "5.0.03",
    "5.0.04",
    "5.0.05",
    "5.0.06",
    "5.1.00",
    "5.1.01",
    "5.1.02",
    "5.1.03",
    "5.2.00",
    "5.2.01",
    "5.2.02",
    "5.2.03",
    "5.3.00",
    "5.3.01",
    "5.3.02",
    "5.3.03",
    "5.3.04",
    "5.3.05",
)

RE_RELEASE_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$")
RE_BASE_SEMVER = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
RE_NIGHTLY_VERSION = re.compile(r"^(.+)-0\.nightly\.([1-9]\d*)$")
RE_PRERELEASE_VERSION = re.compile(r"^(.+)-(alpha|beta|rc)\.(0|[1-9]\d*)$")
RE_CUBISM_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
RE_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
RE_COMPAT_COMMENT = re.compile(r"<!-- turboism-compatibility-v1 ([\s\S]*?) -->")
RE_VERSION_RANGE = re.compile(
    r"^\[((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)),"
    r"((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))?\)$"
)
RE_LOCAL_HTTP = re.compile(r"^http://(127\.0\.0\.1|localhost)(:[0-9]+)?/")

PRERELEASE_PEP440_TAGS = {"alpha": "a", "beta": "b", "rc": "rc"}
TRUTHY_STRINGS = frozenset({"1", "true", "yes", "y"})
FALSY_STRINGS = frozenset({"0", "false", "no", "n"})


class SetupError(Exception):
    """Raised when setup configuration, network validation, or installation fails."""


@dataclass(frozen=True)
class ReleaseInfo:
    """Resolved release metadata and wheel asset location."""

    version: str
    compat_versions: tuple[str, ...]
    wheel_name: str
    wheel_url: str
    sha_url: str
    source: str


@dataclass(frozen=True)
class CurrentMetadata:
    """Current plugin metadata read from plugin.json and cubism-versions.json."""

    manifest_exists: bool
    schema_version: int
    plugin_id: str
    name: str
    description: str
    module_path: str
    class_name: str
    author: str
    license_name: str
    requires_cubism: bool
    ui: str
    requires_python: str
    vendor_dir: str
    category: str
    turboism_api: str
    cubism_versions: tuple[str, ...]


def to_pep440_version(version: str) -> str:
    """Convert a Turboism SemVer or channel version into a canonical PEP 440 version."""
    cleaned = version.strip()
    if cleaned.endswith("-SNAPSHOT"):
        return cleaned[: -len("-SNAPSHOT")] + ".dev0"
    nightly = RE_NIGHTLY_VERSION.fullmatch(cleaned)
    if nightly:
        return f"{nightly.group(1)}.dev{nightly.group(2)}"
    pre = RE_PRERELEASE_VERSION.fullmatch(cleaned)
    if pre:
        tag = PRERELEASE_PEP440_TAGS[pre.group(2)]
        return f"{pre.group(1)}{tag}{pre.group(3)}"
    return cleaned


def wheel_filename_for_version(version: str) -> str:
    """Build the canonical turboism_sdk wheel filename for a Turboism release version."""
    return f"{WHEEL_PREFIX}{to_pep440_version(version)}{WHEEL_SUFFIX}"


def base_semver(version: str) -> str:
    """Extract the leading MAJOR.MINOR.PATCH core from a release version string."""
    match = RE_BASE_SEMVER.match(version.strip())
    if not match:
        raise SetupError(f"invalid version format: {version}")
    return match.group(0)


def semver_tuple(version: str) -> tuple[int, int, int]:
    """Convert a strict MAJOR.MINOR.PATCH string into a numeric comparison tuple."""
    parts = version.split(".")
    return (int(parts[0]), int(parts[1]), int(parts[2]))


def merge_turboism_api(current_range: str, resolved_version: str | None) -> str:
    """Advance the lower bound of turboismApi without downgrading existing constraints."""
    if not resolved_version:
        return current_range or DEFAULT_TURBOISM_API

    target_base = base_semver(resolved_version)
    match = RE_VERSION_RANGE.fullmatch((current_range or "").strip())
    if not match:
        return f"[{target_base},)"

    current_lower = match.group(1)
    current_upper = match.group(2)
    if semver_tuple(target_base) <= semver_tuple(current_lower):
        return current_range.strip()
    if current_upper and semver_tuple(target_base) < semver_tuple(current_upper):
        return f"[{target_base},{current_upper})"
    return f"[{target_base},)"


def sort_cubism_versions(versions: Sequence[str]) -> list[str]:
    """Validate, deduplicate, and numerically sort Cubism Editor version strings."""
    cleaned: list[str] = []
    for raw in versions:
        ver = raw.strip()
        if not ver:
            continue
        if not RE_CUBISM_VERSION.fullmatch(ver):
            raise SetupError(f"invalid Cubism version: {ver}")
        cleaned.append(ver)
    if not cleaned:
        raise SetupError("Cubism version list must not be empty")
    return sorted(set(cleaned), key=semver_tuple)


def parse_bool_flag(raw: str, flag_name: str) -> bool:
    """Parse a strict boolean CLI option value."""
    lowered = raw.strip().lower()
    if lowered in TRUTHY_STRINGS:
        return True
    if lowered in FALSY_STRINGS:
        return False
    raise SetupError(f"{flag_name} must be true or false (got '{raw}')")


def has_local_url_override(env: dict[str, str]) -> bool:
    """Return True when any local test endpoint override environment variable is set."""
    return bool(
        env.get(ENV_RELEASE_API_URL)
        or env.get(ENV_GITHUB_API_URL)
        or env.get(ENV_DOWNLOAD_BASE_URL)
    )


def validate_url(url: str, *, allow_local_override: bool) -> None:
    """Enforce HTTPS-only URLs unless explicit local test overrides allow loopback or file URLs."""
    if url.startswith("https://"):
        return
    if allow_local_override and (url.startswith("file://") or RE_LOCAL_HTTP.match(url)):
        return
    raise SetupError(f"refusing non-HTTPS URL: {url}")


class _ValidatedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validates redirect targets against the URL security policy and strips GitHub tokens."""

    def __init__(self, *, allow_local_override: bool) -> None:
        super().__init__()
        self._allow_local_override = allow_local_override

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        validate_url(newurl, allow_local_override=self._allow_local_override)
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            parsed = urllib.parse.urlsplit(newurl)
            if parsed.scheme != "https" or parsed.hostname != "api.github.com":
                redirected.remove_header("Authorization")
        return redirected


def _build_url_opener(*, allow_local_override: bool) -> urllib.request.OpenerDirector:
    ssl_ctx = ssl.create_default_context()
    ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl_ctx),
        _ValidatedRedirectHandler(allow_local_override=allow_local_override),
    )


def _file_url_to_path(url: str) -> Path:
    parsed = urllib.parse.urlsplit(url)
    raw_path = urllib.request.url2pathname(urllib.parse.unquote(parsed.path))
    if parsed.netloc and parsed.netloc not in ("", "localhost"):
        if re.fullmatch(r"[A-Za-z]:", parsed.netloc):
            raw_path = f"{parsed.netloc}{raw_path}"
        else:
            raw_path = f"//{parsed.netloc}{raw_path}"
    return Path(raw_path)


def _request_headers(url: str, github_token: str, accept: str) -> dict[str, str]:
    headers = {"Accept": accept, "User-Agent": HTTP_USER_AGENT}
    parsed = urllib.parse.urlsplit(url)
    if github_token and parsed.scheme == "https" and parsed.hostname == "api.github.com":
        headers["Authorization"] = f"Bearer {github_token}"
    return headers


def fetch_json(
    url: str,
    *,
    allow_local_override: bool,
    github_token: str,
    accept: str = "application/json",
) -> Any:
    """Fetch and parse a JSON payload while enforcing URL safety policy."""
    validate_url(url, allow_local_override=allow_local_override)
    if url.startswith("file://"):
        local_path = _file_url_to_path(url)
        if not local_path.is_file():
            raise FileNotFoundError(f"local file not found: {local_path}")
        return json.loads(local_path.read_text(encoding="utf-8"))

    opener = _build_url_opener(allow_local_override=allow_local_override)
    req = urllib.request.Request(url, headers=_request_headers(url, github_token, accept))
    with opener.open(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_asset(
    url: str,
    destination: Path,
    *,
    allow_local_override: bool,
    github_token: str,
) -> bool:
    """Download an asset to destination. Return False when the asset does not exist (404)."""
    validate_url(url, allow_local_override=allow_local_override)
    if url.startswith("file://"):
        local_path = _file_url_to_path(url)
        if not local_path.is_file():
            return False
        shutil.copyfile(local_path, destination)
        return True

    opener = _build_url_opener(allow_local_override=allow_local_override)
    req = urllib.request.Request(
        url, headers=_request_headers(url, github_token, "application/octet-stream")
    )
    try:
        with opener.open(req, timeout=DOWNLOAD_TIMEOUT_SECONDS) as resp:
            with destination.open("wb") as handle:
                shutil.copyfileobj(resp, handle)
        return True
    except urllib.error.HTTPError as exc:
        destination.unlink(missing_ok=True)
        if exc.code == HTTP_STATUS_NOT_FOUND:
            return False
        raise SetupError(f"HTTP {exc.code} downloading {url}") from exc
    except urllib.error.URLError as exc:
        destination.unlink(missing_ok=True)
        raise SetupError(f"failed to download {url}: {exc.reason}") from exc


def parse_compat_from_body(body: str) -> tuple[str, ...]:
    """Extract reviewed Cubism Editor versions from a GitHub release compatibility comment."""
    match = RE_COMPAT_COMMENT.search(body or "")
    if not match:
        return ()
    try:
        compat = json.loads(match.group(1))
    except json.JSONDecodeError:
        return ()
    if not isinstance(compat, dict):
        return ()
    ce = compat.get("cubismEditor")
    if not isinstance(ce, dict) or not isinstance(ce.get("versions"), list):
        return ()
    valid = [str(v) for v in ce["versions"] if RE_CUBISM_VERSION.fullmatch(str(v))]
    return tuple(sorted(set(valid), key=semver_tuple))


def _resolve_from_release_api(
    channel: str,
    explicit_version: str,
    release_api_base: str,
    download_base: str,
    *,
    allow_local_override: bool,
    github_token: str,
) -> ReleaseInfo | None:
    url = f"{release_api_base.rstrip('/')}/{channel}.json"
    try:
        doc = fetch_json(
            url, allow_local_override=allow_local_override, github_token=github_token
        )
    except SetupError:
        raise
    except Exception:
        return None

    if not isinstance(doc, dict) or doc.get("status") != "ready":
        return None
    rel = doc.get("release")
    if not isinstance(rel, dict):
        return None
    version = str(rel.get("version") or "").strip()
    if not RE_RELEASE_VERSION.fullmatch(version):
        return None
    if explicit_version and version != explicit_version:
        return None

    compat_versions: list[str] = []
    compat = rel.get("compatibility")
    if isinstance(compat, dict):
        ce = compat.get("cubismEditor")
        if isinstance(ce, dict) and isinstance(ce.get("versions"), list):
            compat_versions = [
                str(v) for v in ce["versions"] if RE_CUBISM_VERSION.fullmatch(str(v))
            ]

    wheel_name = wheel_filename_for_version(version)
    tag = f"v{version}"
    wheel_url = f"{download_base.rstrip('/')}/{tag}/{wheel_name}"
    sha_url = f"{wheel_url}{SHA256_SUFFIX}"

    assets = rel.get("assets")
    if isinstance(assets, list) and not allow_local_override:
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            aname = str(asset.get("name") or "")
            if aname.startswith(WHEEL_PREFIX) and aname.endswith(WHEEL_SUFFIX):
                aurl = str(asset.get("url") or "")
                checksum = asset.get("checksum")
                curl = str(checksum.get("url") or "") if isinstance(checksum, dict) else ""
                if aurl and curl:
                    wheel_name = aname
                    wheel_url = aurl
                    sha_url = curl
                break

    return ReleaseInfo(
        version=version,
        compat_versions=tuple(sorted(set(compat_versions), key=semver_tuple)),
        wheel_name=wheel_name,
        wheel_url=wheel_url,
        sha_url=sha_url,
        source="release API",
    )


def _resolve_from_github_api(
    channel: str,
    explicit_version: str,
    github_api_base: str,
    download_base: str,
    *,
    allow_local_override: bool,
    github_token: str,
    prefer_download_base: bool,
) -> ReleaseInfo | None:
    base = github_api_base.rstrip("/")
    candidate_urls: list[str]
    if explicit_version:
        candidate_urls = [f"{base}/tags/v{explicit_version}"]
    elif channel == "stable":
        candidate_urls = [f"{base}/latest", f"{base}?per_page={GITHUB_RELEASES_PER_PAGE}"]
    else:
        candidate_urls = [f"{base}?per_page={GITHUB_RELEASES_PER_PAGE}"]

    raw_payload: Any = None
    for url in candidate_urls:
        try:
            raw_payload = fetch_json(
                url,
                allow_local_override=allow_local_override,
                github_token=github_token,
                accept="application/vnd.github+json",
            )
            break
        except SetupError:
            raise
        except Exception:
            continue

    if raw_payload is None:
        return None

    items = [raw_payload] if isinstance(raw_payload, dict) else (
        raw_payload if isinstance(raw_payload, list) else []
    )

    selected: tuple[str, dict[str, Any]] | None = None
    for item in items:
        if not isinstance(item, dict) or item.get("draft") is True:
            continue
        tag = str(item.get("tag_name") or "")
        if not tag.startswith("v"):
            continue
        ver = tag[1:]
        if not RE_RELEASE_VERSION.fullmatch(ver):
            continue
        if explicit_version:
            if ver == explicit_version:
                selected = (ver, item)
                break
            continue
        is_pre = bool(item.get("prerelease"))
        if channel == "stable" and not is_pre and "-" not in ver:
            selected = (ver, item)
            break
        if channel == "beta" and is_pre and "-0.nightly." not in ver:
            selected = (ver, item)
            break

    if selected is None:
        return None

    ver, rel = selected
    compat_versions = parse_compat_from_body(str(rel.get("body") or ""))
    wheel_name = wheel_filename_for_version(ver)
    tag = f"v{ver}"
    wheel_url = f"{download_base.rstrip('/')}/{tag}/{wheel_name}"
    sha_url = f"{wheel_url}{SHA256_SUFFIX}"

    assets = rel.get("assets")
    if isinstance(assets, list):
        by_name = {
            str(a.get("name")): a
            for a in assets
            if isinstance(a, dict) and isinstance(a.get("name"), str)
        }
        matching_wheels = [
            name for name in by_name if name.startswith(WHEEL_PREFIX) and name.endswith(WHEEL_SUFFIX)
        ]
        if len(matching_wheels) == 1:
            wheel_name = matching_wheels[0]
            if not prefer_download_base:
                w_url = str(by_name[wheel_name].get("browser_download_url") or "")
                s_asset = by_name.get(f"{wheel_name}{SHA256_SUFFIX}")
                s_url = str(s_asset.get("browser_download_url") or "") if s_asset else ""
                if w_url:
                    wheel_url = w_url
                if s_url:
                    sha_url = s_url
            else:
                wheel_url = f"{download_base.rstrip('/')}/{tag}/{wheel_name}"
                sha_url = f"{wheel_url}{SHA256_SUFFIX}"

    return ReleaseInfo(
        version=ver,
        compat_versions=compat_versions,
        wheel_name=wheel_name,
        wheel_url=wheel_url,
        sha_url=sha_url,
        source="GitHub Releases API",
    )


def resolve_release(
    channel: str,
    explicit_version: str,
    *,
    repo: str,
    env: dict[str, str],
) -> ReleaseInfo:
    """Resolve release version, compatibility metadata, and wheel download URLs."""
    allow_local = has_local_url_override(env)
    github_token = env.get(ENV_GITHUB_TOKEN, "").strip()
    release_api_base = env.get(ENV_RELEASE_API_URL) or DEFAULT_RELEASE_API_BASE
    github_api_base = env.get(ENV_GITHUB_API_URL) or GITHUB_API_RELEASES_TEMPLATE.format(repo=repo)
    download_base = env.get(ENV_DOWNLOAD_BASE_URL) or GITHUB_DOWNLOAD_BASE_TEMPLATE.format(
        repo=repo
    )
    prefer_download_base = bool(env.get(ENV_DOWNLOAD_BASE_URL))

    info = _resolve_from_release_api(
        channel,
        explicit_version,
        release_api_base,
        download_base,
        allow_local_override=allow_local,
        github_token=github_token,
    )
    if info is not None:
        return info

    info = _resolve_from_github_api(
        channel,
        explicit_version,
        github_api_base,
        download_base,
        allow_local_override=allow_local,
        github_token=github_token,
        prefer_download_base=prefer_download_base,
    )
    if info is not None:
        return info

    if explicit_version:
        wheel_name = wheel_filename_for_version(explicit_version)
        wheel_url = f"{download_base.rstrip('/')}/v{explicit_version}/{wheel_name}"
        return ReleaseInfo(
            version=explicit_version,
            compat_versions=(),
            wheel_name=wheel_name,
            wheel_url=wheel_url,
            sha_url=f"{wheel_url}{SHA256_SUFFIX}",
            source="explicit version",
        )

    raise SetupError(
        f"unable to resolve release for channel '{channel}' from release API or GitHub Releases API"
    )


def verify_wheel_checksum(wheel_file: Path, sha_file: Path, expected_name: str) -> str:
    """Verify the downloaded wheel against its SHA-256 sidecar file."""
    if not wheel_file.is_file() or wheel_file.stat().st_size <= 0:
        raise SetupError(f"downloaded artifact is missing or empty: {expected_name}")
    if not sha_file.is_file() or sha_file.stat().st_size <= 0:
        raise SetupError(f"downloaded checksum sidecar is missing or empty: {expected_name}.sha256")

    first_line = sha_file.read_text(encoding="utf-8").strip().splitlines()
    if not first_line:
        raise SetupError(f"malformed SHA-256 sidecar for {expected_name}: file is empty")
    expected_hash = first_line[0].strip().split()[0].lower()
    if not RE_SHA256_HEX.fullmatch(expected_hash):
        raise SetupError(f"malformed SHA-256 sidecar for {expected_name}: {first_line[0]}")

    actual_hash = hashlib.sha256(wheel_file.read_bytes()).hexdigest().lower()
    if actual_hash != expected_hash:
        raise SetupError(
            f"SHA-256 mismatch for {expected_name}: expected {expected_hash}, got {actual_hash}"
        )
    return actual_hash


def verify_wheel_archive(wheel_file: Path) -> None:
    """Verify that the wheel is a readable archive containing the turboism package."""
    try:
        with zipfile.ZipFile(wheel_file, "r") as zf:
            names = zf.namelist()
    except zipfile.BadZipFile as exc:
        raise SetupError(f"corrupted wheel archive {wheel_file.name}: {exc}") from exc

    if not any(name.startswith(WHEEL_REQUIRED_PACKAGE_PREFIX) for name in names):
        raise SetupError(
            f"wheel archive {wheel_file.name} does not contain the '{WHEEL_REQUIRED_PACKAGE_PREFIX}' package"
        )


def read_current_metadata(project_root: Path) -> CurrentMetadata:
    """Read current plugin metadata so repeated setup executions remain idempotent."""
    manifest_path = project_root / MANIFEST_FILE
    manifest_exists = manifest_path.is_file()
    data: dict[str, Any] = {}
    if manifest_exists:
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SetupError(f"unreadable {MANIFEST_FILE}: {exc}") from exc

    raw_entry = str(data.get("entry") or f"{DEFAULT_MODULE}:{DEFAULT_CLASS_NAME}")
    if ":" in raw_entry:
        mod_part, cls_part = raw_entry.split(":", 1)
    else:
        mod_part, cls_part = raw_entry, DEFAULT_CLASS_NAME

    authors = data.get("authors")
    cur_author = DEFAULT_AUTHOR
    if isinstance(authors, list) and authors:
        first_author = authors[0]
        if isinstance(first_author, dict) and isinstance(first_author.get("name"), str):
            cur_author = first_author["name"]
        elif isinstance(first_author, str) and first_author.strip():
            cur_author = first_author.strip()

    env_cfg = data.get("environment")
    cur_requires_cubism = True
    cur_ui = DEFAULT_UI_WITH_CUBISM
    if isinstance(env_cfg, dict):
        if isinstance(env_cfg.get("requiresCubism"), bool):
            cur_requires_cubism = env_cfg["requiresCubism"]
        if isinstance(env_cfg.get("ui"), str) and env_cfg["ui"].strip():
            cur_ui = env_cfg["ui"].strip()
        else:
            cur_ui = DEFAULT_UI_WITH_CUBISM if cur_requires_cubism else DEFAULT_UI_WITHOUT_CUBISM

    py_cfg = data.get("python")
    cur_requires_python = DEFAULT_REQUIRES_PYTHON
    cur_vendor_dir = DEFAULT_VENDOR_DIR
    if isinstance(py_cfg, dict):
        if isinstance(py_cfg.get("requiresPython"), str) and py_cfg["requiresPython"].strip():
            cur_requires_python = py_cfg["requiresPython"].strip()
        if isinstance(py_cfg.get("vendorDir"), str) and py_cfg["vendorDir"].strip():
            cur_vendor_dir = py_cfg["vendorDir"].strip()

    cur_cubism_versions: tuple[str, ...] = ()
    sidecar_path = project_root / CUBISM_SIDECAR_FILE
    if sidecar_path.is_file():
        try:
            sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
            if isinstance(sidecar, dict) and isinstance(sidecar.get("supportedVersions"), list):
                valid = [
                    str(v)
                    for v in sidecar["supportedVersions"]
                    if RE_CUBISM_VERSION.fullmatch(str(v))
                ]
                cur_cubism_versions = tuple(sorted(set(valid), key=semver_tuple))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            cur_cubism_versions = ()

    raw_schema = data.get("schemaVersion")
    schema_version = raw_schema if isinstance(raw_schema, int) and not isinstance(raw_schema, bool) else 0

    return CurrentMetadata(
        manifest_exists=manifest_exists,
        schema_version=schema_version,
        plugin_id=str(data.get("id") or DEFAULT_PLUGIN_ID),
        name=str(data.get("name") or DEFAULT_PLUGIN_NAME),
        description=str(data.get("description") or DEFAULT_DESCRIPTION),
        module_path=mod_part.strip() or DEFAULT_MODULE,
        class_name=cls_part.strip() or DEFAULT_CLASS_NAME,
        author=cur_author,
        license_name=str(data.get("license") or DEFAULT_LICENSE),
        requires_cubism=cur_requires_cubism,
        ui=cur_ui,
        requires_python=cur_requires_python,
        vendor_dir=cur_vendor_dir,
        category=str(data.get("category") or DEFAULT_CATEGORY),
        turboism_api=str(data.get("turboismApi") or DEFAULT_TURBOISM_API),
        cubism_versions=cur_cubism_versions,
    )


def _prompt_value(label: str, default: str, *, non_interactive: bool) -> str:
    if non_interactive:
        return default
    try:
        entered = input(f"{label} [{default}]: ").strip()
    except EOFError:
        return default
    return entered or default


def _normalize_module_arg(module_arg: str) -> str:
    cleaned = module_arg.strip().replace("\\", "/")
    if cleaned and not cleaned.endswith(".py"):
        cleaned += ".py"
    return cleaned


def _resolve_venv_python(venv_dir: Path) -> Path:
    candidates = (
        [venv_dir / "Scripts" / "python.exe", venv_dir / "bin" / "python"]
        if os.name == "nt"
        else [venv_dir / "bin" / "python", venv_dir / "Scripts" / "python.exe"]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise SetupError(f"virtual environment Python interpreter not found in {venv_dir}")


def _install_wheel_into_venv(project_root: Path, wheel_path: Path) -> tuple[Path, Path]:
    venv_dir = project_root / VENV_DIR_NAME
    if not venv_dir.exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)

    venv_python = _resolve_venv_python(venv_dir)
    subprocess.run(
        [
            str(venv_python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-deps",
            "--force-reinstall",
            str(wheel_path),
        ],
        check=True,
    )

    try:
        cli_path = build_script.resolve_plugin_cli(project_root)
    except SystemExit as exc:
        raise SetupError(
            "installed turboism_sdk wheel does not include the turboism-plugin CLI "
            "(this release predates CLI bundling); upgrade to a newer Turboism release "
            "or pass --wheel <path-to-wheel>."
        ) from exc

    return venv_python, cli_path


def _write_cubism_sidecar(project_root: Path, plugin_id: str, versions: list[str]) -> None:
    sidecar_doc = {
        "format": CUBISM_SIDECAR_FORMAT,
        "plugin": plugin_id,
        "supportedVersions": versions,
        "fullFeatureVersions": versions,
    }
    sidecar_path = project_root / CUBISM_SIDECAR_FILE
    sidecar_path.write_text(
        json.dumps(sidecar_doc, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _update_manifest_api(project_root: Path, target_api: str) -> None:
    manifest_path = project_root / MANIFEST_FILE
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if data.get("turboismApi") == target_api:
        return
    data["turboismApi"] = target_api
    manifest_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def build_parser() -> argparse.ArgumentParser:
    """Construct the setup CLI argument parser shared by setup.sh and setup.ps1."""
    parser = argparse.ArgumentParser(
        prog="setup",
        description="Set up .venv, install turboism_sdk, and configure plugin metadata.",
    )
    parser.add_argument("--project-root", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--channel", default="", help="Release channel to resolve (beta or stable)")
    parser.add_argument("--version", default="", help="Explicit Turboism release version")
    parser.add_argument("--wheel", default="", help="Path to a local turboism_sdk wheel file")
    parser.add_argument("--repo", default="", help="GitHub repository slug (default: turboism/Turboism)")
    parser.add_argument("--id", dest="plugin_id", default="", help="Reverse-domain plugin ID")
    parser.add_argument("--name", dest="plugin_name", default="", help="Human-readable plugin name")
    parser.add_argument("--module", default="", help="Entry Python module path (e.g. main.py)")
    parser.add_argument("--class-name", default="", help="Entry plugin class name")
    parser.add_argument("--author", default="", help="Plugin author name")
    parser.add_argument(
        "--requires-cubism",
        default="",
        help="Set environment.requiresCubism in plugin.json (true or false)",
    )
    parser.add_argument(
        "--cubism-versions",
        default="",
        help="Comma-separated supported Cubism Editor versions",
    )
    parser.add_argument(
        "-y",
        "--yes",
        "--non-interactive",
        dest="non_interactive",
        action="store_true",
        help="Run without interactive prompts, using flags or existing defaults",
    )
    return parser


def run_setup(argv: Sequence[str] | None = None, *, env: dict[str, str] | None = None) -> int:
    """Execute the end-to-end template setup workflow."""
    effective_env = os.environ.copy() if env is None else dict(env)
    args = build_parser().parse_args(argv)
    project_root = (
        args.project_root.resolve()
        if args.project_root is not None
        else Path(__file__).resolve().parent.parent
    )

    non_interactive = bool(
        args.non_interactive
        or effective_env.get(ENV_CI) == "true"
        or not sys.stdin.isatty()
    )
    repo = args.repo.strip() or effective_env.get(ENV_TURBOISM_REPO, "").strip() or DEFAULT_REPO

    current = read_current_metadata(project_root)

    wheel_arg = args.wheel.strip()
    channel = args.channel.strip()
    explicit_version = args.version.strip().lstrip("v")

    if not wheel_arg:
        if not explicit_version and not channel:
            if not non_interactive:
                choice = _prompt_value(
                    "Release channel (beta/stable) or explicit version",
                    DEFAULT_CHANNEL,
                    non_interactive=False,
                )
                if choice in VALID_CHANNELS:
                    channel = choice
                else:
                    explicit_version = choice.lstrip("v")
            else:
                channel = DEFAULT_CHANNEL

        if explicit_version:
            if not RE_RELEASE_VERSION.fullmatch(explicit_version):
                raise SetupError(f"invalid version format: {explicit_version}")
            if not channel:
                channel = "beta" if "-" in explicit_version else "stable"
        elif channel not in VALID_CHANNELS:
            raise SetupError(f"unsupported channel: {channel} (expected beta or stable)")

    resolved_version: str | None = None
    resolved_compat: tuple[str, ...] = ()

    with tempfile.TemporaryDirectory(prefix="turboism-py-setup-") as tmp_str:
        tmp_dir = Path(tmp_str)
        if wheel_arg:
            wheel_path = Path(wheel_arg).expanduser().resolve()
            if not wheel_path.is_file():
                raise SetupError(f"wheel file not found: {wheel_arg}")
            verify_wheel_archive(wheel_path)
            print(f"Using local wheel {wheel_path.name}.")
        else:
            label = explicit_version if explicit_version else f"channel={channel}"
            print(f"Resolving Turboism release ({label})...")
            release_info = resolve_release(
                channel, explicit_version, repo=repo, env=effective_env
            )
            resolved_version = release_info.version
            resolved_compat = release_info.compat_versions
            print(f"Resolved version {resolved_version} via {release_info.source}.")

            allow_local = has_local_url_override(effective_env)
            github_token = effective_env.get(ENV_GITHUB_TOKEN, "").strip()
            wheel_path = tmp_dir / release_info.wheel_name
            sha_path = tmp_dir / f"{release_info.wheel_name}{SHA256_SUFFIX}"

            print(f"Downloading {release_info.wheel_name}...")
            found_wheel = download_asset(
                release_info.wheel_url,
                wheel_path,
                allow_local_override=allow_local,
                github_token=github_token,
            )
            if not found_wheel:
                raise SetupError(
                    f"release v{resolved_version} does not include {release_info.wheel_name} "
                    "(this release predates standalone Python SDK wheel distribution); "
                    "use --channel beta or --version <release with Python SDK wheel>."
                )

            print(f"Downloading {release_info.wheel_name}{SHA256_SUFFIX}...")
            found_sha = download_asset(
                release_info.sha_url,
                sha_path,
                allow_local_override=allow_local,
                github_token=github_token,
            )
            if not found_sha:
                raise SetupError(
                    f"release v{resolved_version} is missing checksum sidecar "
                    f"{release_info.wheel_name}{SHA256_SUFFIX}"
                )

            verify_wheel_checksum(wheel_path, sha_path, release_info.wheel_name)
            verify_wheel_archive(wheel_path)
            print(f"Verified SHA-256 checksum for {release_info.wheel_name}.")

        venv_python, cli_path = _install_wheel_into_venv(project_root, wheel_path)

    plugin_id = args.plugin_id.strip() or _prompt_value(
        "Plugin ID (reverse-domain)", current.plugin_id, non_interactive=non_interactive
    )
    plugin_name = args.plugin_name.strip() or _prompt_value(
        "Plugin display name", current.name, non_interactive=non_interactive
    )
    module_input = args.module.strip() or _prompt_value(
        "Entry module path", current.module_path, non_interactive=non_interactive
    )
    module_path = _normalize_module_arg(module_input)
    class_name = args.class_name.strip() or _prompt_value(
        "Entry plugin class name", current.class_name, non_interactive=non_interactive
    )
    author = args.author.strip() or _prompt_value(
        "Author name", current.author, non_interactive=non_interactive
    )

    if args.requires_cubism.strip():
        requires_cubism = parse_bool_flag(args.requires_cubism, "--requires-cubism")
    else:
        default_rc = "true" if current.requires_cubism else "false"
        raw_rc = _prompt_value(
            "Requires Cubism Editor (true/false)", default_rc, non_interactive=non_interactive
        )
        requires_cubism = parse_bool_flag(raw_rc, "--requires-cubism")

    if args.cubism_versions.strip():
        raw_versions = args.cubism_versions.split(",")
    elif resolved_compat:
        raw_versions = list(resolved_compat)
    elif current.cubism_versions:
        raw_versions = list(current.cubism_versions)
    else:
        raw_versions = list(DEFAULT_REVIEWED_CUBISM_VERSIONS)
    cubism_versions = sort_cubism_versions(raw_versions)
    cubism_versions_csv = ",".join(cubism_versions)

    target_api = merge_turboism_api(current.turboism_api, resolved_version)

    identity_changed = (
        plugin_id != current.plugin_id
        or plugin_name != current.name
        or module_path != current.module_path
        or class_name != current.class_name
        or author != current.author
        or requires_cubism != current.requires_cubism
    )
    needs_scaffold = (
        identity_changed
        or not current.manifest_exists
        or current.schema_version < MIN_SCHEMA_VERSION
        or not (project_root / module_path).is_file()
        or not (project_root / UNIT_TEST_REL_PATH).is_file()
    )

    if needs_scaffold:
        target_ui = (
            (DEFAULT_UI_WITH_CUBISM if requires_cubism else DEFAULT_UI_WITHOUT_CUBISM)
            if requires_cubism != current.requires_cubism
            else current.ui
        )
        init_cmd = [
            str(cli_path),
            "init",
            "--dir",
            str(project_root),
            "--id",
            plugin_id,
            "--name",
            plugin_name,
            "--description",
            current.description,
            "--module",
            module_path,
            "--class-name",
            class_name,
            "--author",
            author,
            "--license",
            current.license_name,
            "--requires-cubism",
            "true" if requires_cubism else "false",
            "--ui",
            target_ui,
            "--requires-python",
            current.requires_python,
            "--vendor-dir",
            current.vendor_dir,
            "--turboism-api",
            target_api,
            "--category",
            current.category,
            "--cubism-versions",
            cubism_versions_csv,
            "--full-feature-versions",
            cubism_versions_csv,
            "--non-interactive",
        ]
        result = subprocess.run(init_cmd, cwd=project_root, check=False)
        if result.returncode != 0:
            raise SetupError(f"turboism-plugin init failed with exit code {result.returncode}")
    else:
        _update_manifest_api(project_root, target_api)
        _write_cubism_sidecar(project_root, plugin_id, cubism_versions)
        build_script.ensure_safe_vendor_dir(project_root)

    print("Configured Python plugin:")
    print(f"  ID:              {plugin_id}")
    print(f"  Name:            {plugin_name}")
    print(f"  Entry:           {module_path}:{class_name}")
    print(f"  Author:          {author}")
    print(f"  Requires Cubism: {'true' if requires_cubism else 'false'}")
    if resolved_version:
        print(f"  SDK Version:     {resolved_version}")
    print(f"  Cubism Versions: {cubism_versions_csv}")
    print(f"Select {venv_python} as your editor interpreter for Pylance/PyCharm completion.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for scripts/_setup_impl.py."""
    try:
        return run_setup(argv)
    except SetupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        print(f"error: command failed with exit code {exc.returncode}: {exc.cmd}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
