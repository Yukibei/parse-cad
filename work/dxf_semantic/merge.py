"""跨图融合：把三张表格图的半线记录 join 成一线一行的完整配线记录。

融合规则：
1. XLB 端子排表给出「TB2-x:pin ↔ 对端器件」+ 线号 + 线径码；
2. XLD 插针表给出「XSP101/102:模块pin ↔ 去向 TB2-x」+ 线号 + 线径码；
3. 两侧线号一致且 anchor/peer 互指 → 合成完整线（对端脚位补齐、线径互证）；
4. XLC 对应图给出「TB5:pin ↔ XSP103:pin」（脚位齐全）与「TB5:pin ↔ 器件」（器件侧脚位待补）；
5. 器件触点侧脚位在原理图（XLA）上，本层不猜，留空并记录到问题清单。
"""
from __future__ import annotations

from dataclasses import dataclass

from dxf_semantic.models import FullWire, HalfWire
from dxf_semantic.wire_legend import resolve_wire_type

# 项目器件代号表（对应验收表「器件代号」sheet；正面 x-x、反面 反x-x）
DEVICE_CODE = {
    "AHeK": "反1-1",
    "SHTK1": "反1-2",
    "SHTK2": "反1-3",
    "SHTK3": "反1-4",
    "FDRR": "反1-5",
    "CIBMK21": "1-1",
    "CIBMK22": "1-2",
    "CIBMK23": "1-3",
    "CIBMK31": "1-4",
    "CIBMK32": "1-5",
    "CIBMK33": "2-1",
    "CIBMK1": "2-2",
    "CIWPMK1": "2-3",
}


@dataclass(frozen=True)
class Issue:
    kind: str
    message: str
    wire_no: str
    source: str


def is_terminal(device: str) -> bool:
    return device.upper().startswith("TB")


def is_connector(device: str) -> bool:
    return device.upper().startswith("XSP")


def device_code(device: str) -> str:
    return DEVICE_CODE.get(device, device)


def merge_half_wires(half_wires: list[HalfWire], legend: dict[str, str]) -> tuple[list[FullWire], list[Issue]]:
    issues: list[Issue] = []
    used: set[int] = set()
    full: list[FullWire] = []

    terminal_side = [w for w in half_wires if is_terminal(w.anchor_device)]
    connector_side = [w for w in half_wires if is_connector(w.anchor_device)]

    # 连接器侧半线按 (线号, 去向器件) 建索引，供端子侧 join
    connector_index: dict[tuple[str, str], list[int]] = {}
    for idx, wire in enumerate(connector_side):
        connector_index.setdefault((wire.wire_no, wire.peer_device), []).append(idx)

    for wire in terminal_side:
        peer_pin = wire.peer_pin
        wire_code = wire.wire_code
        sources = {wire.source_table}
        confidence = 0.85
        status = "单侧记录"
        if is_connector(wire.peer_device) and not peer_pin:
            key = (wire.wire_no, wire.anchor_device)
            matches = [i for i in connector_index.get(key, []) if i not in used]
            if matches:
                match_idx = matches[0]
                used.add(match_idx)
                matched = connector_side[match_idx]
                peer_pin = matched.anchor_pin
                sources.add(matched.source_table)
                confidence = 0.97
                status = "两侧互证"
                if wire_code and matched.wire_code and wire_code != matched.wire_code:
                    issues.append(
                        Issue(
                            kind="线径不一致",
                            message=f"{wire.anchor_device}:{wire.anchor_pin} {wire.wire_no} 端子侧 {wire_code} vs 连接器侧 {matched.wire_code}",
                            wire_no=wire.wire_no,
                            source=f"{wire.source_table}+{matched.source_table}",
                        )
                    )
                wire_code = wire_code or matched.wire_code
            else:
                issues.append(
                    Issue(
                        kind="连接器侧未互证",
                        message=f"{wire.anchor_device}:{wire.anchor_pin} 线号 {wire.wire_no} 去 {wire.peer_device}，插针表中未找到对应行",
                        wire_no=wire.wire_no,
                        source=wire.source_table,
                    )
                )
        elif wire.peer_pin:
            confidence = 0.95
            status = "表内完整"
        if not is_connector(wire.peer_device) and not peer_pin:
            status = status if status != "单侧记录" else "器件侧脚位待补"
            issues.append(
                Issue(
                    kind="器件侧脚位缺失",
                    message=f"{wire.anchor_device}:{wire.anchor_pin} 线号 {wire.wire_no} 去 {wire.peer_device}，触点号需原理图或人工确认",
                    wire_no=wire.wire_no,
                    source=wire.source_table,
                )
            )
        full.append(build_full_wire(wire, peer_pin, wire_code, legend, sources, confidence, status))

    # 连接器侧剩余（未被端子侧 join 的）也要出行：可能对端不是 TB（或端子表缺行）
    for idx, wire in enumerate(connector_side):
        if idx in used:
            continue
        sources = {wire.source_table}
        if is_terminal(wire.peer_device):
            issues.append(
                Issue(
                    kind="端子侧未互证",
                    message=f"{wire.anchor_device}:{wire.anchor_pin} 线号 {wire.wire_no} 去 {wire.peer_device}，端子排表中未找到对应行",
                    wire_no=wire.wire_no,
                    source=wire.source_table,
                )
            )
        full.append(build_full_wire_from_connector(wire, legend, sources))
    return full, issues


