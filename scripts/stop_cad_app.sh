#!/usr/bin/env bash
# 仅停止当前项目启动的 CAD Web 工作台进程。
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT_DIR/logs"
DRY_RUN="${CAD_APP_STOP_DRY_RUN:-0}"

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

if command -v powershell.exe >/dev/null 2>&1; then
  ROOT_WIN="$(to_windows_path "$ROOT_DIR")"
  powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "\
\$ErrorActionPreference='Stop'; \
\$rootPattern=[regex]::Escape('$ROOT_WIN'); \
\$targets=@(Get-CimInstance Win32_Process | Where-Object { \
  \$_.ProcessId -ne \$PID -and \$_.CommandLine -and \
  \$_.CommandLine -match \$rootPattern -and \
  (\$_.CommandLine -match 'uvicorn\s+cad_app\.server:app' -or \$_.CommandLine -match 'run_cad_app\.sh') \
} | Sort-Object ProcessId -Unique); \
if (!\$targets) { Write-Host '未发现当前项目的 CAD 工作台进程。'; exit 0 }; \
Write-Host '将处理以下 CAD 工作台进程：'; \
\$targets | Select-Object ProcessId,Name,CommandLine | Format-Table -AutoSize; \
if ('$DRY_RUN' -eq '1') { Write-Host '仅检查，不停止进程。'; exit 0 }; \
foreach (\$target in \$targets) { \
  Stop-Process -Id \$target.ProcessId -Force -ErrorAction SilentlyContinue; \
  Write-Host ('已停止进程 {0}。' -f \$target.ProcessId) \
}" 2>&1 | tee "$LOG_DIR/cad_app_stop.log"
  exit "${PIPESTATUS[0]}"
fi

mapfile -t targets < <(pgrep -f "${ROOT_DIR}.+uvicorn cad_app.server:app|${ROOT_DIR}.+run_cad_app.sh" || true)
if [[ ${#targets[@]} -eq 0 ]]; then
  echo "未发现当前项目的 CAD 工作台进程。" | tee "$LOG_DIR/cad_app_stop.log"
  exit 0
fi

printf '将处理进程：%s\n' "${targets[*]}" | tee "$LOG_DIR/cad_app_stop.log"
if [[ "$DRY_RUN" == "1" ]]; then
  echo "仅检查，不停止进程。" | tee -a "$LOG_DIR/cad_app_stop.log"
  exit 0
fi

kill "${targets[@]}"
echo "CAD 工作台进程已停止。" | tee -a "$LOG_DIR/cad_app_stop.log"
