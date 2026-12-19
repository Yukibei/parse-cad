from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from dxf_semantic.classify import (
    is_device_token,
    is_terminal_token,
    is_wire_token,
    normalize_token,
    terminal_parts,
)
from dxf_semantic.models import DrawingData, Point, ShapeItem, TextItem, WiringCandidate


@dataclass(frozen=True)
class Segment:
    handle: str
    layer: str
    start: Point
    end: Point
    length: float


@dataclass(frozen=True)
class ComponentHit:
    component_id: int
    distance: float
    layer: str
    handle: str


class SnapGraph:
    def __init__(self) -> None:
        self.parents: list[int] = []
        self.node_keys: dict[tuple[float, float], int] = {}

    def node(self, point: Point) -> int:
        key = (round(point.x, 1), round(point.y, 1))
        if key not in self.node_keys:
            self.node_keys[key] = len(self.parents)
            self.parents.append(len(self.parents))
        return self.node_keys[key]

    def root(self, node: int) -> int:
        parent = self.parents[node]
        if parent != node:
            parent = self.root(parent)
            self.parents[node] = parent
        return parent

    def union(self, left: int, right: int) -> None:
        root_left = self.root(left)
        root_right = self.root(right)
        if root_left != root_right:
            self.parents[root_right] = root_left


def topology_wiring(drawings: list[DrawingData], fallback: list[WiringCandidate], limit: int) -> list[WiringCandidate]:
    topology_rows: list[WiringCandidate] = []
    for drawing in drawings:
        topology_rows.extend(drawing_topology_wiring(drawing))
    return dedupe_wiring(topology_rows + fallback, limit)


def drawing_topology_wiring(drawing: DrawingData) -> list[WiringCandidate]:
    segments = collect_segments(drawing.shapes)
    if not segments:
        return []
    segment_components = segment_component_map(segments)
    devices = [item for item in drawing.texts if is_device_token(item.text)]
    terminals = [item for item in devices if is_terminal_token(item.text) and "-" in normalize_token(item.text)]
    wires = [item for item in drawing.texts if is_wire_token(item.text)]
    device_hits = {item.handle: nearby_components(item.point, segments, segment_components, 20.0, 6) for item in devices}
    wire_hits = {item.handle: nearby_components(item.point, segments, segment_components, 12.0, 4) for item in wires}
    terminal_hits = {item.handle: nearby_components(item.point, segments, segment_components, 18.0, 6) for item in terminals}
    rows: list[WiringCandidate] = []
    for terminal in terminals:
        terminal_cids = hit_ids(terminal_hits.get(terminal.handle, []))
        if not terminal_cids:
            continue
        for wire in wires:
            if distance(terminal.point, wire.point) > 42.0:
                continue
            shared = terminal_cids & hit_ids(wire_hits.get(wire.handle, []))
            if not shared:
                continue
            target = topology_target(wire, terminal, shared, devices, device_hits)
            rows.append(topology_candidate(terminal, wire, target, shared, terminal_hits, wire_hits))
    return rows


def collect_segments(shapes: list[ShapeItem]) -> list[Segment]:
    rows: list[Segment] = []
    for shape in shapes:
        if shape.entity_type == "LINE" and len(shape.points) >= 2:
            rows.extend(segment_from_points(shape, [shape.points[0], shape.points[1]]))
        elif shape.entity_type in {"LWPOLYLINE", "POLYLINE"} and len(shape.points) >= 2:
            rows.extend(segment_from_points(shape, shape.points))
    return [item for item in rows if 0.8 <= item.length <= 140.0]


def segment_from_points(shape: ShapeItem, points: list[Point]) -> list[Segment]:
    rows: list[Segment] = []
    for index in range(len(points) - 1):
        start = points[index]
        end = points[index + 1]
        length = distance(start, end)
        rows.append(Segment(handle=f"{shape.handle}:{index}", layer=shape.layer, start=start, end=end, length=length))
    return rows


def segment_component_map(segments: list[Segment]) -> dict[str, int]:
    graph = SnapGraph()
    endpoint_nodes: list[tuple[str, int, int]] = []
    for segment in segments:
        left = graph.node(segment.start)
        right = graph.node(segment.end)
        graph.union(left, right)
        endpoint_nodes.append((segment.handle, left, right))
    return {handle: graph.root(left) for handle, left, _ in endpoint_nodes}


