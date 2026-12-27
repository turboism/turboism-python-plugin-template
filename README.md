# Turboism Python Plugin Template

[English](README.md) / [简体中文](README.zh-CN.md)

Build, type-check, test, validate, and package a full-lifecycle Turboism Python plugin using only Python 3.10+ and the official `turboism-plugin` CLI bundled in `turboism-sdk`. No Turboism source checkout or Gradle installation is required.

For Java plugins, use [`turboism/turboism-plugin-template`](https://github.com/turboism/turboism-plugin-template).

## Prerequisites

- **Python 3.10+** (`python3` on Linux/macOS, `python` on Windows)
- `bash` (Linux/macOS/Git Bash) or PowerShell 5.1+ / PowerShell 7 (Windows)

## Quick Start

### 1. Create your repository

Click **Use this template** on [`turboism/turboism-python-plugin-template`](https://github.com/turboism/turboism-python-plugin-template), or clone it directly:

```bash
git clone https://github.com/turboism/turboism-python-plugin-template.git my-python-plugin
cd my-python-plugin
```

### 2. Initialize `.venv`, install `turboism_sdk`, and configure plugin identity

Run the setup script to resolve the latest release from `https://api.turboism.dev/v1/releases/<channel>.json` (falling back to the GitHub Releases API), verify the `turboism_sdk` wheel against its `.sha256` sidecar, install it into `.venv`, delegate project scaffolding to `turboism-plugin init`, and write `cubism-versions.json`:

```bash
# Interactive setup on Linux / macOS (default channel: beta)
./scripts/setup.sh --channel beta

# Non-interactive setup with custom plugin identity on Linux / macOS
./scripts/setup.sh --channel beta \
  --id com.example.my-plugin \
  --name "My Plugin" \
  --module main.py \
  --class-name MyPlugin \
  --author "Your Name" \
  --requires-cubism true \
  --non-interactive
```

```powershell
# Interactive setup on Windows (PowerShell)
.\scripts\setup.ps1 -Channel beta

# Non-interactive setup with custom plugin identity on Windows (PowerShell)
.\scripts\setup.ps1 -Channel beta `
  -Id com.example.my-plugin `
  -Name "My Plugin" `
  -Module main.py `
  -ClassName MyPlugin `
  -Author "Your Name" `
  -RequiresCubism true `
  -NonInteractive
```

Additional setup options:

- `--version <ver>` / `-Version <ver>`: pin a specific Turboism release (for example `0.70.19-beta.1`).
- `--wheel <path>` / `-Wheel <path>`: install from a local `turboism_sdk-*.whl` file without network access.
- `--cubism-versions <v1,v2,...>` / `-CubismVersions <v1,v2,...>`: override the Cubism Editor versions written to `cubism-versions.json`.
- `-y`, `--yes`, `--non-interactive`: skip prompts and reuse existing values from `plugin.json` as defaults. Re-running setup without changing identity flags upgrades `.venv` and refreshes `cubism-versions.json` while preserving your custom plugin code.

Select `.venv/bin/python` (Linux/macOS) or `.venv\Scripts\python.exe` (Windows) as your editor interpreter. `pyrightconfig.json` and `pyproject.toml` are preconfigured for Pyright/Pylance and `mypy`.

### 3. Type-check, test, and validate

```bash
# Static type checking (install mypy into .venv once if needed)
.venv/bin/python -m pip install mypy
.venv/bin/python -m mypy --config-file pyproject.toml main.py tests/test_plugin.py

# Plugin lifecycle unit tests
.venv/bin/python -m unittest discover -s tests -v

# Manifest and archive preflight validation
.venv/bin/turboism-plugin validate .
```

On Windows PowerShell, replace `.venv/bin/python` with `.\.venv\Scripts\python.exe` and `.venv/bin/turboism-plugin` with `.\.venv\Scripts\turboism-plugin.exe`.

### 4. Package the deterministic plugin ZIP and `.sha256` sidecar

`scripts/build.py` delegates validation, pure-Python dependency vendoring, deterministic ZIP creation, and `.sha256` sidecar generation to `.venv`'s `turboism-plugin validate` and `turboism-plugin package`:

```bash
# Linux / macOS
.venv/bin/python scripts/build.py

# Windows (PowerShell)
.\.venv\Scripts\python.exe scripts\build.py
```

Pass `--skip-vendor` to package existing files without running `pip install` into `vendor/`. You can also invoke `turboism-plugin package .` directly.

Outputs are written to:

- `dist/<id>-<version>.zip` (deterministic timestamps, normalized POSIX permissions, sorted entries)
- `dist/<id>-<version>.zip.sha256`

### 5. Pure-Python dependencies and `cubism-versions.json`

- Declare pure-Python runtime dependencies in `requirements.txt` and keep `"python": { "requiresPython": ">=3.10", "vendorDir": "vendor" }` in `plugin.json`.
- Plugins that declare `vendorDir` run in an isolated companion CPython worker process with `PYTHONPATH` ordered as the SDK directory followed by `vendor/`.
- Native C-extension wheels (such as `numpy`) are out of scope for cross-platform `vendor/` bundles.
- Keep `cubism-versions.json` aligned with the Cubism Editor versions your plugin supports when `"environment": { "requiresCubism": true }` is declared in `plugin.json`.

### 6. Install in Live2D Cubism Editor

1. Open **Turboism → Manage Plugins… → Install plugin…**.
2. Select the generated `.zip` file under `dist/`.
3. Confirm the local plugin prompt. Plugins with `"lifecycle": { "hotReload": true }` apply immediately when the hot-reload coordinator is active.
