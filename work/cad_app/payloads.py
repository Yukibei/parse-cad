from __future__ import annotations

import json
import zipfile
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from cad_app.imports import input_files
from cad_app.jobs import JobMeta, delivery_basename
from dxf_semantic.ai_review import load_model_config


def read_json(output_dir: Path, name: str, fallback: Any) -> Any:
    path = output_dir / name
    if not path.exists():
        return fallback
    return json.loads(path.read_text(encoding="utf-8"))


def asset_url(output_dir: Path, job_id: str, relative_path: str) -> str:
    path = (output_dir / relative_path).resolve()
    try:
        path.relative_to(output_dir.resolve())
    except ValueError:
        return ""
    normalized_path = relative_path.replace("\\", "/")
    return f"/api/jobs/{job_id}/assets/{normalized_path}" if path.exists() else ""


def oda_available(oda_exe: Path) -> bool:
    return oda_exe.exists()


def build_components(output_dir: Path, job_id: str) -> list[dict[str, Any]]:
    rows = read_json(output_dir, "components.json", [])
    return [
        {
            "name": str(row.get("器件", "")),
            "model": str(row.get("型号", "")),
            "kind": str(row.get("类型", "")),
            "object_scope": str(row.get("对象口径", "")),
            "bom_scope": str(row.get("BOM口径", "")),
            "wire_count": int(row.get("关联线数") or 0),
            "terminal_count": str(row.get("端子数") or ""),
            "body_source": str(row.get("本体来源", "")),
            "body_note": str(row.get("本体说明", "")),
            "body_url": asset_url(output_dir, job_id, str(row.get("本体图") or "")),
            "style_source": str(row.get("样式来源", "")),
            "style_url": asset_url(output_dir, job_id, str(row.get("样式图") or "")),
        }
        for row in rows
    ]


def build_wiring(output_dir: Path) -> list[dict[str, Any]]:
    rows = read_json(output_dir, "wiring_records.json", [])
    return [
        {
            "index": row.get("序号", ""),
            "wire_type": str(row.get("线型", "")),
            "wire_no": str(row.get("线号", "")),
            "start": f"{row.get('起始器件', '')}:{row.get('起始脚位', '')}".rstrip(":"),
            "start_code": str(row.get("起始代号", "")),
            "end": f"{row.get('终止器件', '')}:{row.get('终止脚位', '')}".rstrip(":"),
            "end_code": str(row.get("终止代号", "")),
            "note": str(row.get("备注", "")),
            "status": str(row.get("融合状态", "")),
            "sources": str(row.get("来源", "")),
            "confidence": float(row.get("置信度") or 0),
        }
        for row in rows
    ]


def build_reconcile(output_dir: Path) -> dict[str, Any]:
    payload = read_json(output_dir, "reconcile.json", None)
    summary = read_json(output_dir, "summary.json", {})
    reconcile_summary = summary.get("reconcile") or {}
    if payload is None:
        return {"available": False, "summary": {}, "missing": [], "extra": [], "fieldDiffs": []}
    return {
        "available": True,
        "summary": reconcile_summary,
        "missing": payload.get("missing", []),
        "extra": payload.get("extra", []),
        "fieldDiffs": payload.get("field_diffs", []),
    }


def build_workbook_meta(output_dir: Path, job: JobMeta | None) -> dict[str, Any]:
    workbook = output_dir / "dxf_semantic_result.xlsx"
    filename = f"{delivery_basename(job)}.xlsx"
    if not workbook.exists():
        return {"exists": False, "filename": filename, "bytes": 0, "modifiedAt": "", "sheets": []}
    stat = workbook.stat()
    job_id = job.id if job else ""
    return {
        "exists": True,
        "filename": filename,
        "bytes": stat.st_size,
        "modifiedAt": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        "download": f"/api/jobs/{job_id}/download/workbook" if job_id else "",
        "sheets": workbook_sheets(workbook),
    }


def build_comparison_meta(output_dir: Path, job: JobMeta | None) -> dict[str, Any]:
    comparison = output_dir / "独立验收对比.xlsx"
    filename = f"{delivery_basename(job)}_验收逐行对比.xlsx"
    if not comparison.exists():
        return {"exists": False, "filename": filename, "bytes": 0, "modifiedAt": ""}
    stat = comparison.stat()
    job_id = job.id if job else ""
    return {
        "exists": True,
        "filename": filename,
        "bytes": stat.st_size,
        "modifiedAt": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        "download": f"/api/jobs/{job_id}/download/acceptance-comparison" if job_id else "",
    }


def workbook_sheets(path: Path) -> list[str]:
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("xl/workbook.xml")
        root = ElementTree.fromstring(xml)
        namespace = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        return [str(sheet.attrib.get("name", "")) for sheet in root.findall(".//x:sheet", namespace)]
    except Exception:
        return []


def job_brief(meta: JobMeta) -> dict[str, Any]:
    return {
        "id": meta.id,
        "createdAt": meta.created_at,
        "endedAt": meta.ended_at,
        "status": meta.status,
        "label": meta.label,
        "files": meta.files,
        "summary": meta.summary or {},
    }


def empty_result_payload() -> dict[str, Any]:
    """未选择任务时的空白结果状态。"""
    return {
        "resultJobId": "",
        "resultJob": None,
        "workbookUrl": "",
        "workbook": {"exists": False, "filename": "", "bytes": 0, "modifiedAt": "", "sheets": []},
        "acceptanceComparison": {"exists": False, "filename": "", "bytes": 0, "modifiedAt": ""},
        "components": [],
        "wiring": [],
        "issues": [],
        "materials": [],
        "reconcile": {"available": False, "summary": {}, "missing": [], "extra": [], "fieldDiffs": []},
        "terminalQuality": {},
        "connectorQuality": {},
        "summary": {},
        "aiReview": {},
    }


def build_result_payload(output_dir: Path, job: JobMeta) -> dict[str, Any]:
    workbook = build_workbook_meta(output_dir, job)
    return {
        "resultJobId": job.id,
        "resultJob": job_brief(job),
        "workbookUrl": workbook.get("download", "") if workbook.get("exists") else "",
        "workbook": workbook,
        "acceptanceComparison": build_comparison_meta(output_dir, job),
        "components": build_components(output_dir, job.id),
        "wiring": build_wiring(output_dir),
        "issues": read_json(output_dir, "issues.json", []),
        "materials": read_json(output_dir, "materials.json", []),
        "reconcile": build_reconcile(output_dir),
        "terminalQuality": read_json(output_dir, "quality_summary.json", {}),
        "connectorQuality": read_json(output_dir, "connector_quality_summary.json", {}),
        "summary": read_json(output_dir, "summary.json", {}),
        "aiReview": read_json(output_dir, "ai_review.json", {}),
    }


def build_state_payload(
    input_dir: Path,
    oda_exe: Path,
    job: Any,
    jobs: list[JobMeta],
    result: dict[str, Any],
) -> dict[str, Any]:
    return {
        "odaAvailable": oda_available(oda_exe),
        "inputFiles": [asdict(item) for item in input_files(input_dir)] if input_dir else [],
        "jobs": [job_brief(meta) for meta in jobs],
        "job": asdict(job),
        **result,
    }


def build_health_payload(
    root_dir: Path,
    oda_exe: Path,
    job: Any,
    jobs: list[JobMeta],
) -> dict[str, Any]:
    config = load_model_config(root_dir)
    return {
        "ok": True,
        "service": "CAD 图纸配线解析与审查平台",
        "job": asdict(job),
        "jobCount": len(jobs),
        "odaAvailable": oda_available(oda_exe),
        "ai": {"configured": config.enabled},
    }
