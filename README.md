# Turboism Python Plugin Template

[English](README.md) / [简体中文](README.zh-CN.md)

Build, type-check, and package a full-lifecycle Turboism Python plugin using only Python 3.10+ — no Turboism source checkout or Gradle installation required.

For Java plugins, use [`turboism/turboism-plugin-template`](https://github.com/turboism/turboism-plugin-template) instead.

## Prerequisites

- **Python 3.10+** (`python3` on Linux/macOS, `python` on Windows)

## Quick Start

### 1. Create your repository

Click **Use this template** on [`turboism/turboism-python-plugin-template`](https://github.com/turboism/turboism-python-plugin-template), or clone it directly:

```bash
git clone https://github.com/turboism/turboism-python-plugin-template.git my-python-plugin
cd my-python-plugin
```

### 2. Set up `.venv` and install the released `turboism_sdk` wheel

Run the setup script to download the matching `turboism_sdk` wheel from GitHub Releases, verify its SHA-256 checksum, create `.venv`, and install the typed SDK stubs for Pylance / PyCharm completion:

```bash
# Linux / macOS (default channel: beta)
./scripts/setup.sh --channel beta

# Windows (PowerShell)
.\scripts\setup.ps1 -Channel beta
```

To target a specific release or an offline wheel file:

```bash
./scripts/setup.sh --version 0.70.18-beta.1
./scripts/setup.sh --wheel /path/to/turboism_sdk-0.70.18b1-py3-none-any.whl
```

Select `.venv/bin/python` (Linux/macOS) or `.venv\Scripts\python.exe` (Windows) as your editor's Python interpreter.

### 3. Customize plugin identity and pure-Python dependencies

Edit `plugin.json` to set your plugin `id`, `name`, `version`, `authors`, and `permissions`.

To bundle pure-Python dependencies, add packages to `requirements.txt` and keep `"python": { "requiresPython": ">=3.10", "vendorDir": "vendor" }` in `plugin.json`:

- Pure-Python packages are bundled offline into `vendor/` by `scripts/build.py`.
- Plugins that declare `vendorDir` automatically run in an isolated companion CPython worker process with `PYTHONPATH` set to the materialized SDK directory followed by `vendor/`, preventing version conflicts with other plugins.
- Native C-extension wheels (such as `numpy`) are out of scope for cross-platform `vendor/` bundles; use the host interpreter's optional scientific environment instead.

### 4. Build the installable plugin ZIP

```bash
# Linux / macOS
.venv/bin/python scripts/build.py

# Windows (PowerShell)
.\.venv\Scripts\python.exe scripts\build.py
```

The validated plugin archive is written to `dist/<id>-<version>.zip`.

### 5. Install in Live2D Cubism Editor

1. Open **Turboism → Manage Plugins… → Install plugin…**.
2. Choose the generated `.zip` file under `dist/`.
3. Confirm the local plugin prompt. Plugins with `"hotReload": true` apply immediately when the hot-reload coordinator is active.
