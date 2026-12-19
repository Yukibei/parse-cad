"""电线种类图例解析与线型代码映射。

图纸中每张图都有「电线种类」图例区，列出该项目使用的电缆规格全称，
表格中用短代码（B4.0、B2.5 等）标注线型，B 后数字为截面积 mm²。
本模块负责：
1. 从图纸文字中收集图例规格全称（EN50264-3-1 600V 4 M 等）；
2. 将短代码映射为图例中的全称线型。
"""
from __future__ import annotations

import re

from dxf_semantic.models import DrawingData

LEGEND_RE = re.compile(r"^EN\s?50264-3-1\s+(?P<voltage>\d{3,4})V\s+(?P<section>\d+(?:\.\d+)?)\s*M$")
WIRE_CODE_RE = re.compile(r"^B(?P<section>\d+(?:\.\d+)?)$", re.IGNORECASE)


def collect_legend(drawings: list[DrawingData]) -> dict[str, str]:
    """收集图例：截面积 -> 全称（600V 优先，1800V 规格记为 '截面积@1800'）。"""
    legend: dict[str, str] = {}
    for drawing in drawings:
        for item in drawing.texts:
            text = item.text.strip()
            match = LEGEND_RE.match(text)
            if not match:
                continue
            section = normalize_section(match.group("section"))
            voltage = match.group("voltage")
            key = section if voltage == "600" else f"{section}@{voltage}"
            legend.setdefault(key, f"EN50264-3-1 {voltage}V {match.group('section')} M")
    return legend


def normalize_section(value: str) -> str:
    number = float(value)
    return str(int(number)) if number == int(number) else str(number)


def resolve_wire_type(code: str, legend: dict[str, str]) -> str:
    """B4.0 -> EN50264-3-1 600V 4 M；未识别代码原样返回。"""
    token = code.strip()
    match = WIRE_CODE_RE.match(token)
    if not match:
        return token
    section = normalize_section(match.group("section"))
    if section in legend:
        return legend[section]
    # 图例缺失时按项目规格惯例构造
    display = match.group("section").rstrip("0").rstrip(".") if "." in match.group("section") else match.group("section")
    return f"EN50264-3-1 600V {display} M"


def is_wire_code(text: str) -> bool:
    return bool(WIRE_CODE_RE.match(text.strip()))
