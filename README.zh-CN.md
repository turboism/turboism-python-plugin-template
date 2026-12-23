# Turboism Python 插件模板

[English](README.md) / [简体中文](README.zh-CN.md)

仅使用 Python 3.10+ 即可构建、类型检查并打包完整生命周期的 Turboism Python 插件，无需拉取 Turboism 主仓库源码或安装 Gradle。

如需开发 Java 插件，请使用 [`turboism/turboism-plugin-template`](https://github.com/turboism/turboism-plugin-template)。

## 环境要求

- **Python 3.10+**（Linux/macOS 使用 `python3`，Windows 使用 `python`）

## 快速开始

### 1. 创建插件仓库

在 [`turboism/turboism-python-plugin-template`](https://github.com/turboism/turboism-python-plugin-template) 页面点击 **Use this template**，或直接克隆：

```bash
git clone https://github.com/turboism/turboism-python-plugin-template.git my-python-plugin
cd my-python-plugin
```

### 2. 初始化 `.venv` 并安装 `turboism_sdk` wheel

运行初始化脚本，从 GitHub Releases 下载对应的 `turboism_sdk` wheel、校验 SHA-256、创建 `.venv` 并安装类型提示 stub（支持 Pylance / PyCharm 补全）：

```bash
# Linux / macOS（默认通道：beta）
./scripts/setup.sh --channel beta

# Windows (PowerShell)
.\scripts\setup.ps1 -Channel beta
```

如需指定版本或使用离线 wheel 文件：

```bash
./scripts/setup.sh --version 0.70.18-beta.1
./scripts/setup.sh --wheel /path/to/turboism_sdk-0.70.18b1-py3-none-any.whl
```

在编辑器中选择 `.venv/bin/python`（Linux/macOS）或 `.venv\Scripts\python.exe`（Windows）作为 Python 解释器。

### 3. 修改插件信息与纯 Python 依赖（可选）

编辑 `plugin.json`，填写你的插件 `id`、`name`、`version`、`authors` 与 `permissions`。

如需打包纯 Python 依赖，在 `requirements.txt` 中声明包名，并在 `plugin.json` 中保留 `"python": { "requiresPython": ">=3.10", "vendorDir": "vendor" }`：

- `scripts/build.py` 会将纯 Python 依赖离线打包到 `vendor/`。
- 声明了 `vendorDir` 的插件会自动在隔离的伴随 CPython 进程中运行，`PYTHONPATH` 按 SDK 目录与 `vendor/` 的顺序设置，避免与其他插件发生版本冲突。
- 原生 C 扩展 wheel（例如 `numpy`）不适用于跨平台 `vendor/` 打包，请使用宿主解释器的可选科学计算环境。

### 4. 构建可安装的插件 ZIP

```bash
# Linux / macOS
.venv/bin/python scripts/build.py

# Windows (PowerShell)
.\.venv\Scripts\python.exe scripts\build.py
```

校验通过的插件压缩包会输出到 `dist/<id>-<version>.zip`。

### 5. 在 Live2D Cubism Editor 中安装

1. 打开 **Turboism → 插件管理… → 安装插件…**。
2. 选择 `dist/` 下生成的 `.zip` 文件。
3. 确认本地插件安装提示。启用 `"hotReload": true` 且热重载协调器处于活跃状态时，插件会立即生效。
