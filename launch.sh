#!/usr/bin/env bash
# NEXUS launcher for Linux / macOS.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d ".venv" ]; then
    echo "No virtual environment found. Run ./setup.sh first."
    exit 1
fi
exec .venv/bin/python main.py "$@"
