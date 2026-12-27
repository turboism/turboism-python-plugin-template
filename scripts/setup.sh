#!/usr/bin/env bash
# Set up .venv, install the verified turboism_sdk wheel, and configure plugin metadata
# via turboism-plugin init.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${PYTHON:-}"
FORWARD_ARGS=()

usage() {
  cat <<'EOF'
Usage: ./scripts/setup.sh [options]

Options:
  --channel <beta|stable>       Release channel to resolve (default: beta)
  --version <version>           Explicit Turboism release version (e.g. 0.70.19-beta.1)
  --wheel <local-whl>           Install from a local turboism_sdk wheel without network access
  --python <bin>                Python 3.10+ interpreter to create .venv
  --id <plugin-id>              Reverse-domain plugin ID (e.g. com.example.my-plugin)
  --name <display-name>         Human-readable plugin name (e.g. "My Python Plugin")
  --module <entry-module>       Entry Python module path (e.g. main.py)
  --class-name <ClassName>      Entry plugin class name (e.g. StarterPlugin)
  --author <author-name>        Plugin author name (e.g. "Your Name")
  --requires-cubism <bool>      Set environment.requiresCubism in plugin.json (true or false)
  --cubism-versions <v1,v2,...> Comma-separated supported Cubism Editor versions
  -y, --yes, --non-interactive  Run without interactive prompts, using flags or existing defaults
  -h, --help                    Show this help message
EOF
}

die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --python)
      [[ $# -ge 2 ]] || die "--python requires a value"
      PYTHON_BIN="$2"
      shift 2
      ;;
    --python=*)
      PYTHON_BIN="${1#*=}"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --channel|--version|--wheel|--repo|--id|--name|--module|--class-name|--author|--requires-cubism|--cubism-versions)
      [[ $# -ge 2 ]] || die "$1 requires a value"
      FORWARD_ARGS+=("$1" "$2")
      shift 2
      ;;
    --channel=*|--version=*|--wheel=*|--repo=*|--id=*|--name=*|--module=*|--class-name=*|--author=*|--requires-cubism=*|--cubism-versions=*)
      FORWARD_ARGS+=("$1")
      shift
      ;;
    -y|--yes|--non-interactive)
      FORWARD_ARGS+=("$1")
      shift
      ;;
    *)
      die "unknown option: $1 (run with --help for usage)"
      ;;
  esac
done

check_python() {
  local candidate="$1"
  command -v "$candidate" >/dev/null 2>&1 || return 1
  "$candidate" -c 'import sys; assert sys.version_info >= (3, 10)' >/dev/null 2>&1
}

if [[ -n "$PYTHON_BIN" ]]; then
  if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    die "Python 3.10+ interpreter not found: $PYTHON_BIN"
  fi
  "$PYTHON_BIN" -c 'import sys; assert sys.version_info >= (3, 10), f"Python 3.10+ required, found {sys.version}"'
else
  if check_python python3; then
    PYTHON_BIN="python3"
  elif check_python python; then
    PYTHON_BIN="python"
  else
    die "Python 3.10+ interpreter not found (checked python3 and python)"
  fi
fi

IMPL_SCRIPT="$SCRIPT_DIR/_setup_impl.py"
if command -v cygpath >/dev/null 2>&1; then
  case "$(uname -s 2>/dev/null || true)" in
    MINGW*|MSYS*|CYGWIN*)
      IMPL_SCRIPT="$(cygpath -w "$IMPL_SCRIPT")"
      ;;
  esac
fi

exec "$PYTHON_BIN" "$IMPL_SCRIPT" "${FORWARD_ARGS[@]}"
