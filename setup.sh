#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"

python_bin="${PYTHON_BIN:-python3}"
if ! command -v "$python_bin" >/dev/null 2>&1; then
  printf '%s\n' 'Python 3.12+ is required. Install from https://www.python.org/downloads/ or brew install python@3.13.' >&2
  exit 1
fi
"$python_bin" -c 'import sys; sys.exit(0 if (3, 12) <= sys.version_info[:2] < (3, 15) else "Python 3.12–3.14 is required.")'

# Explicit setup downloads tools into this checkout, without changing global packages/PATH.
uv_version=0.13.14
if [[ ! -x .local/tooling/bin/python ]]; then
  "$python_bin" -m venv .local/tooling
fi
if ! .local/tooling/bin/python -c "import importlib.metadata; assert importlib.metadata.version('uv') == '$uv_version'" 2>/dev/null; then
  .local/tooling/bin/python -m pip install --disable-pip-version-check "uv==$uv_version"
fi
.local/tooling/bin/uv sync --frozen --python "$python_bin"
exec .venv/bin/python scripts/backend.py setup "$@"
