#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
mkdir -p logs
node work/cad_app/qa/check_layout_fix.mjs 2>&1 | tee logs/layout.log
