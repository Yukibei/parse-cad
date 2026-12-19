from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

from dxf_semantic.classify import (
    bom_scope,
    component_kind,
    is_device_token,
    is_terminal_token,
    is_wire_token,
    normalize_token,
    object_scope,
    terminal_parts,
)
from dxf_semantic.models import ComponentCandidate, DrawingData, Point, TextItem, WiringCandidate
from dxf_semantic.render import render_dxf_body, render_style
from dxf_semantic.topology import topology_wiring


def build_components(drawings: list[DrawingData], output_dir: Path) -> list[ComponentCandidate]:
    texts = [item for drawing in drawings for item in drawing.texts]
    shapes_by_file = {drawing.file: drawing.shapes for drawing in drawings}
    texts_by_file = {drawing.file: drawing.texts for drawing in drawings}
    groups: dict[str, list[TextItem]] = defaultdict(list)
    for item in texts:
        token = normalize_token(item.text)
        if is_device_token(token):
            groups[token].append(item)
    rows: list[ComponentCandidate] = []
    for token, items in sorted(groups.items(), key=lambda pair: component_sort_key(pair[0])):
        anchor = choose_anchor(items, shapes_by_file)
        local_texts = texts_by_file.get(anchor.file, [])
        local_shapes = shapes_by_file.get(anchor.file, [])
        radius = style_radius(token)
        style_image = render_style(token, anchor.point, local_texts, local_shapes, output_dir / "component_styles", radius)
        related_wires = nearby_wire_count(items, texts_by_file)
        terminal_count = infer_terminal_count(token, items, texts_by_file)
        kind = component_kind(token)
        body_image = render_dxf_body(token, anchor.point, local_texts, local_shapes, output_dir / "component_bodies", radius)
        shape_count = nearby_shape_count(anchor.point, local_shapes, radius)
        rows.append(
            ComponentCandidate(
                device=token,
                kind=kind,
                object_scope=object_scope(token),
                bom_scope=bom_scope(token),
                occurrence_count=len(items),
                related_wire_count=related_wires,
                terminal_count=terminal_count,
                source_files=", ".join(sorted({item.file for item in items})),
                anchor_x=round(anchor.point.x, 3),
                anchor_y=round(anchor.point.y, 3),
                confidence=component_confidence(len(items), shape_count, related_wires),
                style_source="DXF局部源图",
                style_note="保留锚点周边DXF表格/符号上下文，红框为取样区域，红点为识别锚点",
                style_image=style_image,
                body_source="DXF图纸本体源图",
                body_note="从DXF锚点附近线、圆、文字重绘，表示图纸中的真实符号/表格单元；非厂家外观照片",
                body_image=body_image,
            )
        )
    return rows


def build_wiring(drawings: list[DrawingData], limit: int = 300) -> list[WiringCandidate]:
    candidates: list[WiringCandidate] = []
    seen: set[tuple[str, str, str]] = set()
    for drawing in drawings:
        devices = [item for item in drawing.texts if is_device_token(item.text)]
        terminals = [item for item in devices if is_terminal_token(item.text) and "-" in normalize_token(item.text)]
        wires = [item for item in drawing.texts if is_wire_token(item.text)]
        for terminal in terminals:
            nearest_wires = nearest_texts(terminal.point, wires, max_distance=24.0, limit=2)
            for wire in nearest_wires:
                key = (terminal.file, terminal.handle, wire.handle)
                if key in seen:
                    continue
                seen.add(key)
                target = nearest_target(wire, terminal, devices)
                candidates.append(wiring_candidate(terminal, wire, target))
    candidates.sort(key=lambda item: item.confidence, reverse=True)
    return topology_wiring(drawings, candidates, limit)


def choose_anchor(items: list[TextItem], shapes_by_file: dict[str, list[object]]) -> TextItem:
    return max(items, key=lambda item: nearby_shape_count(item.point, shapes_by_file.get(item.file, []), 30.0))