def nearby_components(
    point: Point,
    segments: list[Segment],
    segment_components: dict[str, int],
    radius: float,
    limit: int,
) -> list[ComponentHit]:
    hits: list[ComponentHit] = []
    seen: set[int] = set()
    for segment in segments:
        dist = point_segment_distance(point, segment.start, segment.end)
        if dist > radius:
            continue
        component_id = segment_components[segment.handle]
        if component_id in seen:
            continue
        seen.add(component_id)
        hits.append(ComponentHit(component_id=component_id, distance=dist, layer=segment.layer, handle=segment.handle))
    hits.sort(key=lambda item: item.distance)
    return hits[:limit]


def topology_target(
    wire: TextItem,
    terminal: TextItem,
    shared: set[int],
    devices: list[TextItem],
    device_hits: dict[str, list[ComponentHit]],
) -> TextItem | None:
    options: list[tuple[float, TextItem]] = []
    terminal_token = normalize_token(terminal.text)
    for device in devices:
        token = normalize_token(device.text)
        if device.handle == terminal.handle or token == terminal_token:
            continue
        if is_terminal_token(token) and "-" in token:
            continue
        if not shared.intersection(hit_ids(device_hits.get(device.handle, []))):
            continue
        options.append((distance(wire.point, device.point) + distance(terminal.point, device.point) * 0.25, device))
    options.sort(key=lambda item: item[0])
    return options[0][1] if options else None


def topology_candidate(
    terminal: TextItem,
    wire: TextItem,
    target: TextItem | None,
    shared: set[int],
    terminal_hits: dict[str, list[ComponentHit]],
    wire_hits: dict[str, list[ComponentHit]],
) -> WiringCandidate:
    block, pin = terminal_parts(terminal.text)
    side = "左侧" if wire.point.x < terminal.point.x - 1 else "右侧"
    terminal_dist = best_shared_distance(terminal_hits.get(terminal.handle, []), shared)
    wire_dist = best_shared_distance(wire_hits.get(wire.handle, []), shared)
    target_device = normalize_token(target.text) if target else ""
    confidence = round(min(0.96, 0.82 + (0.06 if target else 0.0) - min(0.12, (terminal_dist + wire_dist) / 120.0)), 3)
    evidence = f"拓扑吸附：端子({terminal.handle})、线号({wire.handle}) 同属线段连通分量 {','.join(map(str, sorted(shared)[:3]))}"
    return WiringCandidate(
        terminal_block=block,
        terminal_index=pin,
        side=side,
        wire_type="拓扑吸附",
        wire_no=normalize_token(wire.text),
        start_device=normalize_token(terminal.text),
        start_pin=pin,
        target_device=target_device,
        target_pin="",
        source_file=terminal.file,
        source_layer=f"{terminal.layer}/{wire.layer}",
        evidence=evidence,
        confidence=confidence,
    )


def dedupe_wiring(rows: list[WiringCandidate], limit: int) -> list[WiringCandidate]:
    best: dict[tuple[str, str, str, str, str], WiringCandidate] = {}
    for row in rows:
        key = (row.source_file, row.terminal_block, row.terminal_index, row.side, row.wire_no)
        current = best.get(key)
        if current is None or row_rank(row) > row_rank(current):
            best[key] = row
    result = sorted(best.values(), key=lambda item: (item.wire_type != "拓扑吸附", -item.confidence, item.source_file, item.terminal_block, item.terminal_index))
    return result[:limit]


def row_rank(row: WiringCandidate) -> tuple[int, int, float]:
    return (1 if row.wire_type == "拓扑吸附" else 0, 1 if row.target_device else 0, row.confidence)


def hit_ids(hits: list[ComponentHit]) -> set[int]:
    return {item.component_id for item in hits}


def best_shared_distance(hits: list[ComponentHit], shared: set[int]) -> float:
    values = [item.distance for item in hits if item.component_id in shared]
    return min(values) if values else 20.0


def point_segment_distance(point: Point, start: Point, end: Point) -> float:
    dx = end.x - start.x
    dy = end.y - start.y
    length_sq = dx * dx + dy * dy
    if length_sq <= 1e-9:
        return distance(point, start)
    t = max(0.0, min(1.0, ((point.x - start.x) * dx + (point.y - start.y) * dy) / length_sq))
    projection = Point(start.x + t * dx, start.y + t * dy)
    return distance(point, projection)


def distance(left: Point, right: Point) -> float:
    return math.hypot(left.x - right.x, left.y - right.y)
