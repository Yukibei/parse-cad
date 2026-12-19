#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
mkdir -p logs
{
  if [[ ! -d .venv ]]; then
    uv venv --python 3.12 .venv
  fi
  uv pip install --python .venv/Scripts/python.exe -r requirements.txt
} 2>&1 | tee logs/setup.log
