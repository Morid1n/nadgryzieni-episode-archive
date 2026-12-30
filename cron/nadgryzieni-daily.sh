#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
unset PATREON_RSS_URL
export NADGRYZIENI_RUN_KIND=daily
exec /opt/homebrew/bin/python3.11 nadgryzieni_pipeline.py "$@"
