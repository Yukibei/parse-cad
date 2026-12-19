from __future__ import annotations

from pathlib import Path

import ezdxf
from ezdxf import recover

from dxf_semantic.models import Box, DrawingData, Point, ShapeItem, TextItem, TitleField


SHAPE_TYPES = {"LINE", "CIRCLE", "ARC", "LWPOLYLINE", "POLYLINE"}


def read_dxf(path: Path) -> DrawingData:
    try:
        doc, _ = recover.readfile(path)
    except Exception:
        doc = ezdxf.readfile(path)
    texts: list[TextItem] = []
    shapes: list[ShapeItem] = []
    fields: list[TitleField] = []
    for layout in doc.layouts:
        for entity in layout:
            entity_type = entity.dxftype()
            if entity_type in {"TEXT", "MTEXT", "ATTRIB"}:
                value = text_value(entity)
                if value:
                    texts.append(text_item(path.name, entity, value))
            elif entity_type in SHAPE_TYPES:
                shape = shape_item(path.name, entity)
                if shape is not None:
                    shapes.append(shape)
            elif entity_type == "INSERT":
                fields.extend(title_fields(path.name, entity))
    return DrawingData(path.name, str(doc.dxfversion), texts, shapes, fields)


def text_value(entity: object) -> str:
    if entity.dxftype() == "MTEXT":
        return str(entity.plain_text()).strip()
    return str(getattr(entity.dxf, "text", "")).strip()


def insert_point(entity: object) -> Point:
    point = getattr(entity.dxf, "insert", None)
    if point is None:
        return Point(0.0, 0.0)
    return Point(float(point[0]), float(point[1]))


def text_item(file_name: str, entity: object, value: str) -> TextItem:
    return TextItem(
        file=file_name,
        handle=str(entity.dxf.handle),
        layer=str(entity.dxf.layer),
        text=value,
        point=insert_point(entity),
        rotation=float(getattr(entity.dxf, "rotation", 0.0)),
        entity_type=entity.dxftype(),
    )


def shape_item(file_name: str, entity: object) -> ShapeItem | None:
    entity_type = entity.dxftype()
    if entity_type == "LINE":
        start = Point(float(entity.dxf.start[0]), float(entity.dxf.start[1]))
        end = Point(float(entity.dxf.end[0]), float(entity.dxf.end[1]))
        points = [start, end]
        return shape_from_points(file_name, entity, points)
    if entity_type in {"LWPOLYLINE", "POLYLINE"}:
        points = [Point(float(item[0]), float(item[1])) for item in entity.get_points()]
        return shape_from_points(file_name, entity, points) if points else None
    if entity_type in {"CIRCLE", "ARC"}:
        center = Point(float(entity.dxf.center[0]), float(entity.dxf.center[1]))
        radius = float(entity.dxf.radius)
        bbox = Box(center.x - radius, center.y - radius, center.x + radius, center.y + radius)
        return ShapeItem(
            file=file_name,
            handle=str(entity.dxf.handle),
            layer=str(entity.dxf.layer),
            entity_type=entity_type,
            points=[center],
            bbox=bbox,
            radius=radius,
            start_angle=float(getattr(entity.dxf, "start_angle", 0.0)),
            end_angle=float(getattr(entity.dxf, "end_angle", 360.0)),
        )
    return None


def shape_from_points(file_name: str, entity: object, points: list[Point]) -> ShapeItem:
    xs = [point.x for point in points]
    ys = [point.y for point in points]
    return ShapeItem(
        file=file_name,
        handle=str(entity.dxf.handle),
        layer=str(entity.dxf.layer),
        entity_type=entity.dxftype(),
        points=points,
        bbox=Box(min(xs), min(ys), max(xs), max(ys)),
        radius=0.0,
        start_angle=0.0,
        end_angle=0.0,
    )


def title_fields(file_name: str, entity: object) -> list[TitleField]:
    block_name = str(entity.dxf.name)
    if "CAXA" not in block_name.upper():
        return []
    result: list[TitleField] = []
    for attrib in getattr(entity, "attribs", []):
        tag = str(attrib.dxf.tag).strip()
        value = str(attrib.dxf.text).strip()
        if tag:
            result.append(TitleField(file=file_name, block_name=block_name, tag=tag, value=value))
    return result
