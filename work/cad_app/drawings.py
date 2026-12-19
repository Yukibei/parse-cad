from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import ezdxf
from ezdxf import recover
from ezdxf.disassemble import recursive_decompose
from ezdxf.entities import MText, Text
from ezdxf.path import make_path
from fastapi import HTTPException

from cad_app.jobs import get_job, job_output_dir

logger = logging.getLogger("uvicorn.error")
CURVES = {"LINE", "LWPOLYLINE", "POLYLINE", "CIRCLE", "ARC", "ELLIPSE", "SPLINE", "SOLID", "TRACE"}


@dataclass(frozen=True)
class Label:
    value: str
    x: float
    y: float
    height: float
    width: float
    rotation: float
    horizontal: int
    vertical: int
    layer: str


@dataclass
class Sheet:
    name: str
    lines: list[list[tuple[float, float]]] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)


@dataclass
class Preview:
    sheets: list[Sheet] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def drawing_label(entity: Text | MText, value: str) -> Label:
    dxf = entity.dxf
    if isinstance(entity, MText):
        point = dxf.insert
        row, column = divmod(dxf.attachment_point - 1, 3)
        height, width, rotation = dxf.char_height, 1.0, entity.get_rotation()
        vertical = 3 - row
    else:
        _, point, _ = entity.get_placement()
        point = entity.ocs().to_wcs(point)
        height, width, rotation = dxf.height, dxf.width, dxf.rotation
        column, vertical = dxf.halign, dxf.valign
        if column == 4:
            column, vertical = 1, 2
        elif column > 2:
            column = 0
    return Label(value, point.x, point.y, height, width, rotation, column, vertical, dxf.layer)


def read_sheets(path: Path) -> list[Sheet]:
    try:
        doc = ezdxf.readfile(path)
    except (ezdxf.DXFError, UnicodeError):
        doc, _ = recover.readfile(path)
    sheets: list[Sheet] = []
    for layout in doc.layouts:
        name = path.stem if layout.name == "Model" else f"{path.stem} · {layout.name}"
        sheet = Sheet(name)
        for entity in recursive_decompose(layout):
            try:
                if isinstance(entity, (Text, MText)):
                    value = entity.plain_text().strip()
                    if value and entity.dxftype() != "ATTDEF":
                        sheet.labels.append(drawing_label(entity, value))
                elif entity.dxftype() in CURVES:
                    points = [(round(p.x, 5), round(p.y, 5)) for p in make_path(entity).flattening(0.05)]
                    if len(points) >= 2:
                        sheet.lines.append(points)
            except (ezdxf.DXFError, ArithmeticError, TypeError, ValueError):
                logger.warning("无法预览图元 %s / %s", path.name, entity.dxf.handle)
        if sheet.lines or sheet.labels:
            sheets.append(sheet)
    return sheets


def load_drawings(root: Path, job_id: str) -> Preview:
    if not re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{4}", job_id) or not get_job(root, job_id):
        raise HTTPException(404, "任务不存在")
    folder = job_output_dir(root, job_id) / "dxf"
    preview = Preview()
    for path in sorted(folder.glob("*.dxf")):
        try:
            sheets = read_sheets(path)
        except (OSError, ezdxf.DXFError, ValueError, UnicodeError, RecursionError):
            logger.exception("图纸预览失败 %s", path.name)
            sheets = []
        if sheets:
            preview.sheets.extend(sheets)
        else:
            preview.failed.append(path.name)
    if not preview.sheets:
        raise HTTPException(404, "任务没有可预览的 DXF 图元，请检查原图或转换结果。")
    return preview
