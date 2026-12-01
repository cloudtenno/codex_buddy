#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
env -u PYTHONPATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest -p pytest_asyncio.plugin "$@"
ctest --test-dir build/simulator --output-on-failure
