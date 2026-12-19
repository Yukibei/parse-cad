from __future__ import annotations

import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from cad_app.ai_panel import diagnose
from cad_app.downloads import create_download_router
from cad_app.drawings import Preview, load_drawings
from cad_app.imports import safe_filename, save_uploaded_files
from cad_app.jobs import (
    create_job,
    finish_job,
    get_job,
    job_input_dir,
    job_output_dir,
    list_jobs,
)
from cad_app.payloads import (
    build_health_payload,
    build_result_payload,
    build_state_payload,
    empty_result_payload,
    job_brief,
    oda_available,
)


ROOT_DIR = Path(__file__).resolve().parents[2]
STATIC_DIR = Path(__file__).resolve().parent / "static"
WORK_DIR = ROOT_DIR / "work"
VENV_PYTHON = ROOT_DIR / ".venv" / "Scripts" / "python.exe"
ODA_EXE = ROOT_DIR / ".tools" / "ODAFileConverter" / "ODAFileConverter.exe"


@dataclass(frozen=True)
class JobState:
    status: str
    message: str
    started_at: str
    ended_at: str
    log_tail: str
    stage: str = ""
    stage_index: int = 0
    stage_total: int = 0
    job_id: str = ""


STAGE_PREFIX = "[stage] "
PIPELINE_STAGES = [
    "转换图纸格式",
    "读取图纸实体",
    "解析端子与插针表",
    "拓扑吸附与融合",
    "器件聚合与样式取样",
    "对账与 AI 审查",
    "生成 Excel 交付",
]

job_lock = threading.Lock()
job_state = JobState("idle", "等待任务", "", "", "")

app = FastAPI(title="CAD 图纸配线解析与审查平台")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(create_download_router(ROOT_DIR))


def python_bin() -> str:
    return str(VENV_PYTHON if VENV_PYTHON.exists() else Path(sys.executable))


def set_job(state: JobState) -> None:
    global job_state
    with job_lock:
        job_state = state


