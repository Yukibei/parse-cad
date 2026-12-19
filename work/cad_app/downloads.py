from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

from cad_app.delivery_package import build_delivery_package
from cad_app.jobs import JobMeta, delivery_basename, get_job, job_output_dir


def _content_disposition(filename: str) -> dict[str, str]:
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}


def create_download_router(root_dir: Path) -> APIRouter:
    router = APIRouter(prefix="/api/jobs/{job_id}/download")

    def resolve(job_id: str) -> tuple[JobMeta, Path]:
        meta = get_job(root_dir, job_id)
        if meta is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        return meta, job_output_dir(root_dir, job_id)

    @router.get("/workbook")
    def download_workbook(job_id: str) -> FileResponse:
        meta, output_dir = resolve(job_id)
        path = output_dir / "dxf_semantic_result.xlsx"
        if not path.exists():
            raise HTTPException(status_code=404, detail="Excel 尚未生成")
        return FileResponse(path, filename=f"{delivery_basename(meta)}.xlsx")

    @router.get("/acceptance-comparison")
    def download_acceptance_comparison(job_id: str) -> FileResponse:
        meta, output_dir = resolve(job_id)
        path = output_dir / "独立验收对比.xlsx"
        if not path.exists():
            raise HTTPException(status_code=404, detail="逐行对比文件尚未生成")
        return FileResponse(path, filename=f"{delivery_basename(meta)}_验收逐行对比.xlsx")

    @router.get("/delivery-package")
    def download_delivery_package(job_id: str) -> Response:
        meta, output_dir = resolve(job_id)
        try:
            content = build_delivery_package(output_dir, meta)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        headers = _content_disposition(f"{delivery_basename(meta)}_交付包.zip")
        return Response(content, media_type="application/zip", headers=headers)

    return router