def nearby_shape_count(point: Point, shapes: list[object], radius: float) -> int:
    return sum(1 for shape in shapes if shape.bbox.pad(1.0).contains(point) or box_distance(point, shape.bbox) <= radius)


def nearby_wire_count(items: list[TextItem], texts_by_file: dict[str, list[TextItem]]) -> int:
    wires: set[str] = set()
    for item in items:
        for other in texts_by_file.get(item.file, []):
            if is_wire_token(other.text) and distance(item.point, other.point) <= 25:
                wires.add(f"{other.file}:{other.handle}")
    return len(wires)


def infer_terminal_count(token: str, items: list[TextItem], texts_by_file: dict[str, list[TextItem]]) -> str:
    block, pin = terminal_parts(token)
    if pin:
        return pin
    pins: set[str] = set()
    for item in items:
        for other in texts_by_file.get(item.file, []):
            value = normalize_token(other.text)
            if value.isdigit() and 1 <= int(value) <= 99 and distance(item.point, other.point) <= 32:
                pins.add(value)
    return str(len(pins)) if pins else ""


def component_confidence(occurrences: int, shape_count: int, wire_count: int) -> float:
    score = 0.58 + min(occurrences, 6) * 0.035 + min(shape_count, 8) * 0.02 + min(wire_count, 6) * 0.015
    return round(min(0.96, score), 3)


def wiring_candidate(terminal: TextItem, wire: TextItem, target: TextItem | None) -> WiringCandidate:
    block, pin = terminal_parts(terminal.text)
    side = "左侧" if wire.point.x < terminal.point.x - 1 else "右侧"
    dist = distance(terminal.point, wire.point)
    target_device = normalize_token(target.text) if target else ""
    target_pin = ""
    confidence = round(min(0.93, 0.58 + max(0.0, 1 - dist / 24.0) * 0.28 + (0.07 if target else 0.0)), 3)
    evidence = f"端子文字({terminal.handle}) 与线号文字({wire.handle}) 距离 {dist:.1f}"
    return WiringCandidate(
        terminal_block=block,
        terminal_index=pin,
        side=side,
        wire_type="邻近候选",
        wire_no=normalize_token(wire.text),
        start_device=normalize_token(terminal.text),
        start_pin=pin,
        target_device=target_device,
        target_pin=target_pin,
        source_file=terminal.file,
        source_layer=f"{terminal.layer}/{wire.layer}",
        evidence=evidence,
        confidence=confidence,
    )


def nearest_target(wire: TextItem, terminal: TextItem, devices: list[TextItem]) -> TextItem | None:
    options = [
        item
        for item in devices
        if item.handle != terminal.handle
        and normalize_token(item.text) != normalize_token(terminal.text)
        and not (is_terminal_token(item.text) and "-" in normalize_token(item.text))
    ]
    nearest = nearest_texts(wire.point, options, max_distance=38.0, limit=1)
    return nearest[0] if nearest else None


def nearest_texts(point: Point, items: list[TextItem], max_distance: float, limit: int) -> list[TextItem]:
    pairs = [(distance(point, item.point), item) for item in items if distance(point, item.point) <= max_distance]
    pairs.sort(key=lambda pair: pair[0])
    return [item for _, item in pairs[:limit]]


def distance(left: Point, right: Point) -> float:
    return math.hypot(left.x - right.x, left.y - right.y)


def box_distance(point: Point, box: object) -> float:
    dx = max(box.x0 - point.x, 0.0, point.x - box.x1)
    dy = max(box.y0 - point.y, 0.0, point.y - box.y1)
    return math.hypot(dx, dy)


def style_radius(token: str) -> float:
    kind = component_kind(token)
    if kind in {"端子位", "端子排"}:
        return 22.0
    if kind == "连接器":
        return 32.0
    return 42.0


def component_sort_key(token: str) -> tuple[int, str]:
    kind = component_kind(token)
    order = {"连接器": 0, "器件符号单元": 1, "断路/开关类器件": 2, "加热/功能器件": 3, "功能继电/器件": 4, "端子排": 5, "端子位": 6}
    return order.get(kind, 9), token