def run_extract_job(command: list[str], message: str, job_id: str) -> None:
    started = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    total = len(PIPELINE_STAGES)
    set_job(JobState("running", message, started, "", "", "", 0, total, job_id))
    env = {**os.environ, "PYTHONPATH": str(WORK_DIR), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    lines: list[str] = []
    stage = ""
    stage_index = 0

    def tail() -> str:
        return "\n".join(lines)[-5000:]

    try:
        process = subprocess.Popen(
            command,
            cwd=ROOT_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        watchdog = threading.Timer(900, process.kill)
        watchdog.start()
        try:
            assert process.stdout is not None
            for raw_line in process.stdout:
                line = raw_line.rstrip()
                if line.startswith(STAGE_PREFIX):
                    stage = line[len(STAGE_PREFIX):].strip()
                    stage_index = (
                        PIPELINE_STAGES.index(stage) + 1
                        if stage in PIPELINE_STAGES
                        else min(stage_index + 1, total)
                    )
                lines.append(line)
                if len(lines) > 400:
                    del lines[: len(lines) - 400]
                set_job(JobState("running", stage or message, started, "", tail(), stage, stage_index, total, job_id))
            returncode = process.wait()
        finally:
            watchdog.cancel()
        ended = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if returncode == 0:
            finish_job(ROOT_DIR, job_id, "done")
            set_job(JobState("done", "解析完成，结果已刷新", started, ended, tail(), "完成", total, total, job_id))
        else:
            finish_job(ROOT_DIR, job_id, "failed")
            set_job(JobState("failed", f"进程退出码 {returncode}", started, ended, tail(), stage, stage_index, total, job_id))
    except Exception as exc:
        ended = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        finish_job(ROOT_DIR, job_id, "failed")
        set_job(JobState("failed", str(exc), started, ended, tail(), stage, stage_index, total, job_id))


def start_job(command: list[str], message: str, job_id: str) -> None:
    with job_lock:
        if job_state.status == "running":
            raise HTTPException(status_code=409, detail="已有任务正在运行")
    thread = threading.Thread(target=run_extract_job, args=(command, message, job_id), daemon=True)
    thread.start()


def resolve_result(job_id: str) -> tuple[dict, Path | None]:
    """根据 job_id 返回结果 payload；未指定时返回空白状态。"""
    if not job_id:
        return empty_result_payload(), None
    meta = get_job(ROOT_DIR, job_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    output_dir = job_output_dir(ROOT_DIR, job_id)
    return build_result_payload(output_dir, meta), output_dir


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/api/state")
def state(job: str = "") -> JSONResponse:
    with job_lock:
        current_job = job_state
    # 当前会话内刚完成的任务默认展示其结果
    effective_id = job or (current_job.job_id if current_job.status == "done" else "")
    result, _ = resolve_result(effective_id)
    input_dir = job_input_dir(ROOT_DIR, effective_id) if effective_id else None
    return JSONResponse(
        build_state_payload(input_dir, ODA_EXE, current_job, list_jobs(ROOT_DIR), result)
    )


@app.get("/api/health")
def health() -> JSONResponse:
    with job_lock:
        current_job = job_state
    return JSONResponse(build_health_payload(ROOT_DIR, ODA_EXE, current_job, list_jobs(ROOT_DIR)))


@app.get("/api/jobs")
def jobs() -> JSONResponse:
    return JSONResponse({"jobs": [job_brief(meta) for meta in list_jobs(ROOT_DIR)]})


@app.get("/api/jobs/{job_id}/state")
def job_result(job_id: str) -> JSONResponse:
    result, _ = resolve_result(job_id)
    return JSONResponse(result)


@app.get("/api/jobs/{job_id}/drawings")
def drawings(job_id: str) -> Preview:
    return load_drawings(ROOT_DIR, job_id)


@app.post("/api/import")
async def import_files(files: list[UploadFile] = File(...)) -> JSONResponse:
    with job_lock:
        if job_state.status == "running":
            raise HTTPException(status_code=409, detail="已有任务正在运行")
    names = [safe_filename(file.filename or "") for file in files]
    has_dwg = any(Path(name).suffix.lower() == ".dwg" for name in names)
    if has_dwg and not oda_available(ODA_EXE):
        raise HTTPException(status_code=400, detail="上传了 DWG，但未找到 ODA 转换器。")
    drawings = [name for name in names if Path(name).suffix.lower() in {".dwg", ".dxf"}]
    if not drawings:
        raise HTTPException(status_code=400, detail="请至少包含一个 DWG 或 DXF 图纸文件。")
    meta = create_job(ROOT_DIR, names)
    input_dir = job_input_dir(ROOT_DIR, meta.id)
    saved = save_uploaded_files(files, ROOT_DIR, input_dir)
    references = [item for item in saved if Path(item).suffix.lower() == ".xlsx"]
    output_dir = job_output_dir(ROOT_DIR, meta.id)
    command = [
        python_bin(),
        str(WORK_DIR / "dxf_semantic" / "run_import.py"),
        "--source-dir",
        str(input_dir),
        "--dxf-dir",
        str(output_dir / "dxf"),
        "--output",
        str(output_dir),
    ]
    if references:
        command += ["--reference", str(input_dir / references[0])]
    start_job(command, f"正在解析：{', '.join(saved[:4])}", meta.id)
    return JSONResponse({"ok": True, "files": saved, "jobId": meta.id})


@app.post("/api/ai-diagnose")
def ai_diagnose(job: str = "") -> JSONResponse:
    with job_lock:
        current_job = job_state
    effective_id = job or (current_job.job_id if current_job.status == "done" else "")
    if not effective_id or get_job(ROOT_DIR, effective_id) is None:
        raise HTTPException(status_code=400, detail="请先完成一次解析任务，再运行 AI 诊断。")
    return JSONResponse(diagnose(ROOT_DIR, job_output_dir(ROOT_DIR, effective_id)))


@app.get("/api/jobs/{job_id}/assets/{asset_path:path}")
def get_asset(job_id: str, asset_path: str) -> FileResponse:
    if get_job(ROOT_DIR, job_id) is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    output_dir = job_output_dir(ROOT_DIR, job_id)
    path = (output_dir / asset_path).resolve()
    try:
        path.relative_to(output_dir.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="文件不存在") from exc
    if not path.exists():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(path)
