# Shared by the scripts in this folder. Sourced, not run.
set -eu
cd "$(dirname "$0")/.."
ROOT=$PWD
[ -f .env ] && { set -a; . ./.env; set +a; }
PY=$ROOT/.venv/bin/python
[ -x "$PY" ] || PY=$(command -v python3 || true)  # inside the checks, python3 already has the packages
say() { printf '\n== %s\n' "$*"; }
need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing: $1. $2" >&2; exit 1; }; }
ready() { [ -x .venv/bin/python ] && [ -d apps/web/node_modules ] || { echo 'Run scripts/setup first.' >&2; exit 1; }; }