def build_full_wire(
    wire: HalfWire,
    peer_pin: str,
    wire_code: str,
    legend: dict[str, str],
    sources: set[str],
    confidence: float,
    status: str,
) -> FullWire:
    return FullWire(
        wire_no=wire.wire_no,
        start_device=wire.anchor_device,
        start_pin=wire.anchor_pin,
        start_direction=wire.direction or side_direction(wire),
        end_device=wire.peer_device,
        end_pin=peer_pin,
        end_direction="",
        wire_code=wire_code,
        wire_type=resolve_wire_type(wire_code, legend) if wire_code else "",
        note=wire.note,
        sources="+".join(sorted(sources)),
        confidence=confidence,
        status=status,
        evidence=wire.evidence,
    )


def build_full_wire_from_connector(wire: HalfWire, legend: dict[str, str], sources: set[str]) -> FullWire:
    # 以 TB/器件 为起始、连接器为终止的口径，反转 anchor/peer
    return FullWire(
        wire_no=wire.wire_no,
        start_device=wire.peer_device,
        start_pin=wire.peer_pin,
        start_direction="",
        end_device=wire.anchor_device,
        end_pin=wire.anchor_pin,
        end_direction="",
        wire_code=wire.wire_code,
        wire_type=resolve_wire_type(wire.wire_code, legend) if wire.wire_code else "",
        note=wire.note,
        sources="+".join(sorted(sources)),
        confidence=0.8,
        status="单侧记录",
        evidence=wire.evidence,
    )


def side_direction(wire: HalfWire) -> str:
    if wire.anchor_pin.startswith("上"):
        return "上"
    return wire.side


def acceptance_rows(full_wires: list[FullWire]) -> list[dict[str, object]]:
    """生成对齐验收表「车下交流箱2.7车」列结构的行。长度列留空待人工。"""
    rows: list[dict[str, object]] = []
    ordered = sorted(full_wires, key=sort_key)
    for index, wire in enumerate(ordered, start=1):
        start_pin_display = wire.start_pin.lstrip("上")
        start_code = start_designation(wire)
        end_code = end_designation(wire)
        rows.append(
            {
                "序号": index,
                "线型": wire.wire_type or wire.wire_code,
                "长度": "",
                "线号": wire.wire_no,
                "起始线号": f"({start_pin_display}){wire.wire_no}" if start_pin_display else wire.wire_no,
                "起始器件": wire.start_device,
                "起始位置": device_code(wire.start_device),
                "起始代号": start_code,
                "起始脚位": start_pin_display,
                "方向1": wire.start_direction,
                "终止线号": f"({wire.end_pin}){wire.wire_no}" if wire.end_pin else wire.wire_no,
                "终止器件": wire.end_device,
                "终止位置": device_code(wire.end_device),
                "终止代号": end_code,
                "终止脚位": wire.end_pin,
                "方向2": wire.end_direction,
                "备注": wire.note,
                "线径码": wire.wire_code,
                "融合状态": wire.status,
                "来源": wire.sources,
                "置信度": wire.confidence,
                "证据": wire.evidence,
            }
        )
    return rows


def start_designation(wire: FullWire) -> str:
    code = device_code(wire.start_device)
    pin = wire.start_pin
    if pin.startswith("上"):
        return f"{code}上{pin.lstrip('上')}"
    if wire.start_direction in {"左", "右"}:
        return f"{code}{wire.start_direction}{pin}"
    if pin:
        return f"{code}-{pin}"
    return code


def end_designation(wire: FullWire) -> str:
    code = device_code(wire.end_device)
    if wire.end_pin:
        return f"{code}-{wire.end_pin}"
    return code


def sort_key(wire: FullWire) -> tuple[int, str, int, str]:
    device = wire.start_device
    if device == "TB5":
        group = 0
    elif device.startswith("TB2"):
        group = 1
    elif device.startswith("TB"):
        group = 2
    else:
        group = 3
    pin = wire.start_pin.lstrip("上")
    pin_num = int(pin) if pin.isdigit() else 999
    return group, device, pin_num, wire.wire_no
