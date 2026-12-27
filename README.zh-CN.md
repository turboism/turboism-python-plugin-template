# Turboism Python 插件模板

[English](README.md) / [简体中文](README.zh-CN.md)

仅使用 Python 3.10+ 与 `turboism-sdk` 内置的官方 `turboism-plugin` CLI，即可初始化、类型检查、单元测试、预检并确定性打包完整生命周期的 Turboism Python 插件，无需拉取 Turboism 主仓库源码或安装 Gradle。

如需开发 Java 插件，请使用 [`turboism/turboism-plugin-template`](https://github.com/turboism/turboism-plugin-template)。

## 环境要求

- **Python 3.10+**（Linux/macOS 使用 `python3`，Windows 使用 `python`）
- `bash`（Linux/macOS/Git Bash）或 PowerShell 5.1+ / PowerShell 7（Windows）

## 快速开始

### 1. 创建插件仓库

在 [`turboism/turboism-python-plugin-template`](https://github.com/turboism/turboism-python-plugin-template) 页面点击 **Use this template**，或直接克隆：

```bash
git clone https://github.com/turboism/turboism-python-plugin-template.git my-python-plugin
cd my-python-plugin
```

### 2. 初始化 `.venv`、安装 `turboism_sdk` 并配置插件元数据

运行初始化脚本，脚本会优先从 `https://api.turboism.dev/v1/releases/<channel>.json` 解析最新版本与兼容 Cubism 版本列表（不可用时回退 GitHub Releases API），校验 `turboism_sdk` wheel 的 `.sha256` 摘要并安装到 `.venv`，随后委托 `turboism-plugin init` 重命名插件元数据并更新 `cubism-versions.json`：

```bash
# Linux / macOS 交互式初始化（默认通道：beta）
./scripts/setup.sh --channel beta

# Linux / macOS 非交互式初始化并重命名插件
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
# Windows (PowerShell) 交互式初始化
.\scripts\setup.ps1 -Channel beta

# Windows (PowerShell) 非交互式初始化并重命名插件
.\scripts\setup.ps1 -Channel beta `
  -Id com.example.my-plugin `
  -Name "My Plugin" `
  -Module main.py `
  -ClassName MyPlugin `
  -Author "Your Name" `
  -RequiresCubism true `
  -NonInteractive
```

常用参数说明：

- `--version <ver>` / `-Version <ver>`：指定目标 Turboism 发布版本（例如 `0.70.19-beta.1`）。
- `--wheel <path>` / `-Wheel <path>`：使用本地离线 `turboism_sdk-*.whl` 文件安装。
- `--cubism-versions <v1,v2,...>` / `-CubismVersions <v1,v2,...>`：覆盖写入 `cubism-versions.json` 的兼容 Cubism Editor 版本列表。
- `-y`、`--yes`、`--non-interactive`：跳过交互提示，使用参数或当前 `plugin.json` 中的已有值作为默认值。重复运行且未修改插件身份参数时，脚本会保留你的业务代码，仅刷新 `.venv` 与 `cubism-versions.json`。

在编辑器中选择 `.venv/bin/python`（Linux/macOS）或 `.venv\Scripts\python.exe`（Windows）作为 Python 解释器。仓库已预置 `pyrightconfig.json` 与 `pyproject.toml`，开箱支持 Pyright/Pylance 补全与 `mypy` 静态检查。

### 3. 类型检查、单元测试与清单校验

```bash
# 静态类型检查（如 .venv 未安装 mypy，请先安装一次）
.venv/bin/python -m pip install mypy
.venv/bin/python -m mypy --config-file pyproject.toml main.py tests/test_plugin.py

# 运行插件生命周期单元测试
.venv/bin/python -m unittest discover -s tests -v

# 使用 turboism-plugin CLI 预检插件目录
.venv/bin/turboism-plugin validate .
```

在 Windows PowerShell 中，将 `.venv/bin/python` 替换为 `.\.venv\Scripts\python.exe`，将 `.venv/bin/turboism-plugin` 替换为 `.\.venv\Scripts\turboism-plugin.exe`。

### 4. 构建确定性插件 ZIP 与 `.sha256` 校验文件

`scripts/build.py` 是薄封装入口，内部委托 `.venv` 中的 `turboism-plugin validate` 与 `turboism-plugin package` 执行清单校验、纯 Python 依赖 vendoring、确定性 ZIP 打包及 `.sha256` 侧车文件生成：

```bash
# Linux / macOS
.venv/bin/python scripts/build.py

# Windows (PowerShell)
.\.venv\Scripts\python.exe scripts\build.py
```

传入 `--skip-vendor` 可跳过 `pip install` 直接打包现有目录；也可直接运行 `turboism-plugin package .`。

构建产物输出至：

- `dist/<id>-<version>.zip`（固定时间戳、规范化 POSIX 权限与排序条目，重复构建字节一致）
- `dist/<id>-<version>.zip.sha256`

### 5. 纯 Python 依赖与 `cubism-versions.json`

- 如需打包纯 Python 运行时依赖，在 `requirements.txt` 中声明包名，并在 `plugin.json` 中保留 `"python": { "requiresPython": ">=3.10", "vendorDir": "vendor" }`。
- 声明了 `vendorDir` 的插件会在隔离的伴随 CPython 进程中运行，`PYTHONPATH` 按 SDK 目录与 `vendor/` 的顺序设置，避免与其他插件发生版本冲突。
- 原生 C 扩展 wheel（例如 `numpy`）不适用于跨平台 `vendor/` 打包。
- 当 `plugin.json` 声明 `"environment": { "requiresCubism": true }` 时，请保持 `cubism-versions.json` 与插件兼容的 Cubism Editor 版本列表一致。

### 6. 在 Live2D Cubism Editor 中安装

1. 打开 **Turboism → 插件管理… → 安装插件…**。
2. 选择 `dist/` 下生成的 `.zip` 文件。
3. 确认本地插件安装提示。启用 `"lifecycle": { "hotReload": true }` 且热重载协调器处于活跃状态时，插件会立即生效。
