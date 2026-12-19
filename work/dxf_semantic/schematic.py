"""XLA 原理图解析：电气节点拓扑 + 文字吸附。

图面事实：
- 每个符号单元左下有器件主名（rot90），其正下方有型号文字（SD-xxx，rot0）；
  FDRR 等无型号器件以「全图唯一出现」兜底判定主名；
- 触点符号处线段断开，因此**连通分量即电气节点**（触点一侧的引线网络）；
- 横向母线与竖向引线为 T 型相接（端点落在对方线段中部），须做 T 接合并；
- 触点号文字（rot0）位于触点断口旁，两侧引线各属一个节点，向两个最近节点吸附；
- 节点上的 rot90 文字：TB/XSP 去向标注、线号（175E2/100N1）。

输出：
- SchematicNode：节点聚合（器件触点端、TB/XSP 去向、线号）；
- DeviceModel：器件型号表（用户核心诉求「组件型号」）。
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass

from dxf_semantic.models import DrawingData, Point
from dxf_semantic.tables import Cell, cells_of, norm_device

PIN_TEXT_RE = re.compile(r"^(?:A\d|\d{1,2})$")
DEVICE_NAME_RE = re.compile(r"^(?:CIBMK\d+|CIWPMK\d+|SHTK\d+|AHeK|FDRR)$", re.IGNORECASE)
TARGET_RE = re.compile(r"^(?:TB\d+(?:-\d+)?|XSP\d+(?:[：:]\d+)?)$", re.IGNORECASE)
WIRE_NO_RE = re.compile(r"^[+-]?[A-Z0-9]{2,10}$")

SNAP = 0.6
T_JOIN_EPS = 0.35
PIN_ATTACH_RADIUS = 6.0
TEXT_ATTACH_RADIUS = 6.0
UNIT_WIDTH = 96.0
UNIT_HEIGHT = 42.0


@dataclass(frozen=True)
class PinEnd:
    device: str
    pin: str
    direction: str


@dataclass(frozen=True)
class SchematicNode:
    node_id: int
    pin_ends: tuple[PinEnd, ...]
    targets: tuple[str, ...]
    wire_nos: tuple[str, ...]
    # 段级绑定：线号/去向 → 其吸附段附近最近的已认领触点（解决分量过度合并的归属歧义）
    wire_pin_map: tuple[tuple[str, PinEnd], ...] = ()
    target_pin_map: tuple[tuple[str, PinEnd], ...] = ()


@dataclass(frozen=True)
class DeviceModel:
    device: str
    model: str
    source_file: str


@dataclass(frozen=True)
class Segment:
    start: Point
    end: Point


class UnionFind:
    def __init__(self) -> None:
        self.parent: list[int] = []

    def make(self) -> int:
        self.parent.append(len(self.parent))
        return len(self.parent) - 1

    def find(self, index: int) -> int:
        parent = self.parent[index]
        if parent != index:
            parent = self.find(parent)
            self.parent[index] = parent
        return parent

    def union(self, left: int, right: int) -> None:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root != right_root:
            self.parent[right_root] = left_root


def parse_schematic(drawing: DrawingData) -> tuple[list[SchematicNode], list[DeviceModel]]:
    cells = cells_of(drawing)
    rotations = {item.handle: item.rotation for item in drawing.texts}

    units = locate_units(cells, rotations)
    models = [DeviceModel(device=d, model=m, source_file=drawing.file) for d, (m, _) in sorted(units.items()) if m]

    segments = collect_segments(drawing)
    component = build_components_map(segments)

    # 竖直引线段：触点引线的电气载体（符号内部斜线/框线不参与触点归属）
    vertical = [
        (index, seg)
        for index, seg in enumerate(segments)
        if abs(seg.start.x - seg.end.x) < 0.5 and abs(seg.start.y - seg.end.y) >= 3.0
    ]

    def nearest_segment(x: float, y: float, radius: float) -> int | None:
        """文字吸附只认竖直引线段：横向母线/组边框（矩形框线）不携带触点语义。"""
        best: tuple[float, int] | None = None
        for index, seg in vertical:
            dist = point_segment_distance(x, y, seg.start, seg.end)
            if dist <= radius and (best is None or dist < best[0]):
                best = (dist, index)
        return best[1] if best is not None else None

    node_pins: dict[int, list[PinEnd]] = defaultdict(list)
    node_targets: dict[int, set[str]] = defaultdict(set)
    node_wires: dict[int, set[str]] = defaultdict(set)
    seg_claims: dict[int, PinEnd] = {}
    # 触点文字 handle → 该文字认领的段（fallback x 对齐绑定用）
    claims_of_pin: dict[str, list[tuple[int, PinEnd]]] = defaultdict(list)

    unit_boxes = [(device, cell) for device, (_, cell) in units.items()]
    pin_cells = [
        c
        for c in cells
        if PIN_TEXT_RE.match(c.text) and abs(rotations.get(c.handle) or 0.0) < 5.0 and owner_unit(unit_boxes, c) is not None
    ]
    # 引线段认领最近的触点文字（段的两端取更近者，d≤8）
    for index, seg in vertical:
        best: tuple[float, Cell] | None = None
        for cell in pin_cells:
            dist = min(
                math.hypot(cell.x - seg.start.x, cell.y - seg.start.y),
                math.hypot(cell.x - seg.end.x, cell.y - seg.end.y),
                point_segment_distance(cell.x, cell.y, seg.start, seg.end),
            )
            if dist <= 8.0 and (best is None or dist < best[0]):
                best = (dist, cell)
        if best is None:
            continue
        cell = best[1]
        owner = owner_unit(unit_boxes, cell)
        device, unit_cell = owner
        direction = "上" if cell.y >= unit_cell.y + 9.0 else "下"
        claim = PinEnd(device=device, pin=cell.text, direction=direction)
        node_pins[component[index]].append(claim)
        seg_claims[index] = claim
        claims_of_pin[cell.handle].append((index, claim))

    def bound_pin(node: int, x: float, y: float) -> PinEnd | None:
        """文字在其所属分量内绑定「距文字最近的已认领段」的触点。"""
        best: tuple[float, PinEnd] | None = None
        for index, claim in seg_claims.items():
            if component[index] != node:
                continue
            seg = segments[index]
            dist = point_segment_distance(x, y, seg.start, seg.end)
            if best is None or dist < best[0]:
                best = (dist, claim)
        return best[1] if best is not None else None

    node_wire_pin: dict[int, list[tuple[str, PinEnd]]] = defaultdict(list)
    node_target_pin: dict[int, list[tuple[str, PinEnd]]] = defaultdict(list)

    def fallback_bind(cell: Cell) -> tuple[int, PinEnd] | None:
        """底部/顶部悬空标注：x 对齐最近触点文字，绑定其对应方向引线段的分量。"""
        best: tuple[float, float, Cell] | None = None
        for pin_cell in pin_cells:
            dx = abs(pin_cell.x - cell.x)
            dy = abs(pin_cell.y - cell.y)
            if dx < 6.5 and 0.5 < dy < 48.0 and (best is None or (dx, dy) < (best[0], best[1])):
                best = (dx, dy, pin_cell)
        if best is None:
            return None
        pin_cell = best[2]
        below = cell.y < pin_cell.y
        options = claims_of_pin.get(pin_cell.handle, [])
        if not options:
            return None
        directional = [
            (index, claim)
            for index, claim in options
            if ((segments[index].start.y + segments[index].end.y) / 2 < pin_cell.y) == below
        ]
        index, claim = (directional or options)[0]
        return component[index], claim

    for cell in cells:
        token = norm_device(cell.text)
        if PIN_TEXT_RE.match(cell.text):
            continue
        is_main_name = any(main.handle == cell.handle for _, main in unit_boxes)
        if is_main_name:
            continue
        is_target = bool(TARGET_RE.match(token) or DEVICE_NAME_RE.match(token))
        is_wire = bool(WIRE_NO_RE.match(cell.text)) and not is_target
        if is_wire and cell.text.isdigit() and len(cell.text) >= 5:
            is_wire = False  # 组参数标注（如 10010），项目线号纯数字不超过 4 位
        if not is_target and not is_wire:
            continue
        seg_index = nearest_segment(cell.x, cell.y, TEXT_ATTACH_RADIUS)
        if seg_index is not None:
            node = component[seg_index]
            pin = bound_pin(node, cell.x, cell.y)
        else:
            bound = fallback_bind(cell)
            if bound is None:
                continue
            node, pin = bound
        if is_target:
            node_targets[node].add(token)
            if pin is not None and token != pin.device:
                node_target_pin[node].append((token, pin))
        else:
            node_wires[node].add(cell.text)
            if pin is not None:
                node_wire_pin[node].append((cell.text, pin))

    nodes: list[SchematicNode] = []
    for node in set(node_pins) | set(node_targets) | set(node_wires):
        pins = dedupe_pins(node_pins.get(node, []))
        if not pins:
            continue
        nodes.append(
            SchematicNode(
                node_id=node,
                pin_ends=tuple(pins),
                targets=tuple(sorted(node_targets.get(node, set()))),
                wire_nos=tuple(sorted(node_wires.get(node, set()))),
                wire_pin_map=tuple(node_wire_pin.get(node, [])),
                target_pin_map=tuple(node_target_pin.get(node, [])),
            )
        )
    return nodes, models


def locate_units(cells: list[Cell], rotations: dict[str, float]) -> dict[str, tuple[str, Cell]]:
    """主名定位：SD- 型号文字上方最近的 rot90 器件名；无型号器件按全图唯一出现兜底。"""
    rot90_names = [
        c
        for c in cells
        if DEVICE_NAME_RE.match(norm_device(c.text)) and abs(abs(rotations.get(c.handle) or 0.0) - 90.0) < 5.0
    ]
    model_cells = [c for c in cells if c.text.strip().upper().startswith("SD-") and abs(rotations.get(c.handle) or 0.0) < 5.0]
    units: dict[str, tuple[str, Cell]] = {}
    for model in model_cells:
        candidates = [
            c
            for c in rot90_names
            if abs(c.x - model.x) < 16.0 and 0.0 < c.y - model.y < 22.0
        ]
        if not candidates:
            continue
        main = min(candidates, key=lambda c: c.y - model.y)
        units.setdefault(norm_device(main.text), (model.text.strip(), main))
    counts: dict[str, list[Cell]] = defaultdict(list)
    for cell in rot90_names:
        counts[norm_device(cell.text)].append(cell)
    anchored_ys = [main.y for _, (_, main) in units.items()]
    for device, occurrences in counts.items():
        if device in units:
            continue
        if len(occurrences) == 1:
            units[device] = ("", occurrences[0])
            continue
        # 多次出现的无型号器件（如 FDRR）：主名 = 与任一已锚定主名同排（y 差 < 6）的那次出现
        in_band = [c for c in occurrences if any(abs(c.y - y) < 6.0 for y in anchored_ys)]
        if len(in_band) == 1:
            units[device] = ("", in_band[0])
    return units


def owner_unit(unit_boxes: list[tuple[str, Cell]], cell: Cell) -> tuple[str, Cell] | None:
    best: tuple[float, str, Cell] | None = None
    for device, main in unit_boxes:
        if main.x - 8 <= cell.x <= main.x + UNIT_WIDTH and main.y - 4 <= cell.y <= main.y + UNIT_HEIGHT:
            dist = math.hypot(cell.x - main.x, cell.y - main.y)
            if best is None or dist < best[0]:
                best = (dist, device, main)
    if best is None:
        return None
    return best[1], best[2]


def collect_segments(drawing: DrawingData) -> list[Segment]:
    segments: list[Segment] = []
    for shape in drawing.shapes:
        if shape.entity_type not in {"LINE", "LWPOLYLINE", "POLYLINE"}:
            continue
        for index in range(len(shape.points) - 1):
            start, end = shape.points[index], shape.points[index + 1]
            if 0.2 <= math.hypot(end.x - start.x, end.y - start.y) <= 400.0:
                segments.append(Segment(start=start, end=end))
    return segments


def build_components_map(segments: list[Segment]) -> list[int]:
    """端点 snap 合并 + T 接合并（端点落在另一线段中部）。"""
    graph = UnionFind()
    seg_nodes = [graph.make() for _ in segments]
    point_index: dict[tuple[float, float], int] = {}

    def snap_key(point: Point) -> tuple[float, float]:
        return (round(point.x / SNAP) * SNAP, round(point.y / SNAP) * SNAP)

    for index, seg in enumerate(segments):
        for point in (seg.start, seg.end):
            key = snap_key(point)
            if key in point_index:
                graph.union(seg_nodes[index], point_index[key])
            else:
                point_index[key] = seg_nodes[index]

    # T 接：线段端点落在其他线段中部。网格加速：按端点粗网格找邻近线段。
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    cell_size = 8.0
    for index, seg in enumerate(segments):
        min_x, max_x = sorted((seg.start.x, seg.end.x))
        min_y, max_y = sorted((seg.start.y, seg.end.y))
        for gx in range(int(min_x // cell_size), int(max_x // cell_size) + 1):
            for gy in range(int(min_y // cell_size), int(max_y // cell_size) + 1):
                grid[(gx, gy)].append(index)
    for index, seg in enumerate(segments):
        for point in (seg.start, seg.end):
            key = (int(point.x // cell_size), int(point.y // cell_size))
            for other in grid.get(key, []):
                if other == index:
                    continue
                other_seg = segments[other]
                if point_segment_distance(point.x, point.y, other_seg.start, other_seg.end) <= T_JOIN_EPS:
                    graph.union(seg_nodes[index], seg_nodes[other])
    return [graph.find(node) for node in seg_nodes]


def dedupe_pins(pins: list[PinEnd]) -> list[PinEnd]:
    seen: set[tuple[str, str]] = set()
    result: list[PinEnd] = []
    for pin in pins:
        key = (pin.device, pin.pin)
        if key in seen:
            continue
        seen.add(key)
        result.append(pin)
    return result


def point_segment_distance(x: float, y: float, start: Point, end: Point) -> float:
    dx = end.x - start.x
    dy = end.y - start.y
    length_sq = dx * dx + dy * dy
    if length_sq <= 1e-9:
        return math.hypot(x - start.x, y - start.y)
    t = max(0.0, min(1.0, ((x - start.x) * dx + (y - start.y) * dy) / length_sq))
    return math.hypot(x - (start.x + t * dx), y - (start.y + t * dy))


# ---------------------------------------------------------------------------
# 富集：用原理图节点补全表格记录的器件侧脚位，并生成双向印证的器件互连线
# ---------------------------------------------------------------------------

from dxf_semantic.models import FullWire  # noqa: E402


def enrich_with_schematic(
    full_wires: list[FullWire],
    nodes: list[SchematicNode],
    source_file: str,
) -> tuple[list[FullWire], list[FullWire], list[str]]:
    """返回 (补全后的原表格行, 新增互连线行, 备注消息)。"""
    notes: list[str] = []

    # 段级索引：(器件, 线号) -> 绑定触点；(器件, TB去向) -> 绑定触点
    pin_by_dev_wire: dict[tuple[str, str], set[PinEnd]] = defaultdict(set)
    pin_by_dev_target: dict[tuple[str, str], set[PinEnd]] = defaultdict(set)
    for node in nodes:
        for wire_no, pin in node.wire_pin_map:
            pin_by_dev_wire[(pin.device, wire_no)].add(pin)
        for target, pin in node.target_pin_map:
            pin_by_dev_target[(pin.device, target)].add(pin)
        # 节点级兜底：无段级绑定时用节点唯一触点
        if len(node.pin_ends) == 1:
            pin = node.pin_ends[0]
            for wire_no in node.wire_nos:
                pin_by_dev_wire[(pin.device, wire_no)].add(pin)
            for target in node.targets:
                pin_by_dev_target[(pin.device, target)].add(pin)

    enriched: list[FullWire] = []
    filled = 0
    for wire in full_wires:
        if wire.status != "器件侧脚位待补" or wire.end_pin:
            enriched.append(wire)
            continue
        pins = set(pin_by_dev_wire.get((wire.end_device, wire.wire_no), set()))
        if not pins:
            target_token = f"{wire.start_device}-{wire.start_pin.lstrip('上')}" if wire.start_device == "TB5" else wire.start_device
            pins = set(pin_by_dev_target.get((wire.end_device, target_token), set()))
        unique = {(pin.pin, pin.direction) for pin in pins}
        if len(unique) == 1:
            pin_value, direction = next(iter(unique))
            enriched.append(
                FullWire(
                    wire_no=wire.wire_no,
                    start_device=wire.start_device,
                    start_pin=wire.start_pin,
                    start_direction=wire.start_direction,
                    end_device=wire.end_device,
                    end_pin=pin_value,
                    end_direction=direction,
                    wire_code=wire.wire_code,
                    wire_type=wire.wire_type,
                    note=wire.note,
                    sources=wire.sources + "+XLA原理图",
                    confidence=0.94,
                    status="原理图补全",
                    evidence=wire.evidence,
                )
            )
            filled += 1
        else:
            enriched.append(wire)
    notes.append(f"原理图补全器件侧脚位 {filled} 条")

    # 器件互连线：去向标注双向印证配对（段级绑定优先）
    half_links: list[tuple[str, str, str, str, str]] = []  # (devA, pinA, dirA, wire_no, devB)
    for node in nodes:
        wire_of_pin: dict[PinEnd, str] = {}
        for wire_no, pin in node.wire_pin_map:
            wire_of_pin.setdefault(pin, wire_no)
        pairs: list[tuple[str, PinEnd]] = [
            (target, pin) for target, pin in node.target_pin_map if DEVICE_NAME_RE.match(target)
        ]
        if not pairs and len(node.pin_ends) == 1:
            pin = node.pin_ends[0]
            pairs = [(t, pin) for t in node.targets if DEVICE_NAME_RE.match(t)]
            if len(node.wire_nos) == 1:
                wire_of_pin.setdefault(pin, node.wire_nos[0])
        for target, pin in pairs:
            wire_no = wire_of_pin.get(pin, "")
            half_links.append((pin.device, pin.pin, pin.direction, wire_no, norm_device(target)))

    used: set[int] = set()
    inter_wires: list[FullWire] = []
    seen_pairs: set[tuple] = set()

    def emit(dev_a: str, pin_a: str, dir_a: str, dev_b: str, pin_b: str, dir_b: str, wire_no: str, status: str) -> None:
        key = frozenset({(dev_a, pin_a), (dev_b, pin_b)}), wire_no
        if key in seen_pairs:
            return
        seen_pairs.add(key)
        first, second = sorted(((dev_a, pin_a, dir_a), (dev_b, pin_b, dir_b)))
        inter_wires.append(
            FullWire(
                wire_no=wire_no,
                start_device=first[0],
                start_pin=first[1],
                start_direction=first[2],
                end_device=second[0],
                end_pin=second[1],
                end_direction=second[2],
                wire_code="",
                wire_type="",
                note="",
                sources=status,
                confidence=0.9,
                status="原理图互证",
                evidence=source_file,
            )
        )

    for i, (dev_a, pin_a, dir_a, wire_no, dev_b) in enumerate(half_links):
        if i in used:
            continue
        for j in range(i + 1, len(half_links)):
            if j in used:
                continue
            dev_b2, pin_b, dir_b, wire_no_b, dev_a2 = half_links[j]
            if dev_b2 == dev_b and dev_a2 == dev_a and wire_no_b == wire_no and wire_no:
                used.add(i)
                used.add(j)
                emit(dev_a, pin_a, dir_a, dev_b, pin_b, dir_b, wire_no, "XLA原理图双向印证")
                break

    # 唯二绑定：同一线号全图恰好绑定两个触点（同器件跳线或跨器件级联），
    # 且这两个触点绑定上均无 TB/XSP 去向（有 TB 去向的是端子线，另行处理）→ 一根跳线
    wire_pin_all: dict[str, set[PinEnd]] = defaultdict(set)
    pin_has_tb: set[tuple[str, PinEnd]] = set()
    for node in nodes:
        for wire_no, pin in node.wire_pin_map:
            wire_pin_all[wire_no].add(pin)
        for target, pin in node.target_pin_map:
            if TARGET_RE.match(target):
                for wire_no, wire_pin in node.wire_pin_map:
                    if wire_pin == pin:
                        pin_has_tb.add((wire_no, pin))
    for wire_no, pins in wire_pin_all.items():
        active = [pin for pin in pins if (wire_no, pin) not in pin_has_tb]
        distinct = {(p.device, p.pin, p.direction) for p in active}
        if len(distinct) == 2:
            (dev_a, pin_a, dir_a), (dev_b, pin_b, dir_b) = sorted(distinct)
            emit(dev_a, pin_a, dir_a, dev_b, pin_b, dir_b, wire_no, "XLA原理图同线号唯二")

    # 单侧兜底：A 侧标注「去 B」且线号 wire 在 B 器件上恰好绑定一个触点 → 配对
    for i, (dev_a, pin_a, dir_a, wire_no, dev_b) in enumerate(half_links):
        if i in used or not wire_no:
            continue
        peer_pins = {p for p in wire_pin_all.get(wire_no, set()) if p.device == dev_b}
        if len(peer_pins) == 1:
            peer = next(iter(peer_pins))
            used.add(i)
            emit(dev_a, pin_a, dir_a, dev_b, peer.pin, peer.direction, wire_no, "XLA原理图单侧+线号印证")

    # 同器件三触点链（如 U106A3 在 CIBMK23 的 2/4/6）：按触点排序相邻配对
    for wire_no, pins in wire_pin_all.items():
        by_device: dict[str, set[PinEnd]] = defaultdict(set)
        for pin in pins:
            by_device[pin.device].add(pin)
        for device, device_pins in by_device.items():
            if len(device_pins) == 3 and all((wire_no, p) not in pin_has_tb for p in device_pins):
                ordered = sorted(device_pins, key=lambda p: (len(p.pin), p.pin))
                for left, right in zip(ordered, ordered[1:]):
                    emit(device, left.pin, left.direction, device, right.pin, right.direction, wire_no, "XLA原理图同器件链")

    # TB 单侧行：无表格锚的端子（TB1）——触点 + 线号 + TB 去向三证齐全时生成
    tb_rows: list[FullWire] = []
    for node in nodes:
        for target, pin in node.target_pin_map:
            if not re.match(r"^TB\d+$", target, re.IGNORECASE):
                continue
            wires_of = [w for w, p in node.wire_pin_map if p == pin]
            if len(wires_of) == 1:
                tb_rows.append(
                    FullWire(
                        wire_no=wires_of[0],
                        start_device=target.upper(),
                        start_pin="",
                        start_direction="",
                        end_device=pin.device,
                        end_pin=pin.pin,
                        end_direction=pin.direction,
                        wire_code="",
                        wire_type="",
                        note="",
                        sources="XLA原理图TB单侧",
                        confidence=0.85,
                        status="原理图单侧",
                        evidence=source_file,
                    )
                )
    inter_wires.extend(tb_rows)

    notes.append(f"原理图互证/跳线 {len(inter_wires)} 条")
    return enriched, inter_wires, notes
