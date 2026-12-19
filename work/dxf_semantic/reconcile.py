"""与验收配线表真对账：逐行比对提取结果与人工验收表，输出四类清单与真实指标。

对账粒度（无向连接）：
- exact：两端（器件+脚位）与线号全部一致；
- conn：两端器件与线号一致，脚位有差异或缺失；
- missing：验收表有、提取结果无；
- extra：提取结果有、验收表无。
线型在 exact/conn 命中行上另行比对，差异记入字段差异清单。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook

ACCEPTANCE_SHEET = "车下交流箱2.7车"


@dataclass(frozen=True)
class RefWire:
    row_no: str
    wire_no: str
    wire_type: str
    length: str
    start_device: str
    start_pin: str
    end_device: str
    end_pin: str
    note: str


@dataclass(frozen=True)
class ReconcileResult:
    matched: list[dict[str, object]]
    missing: list[dict[str, object]]
    extra: list[dict[str, object]]
    field_diffs: list[dict[str, object]]
    summary: dict[str, object]


def norm_text(value: object) -> str:
    return str(value or "").strip()


def norm_pin(value: str) -> str:
    return value.strip().replace("上", "").replace("下", "")


def conn_key(start_device: str, start_pin: str, end_device: str, end_pin: str, wire_no: str) -> tuple:
    ends = frozenset({(start_device.upper(), norm_pin(start_pin)), (end_device.upper(), norm_pin(end_pin))})
    return (ends, wire_no.upper())


def device_key(start_device: str, end_device: str, wire_no: str) -> tuple:
    return (frozenset({start_device.upper(), end_device.upper()}), wire_no.upper())


def load_reference(xlsx_path: Path) -> list[RefWire]:
    workbook = load_workbook(xlsx_path, data_only=True, read_only=True)
    sheet = workbook[ACCEPTANCE_SHEET]
    rows: list[RefWire] = []
    for row in sheet.iter_rows(min_row=2, values_only=True):
        values = [norm_text(v) for v in row]
        if not any(values):
            continue
        if not values[0]:
            continue
        rows.append(
            RefWire(
                row_no=values[0],
                wire_type=values[1],
                length=values[2],
                wire_no=values[3],
                start_device=values[5],
                start_pin=values[8],
                end_device=values[12],
                end_pin=values[15],
                note=values[17] if len(values) > 17 else "",
            )
        )
    return rows


def reconcile(reference: list[RefWire], extracted_rows: list[dict[str, object]]) -> ReconcileResult:
    ref_by_conn: dict[tuple, RefWire] = {}
    ref_by_dev: dict[tuple, list[RefWire]] = {}
    for ref in reference:
        ref_by_conn[conn_key(ref.start_device, ref.start_pin, ref.end_device, ref.end_pin, ref.wire_no)] = ref
        ref_by_dev.setdefault(device_key(ref.start_device, ref.end_device, ref.wire_no), []).append(ref)

    matched: list[dict[str, object]] = []
    extra: list[dict[str, object]] = []
    field_diffs: list[dict[str, object]] = []
    hit_refs: set[str] = set()

    for row in extracted_rows:
        start_device = norm_text(row.get("起始器件"))
        start_pin = norm_text(row.get("起始脚位"))
        end_device = norm_text(row.get("终止器件"))
        end_pin = norm_text(row.get("终止脚位"))
        wire_no = norm_text(row.get("线号"))
        exact = ref_by_conn.get(conn_key(start_device, start_pin, end_device, end_pin, wire_no))
        level = ""
        ref_hit: RefWire | None = None
        if exact is not None and exact.row_no not in hit_refs:
            level = "exact"
            ref_hit = exact
        else:
            candidates = [r for r in ref_by_dev.get(device_key(start_device, end_device, wire_no), []) if r.row_no not in hit_refs]
            if candidates:
                level = "conn"
                ref_hit = candidates[0]
        if ref_hit is None:
            extra.append(
                {
                    "线号": wire_no,
                    "起始": f"{start_device}:{start_pin}",
                    "终止": f"{end_device}:{end_pin}",
                    "来源": norm_text(row.get("来源")),
                    "说明": "验收表中未找到对应连接",
                }
            )
            continue
        hit_refs.add(ref_hit.row_no)
        matched.append(
            {
                "验收序号": ref_hit.row_no,
                "线号": wire_no,
                "起始": f"{start_device}:{start_pin}",
                "终止": f"{end_device}:{end_pin}",
                "级别": level,
                "来源": norm_text(row.get("来源")),
            }
        )
        extracted_type = norm_text(row.get("线型"))
        if extracted_type and ref_hit.wire_type and normalize_wire_type(extracted_type) != normalize_wire_type(ref_hit.wire_type):
            field_diffs.append(
                {
                    "验收序号": ref_hit.row_no,
                    "线号": wire_no,
                    "字段": "线型",
                    "提取值": extracted_type,
                    "验收值": ref_hit.wire_type,
                }
            )
        if level == "conn":
            field_diffs.append(
                {
                    "验收序号": ref_hit.row_no,
                    "线号": wire_no,
                    "字段": "脚位",
                    "提取值": f"{start_pin}/{end_pin}",
                    "验收值": f"{ref_hit.start_pin}/{ref_hit.end_pin}",
                }
            )

    missing = [
        {
            "验收序号": ref.row_no,
            "线号": ref.wire_no,
            "起始": f"{ref.start_device}:{ref.start_pin}",
            "终止": f"{ref.end_device}:{ref.end_pin}",
            "线型": ref.wire_type,
            "备注": ref.note,
        }
        for ref in reference
        if ref.row_no not in hit_refs
    ]

    exact_count = sum(1 for item in matched if item["级别"] == "exact")
    summary = {
        "参考记录数": len(reference),
        "识别记录数": len(extracted_rows),
        "匹配数": len(matched),
        "精确匹配数": exact_count,
        "缺失数": len(missing),
        "多余数": len(extra),
        "匹配率": round(len(matched) / len(reference), 4) if reference else 0.0,
        "精确匹配率": round(exact_count / len(reference), 4) if reference else 0.0,
    }
    return ReconcileResult(matched=matched, missing=missing, extra=extra, field_diffs=field_diffs, summary=summary)


def normalize_wire_type(value: str) -> str:
    text = re.sub(r"\s+", " ", value.strip().upper())
    text = text.replace("EN 50264", "EN50264")
    return text
