"""表格结构化重建：从 DXF 文字坐标确定性还原图纸中的配线表格。

三类表：
1. XLB 端子排表（横排）：表头「序号|线型|出线|线号‖线号|进线|线型」，
   表名（TB2-1 等）在表头上方，每行产出左（出线）右（进线）两条半线记录。
2. XLD 连接器表（横排）：表头「模块|插针号|线号|去向|备注」，
   表名（XSP101/102）在表头上方，每行一条半线记录；表区含 Harting 物料号。
3. XLC 竖排表：每列自上而下为「TB5 端子号 / 线号 / [去向器件] / XSP103：pin」，
   每列产出 1-3 条半线记录（含顶部「仅7车」特殊带）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from dxf_semantic.models import DrawingData, HalfWire, MaterialItem, TextItem
from dxf_semantic.wire_legend import is_wire_code

DEVICE_NAME_RE = re.compile(r"^(?:TB\d+(?:-\d+)?|XSP\d+|SHTK\d+|CIBMK\d+|CIWPMK\d+|AHeK|FDRR|接地座)$", re.IGNORECASE)
XSP_PIN_RE = re.compile(r"^(?P<dev>XSP\d+)[：:](?P<pin>\d+)$")
PART_NO_RE = re.compile(r"^09\s\d{2}\s\d{3}\s\d{4}(?:\d{2})?$")
PART_ROLE_RE = re.compile(r"^(插头|插座|公模块|母模块|公插针|母插针|模块针|插针|插孔)[：:]?$")
SECTION_RE = re.compile(r"^\d+(?:\.\d+)?mm²$")


@dataclass(frozen=True)
class Cell:
    x: float
    y: float
    text: str
    handle: str


def cells_of(drawing: DrawingData) -> list[Cell]:
    return [
        Cell(x=item.point.x, y=item.point.y, text=item.text.strip(), handle=item.handle)
        for item in drawing.texts
        if item.text.strip()
    ]


def clean_wire_code(value: str) -> str:
    """线型列偶有邻近杂质文字混入，仅保留 B 码 token。"""
    match = re.search(r"B\d+(?:\.\d+)?", value)
    return match.group(0) if match else value.strip()


def norm_device(value: str) -> str:
    return value.strip().replace("：", ":").replace(" ", "")


# ---------------------------------------------------------------------------
# XLB 端子排表
# ---------------------------------------------------------------------------

XLB_HEADER = ["序号", "线型", "出线", "线号", "线号", "进线", "线型"]
# 列边界相对「序号」表头 x 的偏移：(名称, 左界, 右界)
XLB_COLUMNS = [
    ("序号", -2.5, 3.0),
    ("左线型", 3.0, 10.5),
    ("出线器件", 10.5, 22.5),
    ("左线号", 22.5, 48.0),
    ("右线号", 48.0, 72.0),
    ("进线器件", 72.0, 88.5),
    ("右线型", 88.5, 112.0),
]
XLB_TABLE_HEIGHT = 100.0
XLB_ROW_OFFSET = 1.8  # 数据文字相对序号文字的 y 偏移
XLB_ROW_TOLERANCE = 4.4


def find_xlb_headers(cells: list[Cell]) -> list[Cell]:
    """按「序号」锚点验证同 y 是否有完整 7 列表头。"""
    headers: list[Cell] = []
    for cell in cells:
        if cell.text != "序号":
            continue
        same_row = sorted(
            [c for c in cells if abs(c.y - cell.y) < 1.5 and cell.x - 1 <= c.x <= cell.x + 112],
            key=lambda c: c.x,
        )
        if [c.text for c in same_row[:7]] == XLB_HEADER:
            headers.append(cell)
    return headers


def parse_terminal_tables(drawing: DrawingData) -> list[HalfWire]:
    cells = cells_of(drawing)
    wires: list[HalfWire] = []
    for header in find_xlb_headers(cells):
        table_name = find_table_name(cells, header, r"^TB\d+(?:-\d+)?$", x_span=(-5.0, 115.0), y_span=(1.5, 14.0))
        body = [
            c
            for c in cells
            if header.x - 3 <= c.x <= header.x + 112 and header.y - XLB_TABLE_HEIGHT < c.y < header.y - 0.5
        ]
        anchors = sorted(
            [c for c in body if column_of(c.x - header.x, XLB_COLUMNS) == "序号" and c.text.isdigit()],
            key=lambda c: -c.y,
        )
        rows = assign_rows(body, anchors, XLB_ROW_OFFSET, XLB_ROW_TOLERANCE)
        for anchor, row_cells in rows:
            values = row_values(row_cells, header.x, XLB_COLUMNS)
            left_no, left_dev = values.get("左线号", ""), values.get("出线器件", "")
            right_no, right_dev = values.get("右线号", ""), values.get("进线器件", "")
            left_code = clean_wire_code(values.get("左线型", ""))
            right_code = clean_wire_code(values.get("右线型", ""))
            common = dict(
                anchor_device=table_name,
                anchor_pin=anchor.text,
                direction="",
                note="",
                source_file=drawing.file,
                source_table=f"{table_name}端子排表",
                row_index=anchor.text,
            )
            if left_no or left_dev:
                wires.append(
                    HalfWire(
                        wire_no=left_no,
                        peer_device=norm_device(left_dev),
                        peer_pin="",
                        wire_code=left_code,
                        side="左",
                        evidence=f"row@{anchor.handle}",
                        **common,
                    )
                )
            if right_no or right_dev:
                wires.append(
                    HalfWire(
                        wire_no=right_no,
                        peer_device=norm_device(right_dev),
                        peer_pin="",
                        wire_code=right_code,
                        side="右",
                        evidence=f"row@{anchor.handle}",
                        **common,
                    )
                )
    return wires


# ---------------------------------------------------------------------------
# XLD 连接器表（XSP101/102）与物料号
# ---------------------------------------------------------------------------

XLD_HEADER = ["模块", "插针号", "线号", "去向", "备注"]
XLD_COLUMNS = [
    ("模块", -1.0, 4.0),
    ("插针号", 4.0, 8.0),
    ("线号", 8.0, 17.0),
    ("去向", 17.0, 30.0),
    ("线径", 30.0, 45.0),
]
XLD_TABLE_HEIGHT = 200.0


def find_xld_headers(cells: list[Cell]) -> list[Cell]:
    headers: list[Cell] = []
    for cell in cells:
        if cell.text != "模块":
            continue
        same_row = sorted(
            [c for c in cells if abs(c.y - cell.y) < 1.5 and cell.x - 1 <= c.x <= cell.x + 45],
            key=lambda c: c.x,
        )
        if [c.text for c in same_row[:5]] == XLD_HEADER:
            headers.append(cell)
    return headers


def parse_connector_tables(drawing: DrawingData) -> tuple[list[HalfWire], list[MaterialItem]]:
    cells = cells_of(drawing)
    wires: list[HalfWire] = []
    materials: list[MaterialItem] = []
    headers = find_xld_headers(cells)
    for header in headers:
        table_name = find_table_name(cells, header, r"^XSP\d+$", x_span=(-5.0, 60.0), y_span=(1.5, 12.0))
        body = [
            c
            for c in cells
            if header.x - 3 <= c.x <= header.x + 45 and header.y - XLD_TABLE_HEIGHT < c.y < header.y - 0.5
        ]
        anchors = sorted(
            [c for c in body if column_of(c.x - header.x, XLD_COLUMNS) == "插针号" and c.text.isdigit()],
            key=lambda c: -c.y,
        )
        module_letters = sorted(
            [c for c in body if column_of(c.x - header.x, XLD_COLUMNS) == "模块" and re.match(r"^[A-Z]$", c.text)],
            key=lambda c: -c.y,
        )
        segments = split_pin_segments(anchors)
        rows = assign_rows(body, anchors, 0.0, 1.6)
        row_map = {anchor.handle: row_cells for anchor, row_cells in rows}
        for segment in segments:
            letter = segment_module_letter(segment, module_letters)
            for anchor in segment:
                values = row_values(row_map.get(anchor.handle, []), header.x, XLD_COLUMNS)
                wire_no = values.get("线号", "")
                peer = values.get("去向", "")
                if not wire_no and not peer:
                    continue
                pin = f"{letter}{anchor.text}" if letter else anchor.text
                wires.append(
                    HalfWire(
                        anchor_device=table_name,
                        anchor_pin=pin,
                        wire_no=wire_no,
                        peer_device=norm_device(peer),
                        peer_pin="",
                        wire_code=values.get("线径", ""),
                        side="",
                        direction="",
                        note="",
                        source_file=drawing.file,
                        source_table=f"{table_name}插针表",
                        row_index=pin,
                        evidence=f"row@{anchor.handle}",
                    )
                )
        materials.extend(collect_materials(cells, header, table_name, drawing.file))
    return wires, dedupe_materials(materials)


def split_pin_segments(anchors: list[Cell]) -> list[list[Cell]]:
    """插针号自上而下递增，数字回落（如 8 后出现 1）即进入新模块段。"""
    segments: list[list[Cell]] = []
    current: list[Cell] = []
    previous = 0
    for anchor in anchors:
        value = int(anchor.text)
        if current and value <= previous:
            segments.append(current)
            current = []
        current.append(anchor)
        previous = value
    if current:
        segments.append(current)
    return segments


def segment_module_letter(segment: list[Cell], letters: list[Cell]) -> str:
    """段的模块字母 = 落在段 y 范围（放宽半行）内的模块列字母。"""
    top = segment[0].y + 2.5
    bottom = segment[-1].y - 2.5
    for letter in letters:
        if bottom <= letter.y <= top:
            return letter.text
    return ""


def dedupe_materials(items: list[MaterialItem]) -> list[MaterialItem]:
    seen: set[tuple[str, str, str]] = set()
    result: list[MaterialItem] = []
    for item in items:
        key = (item.device, item.part_role, item.part_no)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def collect_materials(cells: list[Cell], header: Cell, table_name: str, file: str) -> list[MaterialItem]:
    """收集表区内「角色词 + 09 xx xxx xxxx 料号」及截面积说明。"""
    region = [
        c
        for c in cells
        if header.x - 8 <= c.x <= header.x + 70 and header.y - XLD_TABLE_HEIGHT < c.y < header.y + 12
    ]
    items: list[MaterialItem] = []
    for cell in region:
        if not PART_NO_RE.match(cell.text):
            continue
        role = ""
        best = 1e9
        for other in region:
            if PART_ROLE_RE.match(other.text) and abs(other.y - cell.y) < 2.0 and other.x < cell.x:
                dist = cell.x - other.x
                if dist < best:
                    best = dist
                    role = other.text.rstrip("：:")
        spec = ""
        for other in region:
            if SECTION_RE.match(other.text) and abs(other.y - cell.y) < 3.0 and abs(other.x - cell.x) < 20:
                spec = other.text
                break
        items.append(MaterialItem(device=table_name, part_role=role, part_no=cell.text, spec=spec, source_file=file))
    return items


# ---------------------------------------------------------------------------
# XLC 竖排表（TB5 ↔ XSP103）
# ---------------------------------------------------------------------------

# 竖排文字（rot=90）各类元素相对端子号 x 的固定偏移（实测自 A 部主组）
XLC_OFFSET_WIRE = 2.9
XLC_OFFSET_DEVICE = 0.2
XLC_OFFSET_XSP = 5.9
XLC_X_TOLERANCE = 3.5


def parse_vertical_connector_map(drawing: DrawingData) -> list[HalfWire]:
    """以端子号带为中心逐列解析：pin 向下依次是线号、[器件]、XSP103：pin（底锚），
    pin 上方近处可能有「仅7车」顶锚 XSP103：pin。"""
    cells = cells_of(drawing)
    xsp_cells = [c for c in cells if XSP_PIN_RE.match(norm_device(c.text))]
    if not xsp_cells:
        return []
    sections = [c for c in cells if re.match(r"^[A-Z]部", c.text)]
    device_cells = [c for c in cells if DEVICE_NAME_RE.match(norm_device(c.text)) and not norm_device(c.text).startswith("TB5")]
    wires: list[HalfWire] = []
    pin_cells = pin_band_cells(cells)
    pin_handles = {c.handle for c in pin_cells}
    # 线号可为纯数字（175、802）或带正负号（+1001/-1001），排除端子号带成员与器件/线径文字
    wire_no_cells = [
        c
        for c in cells
        if re.match(r"^[+-]?[A-Z0-9]{2,10}$", c.text)
        and c.handle not in pin_handles
        and not DEVICE_NAME_RE.match(norm_device(c.text))
        and not is_wire_code(c.text)
    ]
    # 第一遍：解析每列的线号/器件/底锚
    columns: list[tuple[Cell, Cell, Cell | None, Cell | None]] = []
    bottom_handles: set[str] = set()
    for pin_cell in pin_cells:
        wire_cell = lowest_below(wire_no_cells, pin_cell.x + XLC_OFFSET_WIRE, pin_cell.y, max_dy=20.0)
        if wire_cell is None:
            continue
        bottom = lowest_below(xsp_cells, pin_cell.x + XLC_OFFSET_XSP, wire_cell.y, max_dy=70.0)
        device_cell = lowest_below(device_cells, pin_cell.x + XLC_OFFSET_DEVICE, wire_cell.y, max_dy=70.0)
        if device_cell is not None and bottom is not None and device_cell.y < bottom.y:
            device_cell = None
        columns.append((pin_cell, wire_cell, device_cell, bottom))
        if bottom is not None:
            bottom_handles.add(bottom.handle)
    # 第二遍：出线；顶锚排除已作底锚的 XSP 文字（补充带上方是主带底锚的情形）
    for pin_cell, wire_cell, device_cell, bottom in columns:
        top = highest_above(xsp_cells, pin_cell.x + XLC_OFFSET_XSP, pin_cell.y, max_dy=45.0)
        if top is not None and top.handle in bottom_handles:
            top = None
        section = nearest_section(sections, pin_cell.x, pin_cell.y)
        note = "仅7车" if section and "仅7车" in section.text else ""
        common = dict(
            anchor_device="TB5",
            anchor_pin=pin_cell.text,
            wire_no=wire_cell.text,
            source_file=drawing.file,
            source_table="TB5-XSP103对应图",
            row_index=pin_cell.text,
        )
        if bottom is not None:
            match = XSP_PIN_RE.match(norm_device(bottom.text))
            wires.append(
                HalfWire(
                    peer_device=match.group("dev"),
                    peer_pin=match.group("pin"),
                    wire_code="",
                    side="",
                    direction="",
                    note=note,
                    evidence=f"col@{bottom.handle}",
                    **common,
                )
            )
        if device_cell is not None:
            wires.append(
                HalfWire(
                    peer_device=norm_device(device_cell.text),
                    peer_pin="",
                    wire_code="",
                    side="",
                    direction="",
                    note=note,
                    evidence=f"col@{device_cell.handle}",
                    **common,
                )
            )
        if top is not None:
            top_match = XSP_PIN_RE.match(norm_device(top.text))
            wires.append(
                HalfWire(
                    anchor_device="TB5",
                    anchor_pin=f"上{pin_cell.text}",
                    wire_no=wire_cell.text,
                    peer_device=top_match.group("dev"),
                    peer_pin=top_match.group("pin"),
                    wire_code="",
                    side="",
                    direction="上",
                    note="仅7车",
                    source_file=drawing.file,
                    source_table="TB5-XSP103对应图",
                    row_index=pin_cell.text,
                    evidence=f"col-top@{top.handle}",
                )
            )
    return dedupe_half_wires(wires)


def dedupe_half_wires(wires: list[HalfWire]) -> list[HalfWire]:
    """「仅7车」小组会重复主组的底锚列，按连接四元组去重，普通记录优先。"""
    best: dict[tuple[str, str, str, str, str], HalfWire] = {}
    for wire in wires:
        key = (wire.anchor_device, wire.anchor_pin, wire.wire_no, wire.peer_device, wire.peer_pin)
        current = best.get(key)
        if current is None or (current.note == "仅7车" and wire.note == ""):
            best[key] = wire
    return list(best.values())


def pin_band_cells(cells: list[Cell]) -> list[Cell]:
    """端子号带：同一 y（±2）出现 ≥2 个纯数字文字成带。
    若带的正上方近处（dy<20）存在规模更大的数字带，则本带是线号带（如 802/803/804），排除。"""
    digits = [c for c in cells if c.text.isdigit()]
    bands: list[list[Cell]] = []
    used: set[str] = set()
    for cell in sorted(digits, key=lambda c: -c.y):
        if cell.handle in used:
            continue
        band = [c for c in digits if abs(c.y - cell.y) < 2.0 and c.handle not in used]
        for c in band:
            used.add(c.handle)
        if len(band) >= 2:
            bands.append(sorted(band, key=lambda c: c.x))
    result: list[Cell] = []
    for band in bands:
        band_y = band[0].y
        above = [other for other in bands if other is not band and 0 < other[0].y - band_y < 20.0 and len(other) > len(band)]
        if above:
            continue
        result.extend(band)
    return result


def lowest_below(cells: list[Cell], expect_x: float, y: float, max_dy: float) -> Cell | None:
    candidates = [c for c in cells if abs(c.x - expect_x) < XLC_X_TOLERANCE and y - max_dy < c.y < y - 0.5]
    if not candidates:
        return None
    return max(candidates, key=lambda c: c.y)


def highest_above(cells: list[Cell], expect_x: float, y: float, max_dy: float) -> Cell | None:
    candidates = [c for c in cells if abs(c.x - expect_x) < XLC_X_TOLERANCE and y + 0.5 < c.y < y + max_dy]
    if not candidates:
        return None
    return min(candidates, key=lambda c: c.y)


def nearest_section(sections: list[Cell], x: float, y: float) -> Cell | None:
    candidates = [c for c in sections if c.y > y - 3]
    if not candidates:
        return None
    return min(candidates, key=lambda c: (c.y - y) ** 2 * 0.2 + (c.x - x) ** 2)


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------


def find_table_name(cells: list[Cell], header: Cell, pattern: str, x_span: tuple[float, float], y_span: tuple[float, float]) -> str:
    regex = re.compile(pattern, re.IGNORECASE)
    candidates = [
        c
        for c in cells
        if regex.match(norm_device(c.text))
        and header.x + x_span[0] <= c.x <= header.x + x_span[1]
        and header.y + y_span[0] <= c.y <= header.y + y_span[1]
    ]
    if not candidates:
        return "未知表"
    return norm_device(min(candidates, key=lambda c: c.y - header.y).text)


def column_of(dx: float, columns: list[tuple[str, float, float]]) -> str:
    for name, left, right in columns:
        if left <= dx < right:
            return name
    return ""


def assign_rows(body: list[Cell], anchors: list[Cell], offset: float, tolerance: float) -> list[tuple[Cell, list[Cell]]]:
    """把表体文字按 y 分配到最近的行锚（数据文字 y ≈ 锚 y + offset）。"""
    rows: dict[str, list[Cell]] = {a.handle: [] for a in anchors}
    for cell in body:
        if cell in anchors:
            continue
        best_anchor = None
        best_delta = tolerance
        for anchor in anchors:
            delta = abs(cell.y - (anchor.y + offset))
            if delta < best_delta:
                best_delta = delta
                best_anchor = anchor
        if best_anchor is not None:
            rows[best_anchor.handle].append(cell)
    return [(a, rows[a.handle]) for a in anchors]


def row_values(row_cells: list[Cell], header_x: float, columns: list[tuple[str, float, float]]) -> dict[str, str]:
    values: dict[str, list[tuple[float, str]]] = {}
    for cell in row_cells:
        name = column_of(cell.x - header_x, columns)
        if name:
            values.setdefault(name, []).append((cell.x, cell.text))
    return {name: " ".join(text for _, text in sorted(items)) for name, items in values.items()}
