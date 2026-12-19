from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    x: float
    y: float


@dataclass(frozen=True)
class Box:
    x0: float
    y0: float
    x1: float
    y1: float

    def pad(self, amount: float) -> "Box":
        return Box(self.x0 - amount, self.y0 - amount, self.x1 + amount, self.y1 + amount)

    def contains(self, point: Point) -> bool:
        return self.x0 <= point.x <= self.x1 and self.y0 <= point.y <= self.y1

    def intersects(self, other: "Box") -> bool:
        return not (self.x1 < other.x0 or other.x1 < self.x0 or self.y1 < other.y0 or other.y1 < self.y0)


@dataclass(frozen=True)
class TextItem:
    file: str
    handle: str
    layer: str
    text: str
    point: Point
    rotation: float
    entity_type: str


@dataclass(frozen=True)
class ShapeItem:
    file: str
    handle: str
    layer: str
    entity_type: str
    points: list[Point]
    bbox: Box
    radius: float
    start_angle: float
    end_angle: float


@dataclass(frozen=True)
class TitleField:
    file: str
    block_name: str
    tag: str
    value: str


@dataclass(frozen=True)
class DrawingData:
    file: str
    dxf_version: str
    texts: list[TextItem]
    shapes: list[ShapeItem]
    title_fields: list[TitleField]


@dataclass(frozen=True)
class ComponentCandidate:
    device: str
    kind: str
    object_scope: str
    bom_scope: str
    occurrence_count: int
    related_wire_count: int
    terminal_count: str
    source_files: str
    anchor_x: float
    anchor_y: float
    confidence: float
    style_source: str
    style_note: str
    style_image: str
    body_source: str
    body_note: str
    body_image: str


@dataclass(frozen=True)
class WiringCandidate:
    terminal_block: str
    terminal_index: str
    side: str
    wire_type: str
    wire_no: str
    start_device: str
    start_pin: str
    target_device: str
    target_pin: str
    source_file: str
    source_layer: str
    evidence: str
    confidence: float


@dataclass(frozen=True)
class SemanticSummary:
    source_file_count: int
    component_count: int
    wiring_count: int
    topology_wiring_count: int
    title_field_count: int
    average_confidence: float


@dataclass(frozen=True)
class HalfWire:
    """表格中一条连接记录的一个端点视角：锚器件的某端子经某线号去往对端。"""

    anchor_device: str
    anchor_pin: str
    wire_no: str
    peer_device: str
    peer_pin: str
    wire_code: str
    side: str
    direction: str
    note: str
    source_file: str
    source_table: str
    row_index: str
    evidence: str


@dataclass(frozen=True)
class FullWire:
    """融合后的完整一根线：两端器件/脚位 + 线号 + 线型。"""

    wire_no: str
    start_device: str
    start_pin: str
    start_direction: str
    end_device: str
    end_pin: str
    end_direction: str
    wire_code: str
    wire_type: str
    note: str
    sources: str
    confidence: float
    status: str
    evidence: str


@dataclass(frozen=True)
class MaterialItem:
    """连接器物料信息（插头/插座/模块/插针的厂商料号）。"""

    device: str
    part_role: str
    part_no: str
    spec: str
    source_file: str
