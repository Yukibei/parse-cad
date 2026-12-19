"""任务（Job）管理：每次解析对应独立的输入/输出目录与元数据。

目录结构：
  inputs/jobs/<job_id>/   上传文件
  outputs/jobs/<job_id>/  解析输出（管线 --output 指向此处）
  outputs/jobs/<job_id>/job.json  任务元数据
"""
from __future__ import annotations

import json
import re
import secrets
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


JOB_META_NAME = "job.json"


@dataclass
class JobMeta:
    id: str
    created_at: str
    files: list[str] = field(default_factory=list)
    status: str = "running"  # running / done / failed
    ended_at: str = ""
    label: str = ""  # 交付文件名前缀
    summary: dict[str, Any] = field(default_factory=dict)


def jobs_output_root(root_dir: Path) -> Path:
    return root_dir / "outputs" / "jobs"


def jobs_input_root(root_dir: Path) -> Path:
    return root_dir / "inputs" / "jobs"


def new_job_id() -> str:
    return f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"


def derive_label(filenames: list[str]) -> str:
    """从上传图纸文件名推导交付命名前缀（公共前缀，去掉尾部分隔符）。"""
    stems = [Path(name).stem for name in filenames if Path(name).suffix.lower() in {".dwg", ".dxf"}]
    if not stems:
        stems = [Path(name).stem for name in filenames]
    if not stems:
        return ""
    prefix = stems[0]
    for stem in stems[1:]:
        while prefix and not stem.startswith(prefix):
            prefix = prefix[:-1]
    prefix = re.sub(r"[-_ ()（）]+$", "", prefix.strip())
    prefix = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", prefix)
    return prefix


def create_job(root_dir: Path, files: list[str]) -> JobMeta:
    meta = JobMeta(
        id=new_job_id(),
        created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        files=list(files),
        label=derive_label(files),
    )
    job_input_dir(root_dir, meta.id).mkdir(parents=True, exist_ok=True)
    job_output_dir(root_dir, meta.id).mkdir(parents=True, exist_ok=True)
    save_job(root_dir, meta)
    return meta


def job_input_dir(root_dir: Path, job_id: str) -> Path:
    return jobs_input_root(root_dir) / job_id


def job_output_dir(root_dir: Path, job_id: str) -> Path:
    return jobs_output_root(root_dir) / job_id


def save_job(root_dir: Path, meta: JobMeta) -> None:
    path = job_output_dir(root_dir, meta.id) / JOB_META_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(meta), ensure_ascii=False, indent=2), encoding="utf-8")


def finish_job(root_dir: Path, job_id: str, status: str) -> None:
    meta = get_job(root_dir, job_id)
    if meta is None:
        return
    meta.status = status
    meta.ended_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    summary_path = job_output_dir(root_dir, job_id) / "summary.json"
    if summary_path.exists():
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            reconcile = summary.get("reconcile") or {}
            meta.summary = {
                "sourceCount": summary.get("source_file_count"),
                "wiringCount": summary.get("wiring_count"),
                "matchRate": reconcile.get("匹配率"),
                "missing": reconcile.get("缺失数"),
                "extra": reconcile.get("多余数"),
            }
        except (json.JSONDecodeError, OSError):
            pass
    save_job(root_dir, meta)


def get_job(root_dir: Path, job_id: str) -> JobMeta | None:
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", job_id):
        return None
    path = job_output_dir(root_dir, job_id) / JOB_META_NAME
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return JobMeta(**{key: data.get(key) for key in JobMeta.__dataclass_fields__ if key in data})
    except (json.JSONDecodeError, OSError, TypeError):
        return None


def list_jobs(root_dir: Path) -> list[JobMeta]:
    root = jobs_output_root(root_dir)
    if not root.exists():
        return []
    jobs: list[JobMeta] = []
    for entry in sorted(root.iterdir(), reverse=True):
        if not entry.is_dir():
            continue
        meta = get_job(root_dir, entry.name)
        if meta is not None:
            jobs.append(meta)
    return jobs


def delivery_basename(meta: JobMeta | None) -> str:
    """交付文件名前缀：<图纸前缀>_配线核验_<日期>。"""
    date = datetime.now().strftime("%Y%m%d")
    if meta:
        date = meta.created_at[:10].replace("-", "") or date
        if meta.label:
            return f"{meta.label}_配线核验_{date}"
    return f"CAD配线核验_{date}"
