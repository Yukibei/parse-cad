#!/usr/bin/env bash
# 启动本地 Web 工作台（统一通过 uv 使用项目 .venv）
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT_DIR/logs"
PORT_START="${CAD_APP_PORT:-8765}"
VENV_PYTHON="$ROOT_DIR/.venv/Scripts/python.exe"

to_windows_path() {
  local path="$1"
  if command -v wslpath >/dev/null 2>&1; then
    wslpath -w "$path"
  elif command -v cygpath >/dev/null 2>&1; then
    cygpath -w "$path"
  else
    printf '%s' "$path"
  fi
}

mkdir -p "$LOG_DIR"

if [[ ! -f "$VENV_PYTHON" ]]; then
  echo "未找到虚拟环境：$VENV_PYTHON（请先用 uv 创建 .venv 并安装项目依赖）" >&2
  exit 1
fi

PORT=""
for candidate in $(seq "$PORT_START" "$((PORT_START + 49))"); do
  if ! (: >"/dev/tcp/127.0.0.1/$candidate") 2>/dev/null; then
    PORT="$candidate"
    break
  fi
done

if [[ -z "$PORT" ]]; then
  echo "未在 $PORT_START-$((PORT_START + 49)) 范围内找到可用端口" >&2
  exit 1
fi

WORK_WIN="$(to_windows_path "$ROOT_DIR/work")"
ROOT_WIN="$(to_windows_path "$ROOT_DIR")"

export PYTHONIOENCODING=utf-8
export PYTHONUTF8=1
if command -v wslpath >/dev/null 2>&1; then
  export PYTHONPATH="$ROOT_DIR/work"
  export WSLENV="PYTHONPATH/p:PYTHONIOENCODING:PYTHONUTF8${WSLENV:+:$WSLENV}"
else
  export PYTHONPATH="$WORK_WIN"
fi

echo "Web 工作台：http://127.0.0.1:$PORT"
if command -v powershell.exe >/dev/null 2>&1; then
  powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "\
Set-Location -LiteralPath '$ROOT_WIN'; \
\$ErrorActionPreference='Stop'; \
\$env:PYTHONPATH=Join-Path '$ROOT_WIN' 'work'; \
\$env:PYTHONIOENCODING='utf-8'; \
\$env:PYTHONUTF8='1'; \
\$uv=(Get-Command uv -ErrorAction Stop).Source; \
& \$uv run python -m uvicorn cad_app.server:app --app-dir '$WORK_WIN' --host 127.0.0.1 --port '$PORT'" \
    2>&1 | tee "$LOG_DIR/cad_app.log"
else
  if ! command -v uv >/dev/null 2>&1; then
    echo "未找到 uv，请先安装 uv" >&2
    exit 1
  fi
  cd "$ROOT_DIR"
  uv run python -m uvicorn cad_app.server:app \
    --app-dir "$ROOT_DIR/work" --host 127.0.0.1 --port "$PORT" \
    2>&1 | tee "$LOG_DIR/cad_app.log"
fi
