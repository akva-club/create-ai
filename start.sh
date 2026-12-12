#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ ! -x .venv/bin/python ]]; then
  printf '%s\n' 'Run ./setup.sh --backend-only first.' >&2
  exit 1
fi
# Start never installs runtimes, resolves dependencies, pulls models, or builds UI.
exec .venv/bin/python scripts/backend.py start "$@"
