from __future__ import annotations

import json
import zipfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Mapping

from cad_app.jobs import JobMeta, delivery_basename


EVIDENCE_FILES = ["summary.json", "reconcile.json", "issues.json", "ai_review.json"]
COMPARISON_FILE = "独立验收对比.xlsx"


def _read_json(path: Path) -> Mapping[str, object]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _number(value: object, fallback: str = "-") -> str:
    if isinstance(value, float):
        return f"{value:.2%}" if 0 <= value <= 1 else f"{value:.2f}"
    if isinstance(value, int):
        return str(value)
    return str(value) if value not in (None, "") else fallback


def _reconcile_value(summary: Mapping[str, object], name: str) -> object:
    reconcile = summary.get("reconcile")
    if isinstance(reconcile, dict):
        return reconcile.get(name)
    return None


def _key_findings(reconcile_data: Mapping[str, object]) -> list[str]:
    """从实际对账结果提取重点复核点。"""
    rows: list[str] = []
    field_diffs = reconcile_data.get("field_diffs")
    if isinstance(field_diffs, list):
        for diff in field_diffs[:5]:
            if not isinstance(diff, dict):
                continue
            rows.append(
                f"- #{diff.get('验收序号', '-')} 线号 {diff.get('线号', '-')}：{diff.get('字段', '字段')}"
                f"图纸侧 {diff.get('提取值', '-')}，验收表 {diff.get('验收值', '-')}，建议优先翻验。"
            )
    missing = reconcile_data.get("missing")
    if isinstance(missing, list):
        for row in missing[:5]:
            if not isinstance(row, dict):
                continue
            rows.append(
                f"- #{row.get('验收序号', '-')} {row.get('起始', '-')} → {row.get('终止', '-')}"
                f"（线号 {row.get('线号', '-')}）：验收表中存在，图纸核验结果未形成独立记录，建议人工确认。"
            )
    if not rows:
        rows.append("- 本次对账未发现字段差异与缺失记录。")
    return rows


def build_manifest(output_dir: Path, meta: JobMeta, evidence_files: list[str], has_comparison: bool) -> str:
    summary = _read_json(output_dir / "summary.json")
    reconcile_data = _read_json(output_dir / "reconcile.json")
    field_diffs = reconcile_data.get("field_diffs")
    field_diff_count = len(field_diffs) if isinstance(field_diffs, list) else None
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    basename = delivery_basename(meta)
    rows = [
        "# CAD 配线审查交付清单",
        "",
        f"任务编号：{meta.id}",
        f"生成时间：{generated_at}",
        f"输入文件：{'、'.join(meta.files) if meta.files else '-'}",
        "",
        "## 核心指标",
        "",
        "| 指标 | 数值 |",
        "| --- | ---: |",
        f"| 源图纸 | {_number(summary.get('source_file_count'))} |",
        f"| 配线记录 | {_number(summary.get('wiring_count'))} |",
        f"| 验收记录 | {_number(_reconcile_value(summary, '参考记录数'))} |",
        f"| 匹配 | {_number(_reconcile_value(summary, '匹配数'))} |",
        f"| 精确匹配 | {_number(_reconcile_value(summary, '精确匹配数'))} |",
        f"| 缺失 | {_number(_reconcile_value(summary, '缺失数'))} |",
        f"| 多余 | {_number(_reconcile_value(summary, '多余数'))} |",
        f"| 字段差异 | {_number(_reconcile_value(summary, '字段差异数') or field_diff_count)} |",
        f"| 匹配率 | {_number(_reconcile_value(summary, '匹配率'))} |",
        f"| 精确匹配率 | {_number(_reconcile_value(summary, '精确匹配率'))} |",
        "",
        "## 重点复核点",
        "",
        *_key_findings(reconcile_data),
        "",
        "## 建议翻验顺序",
        "",
        f"1. 打开 `{basename}.xlsx` 的“摘要”确认总指标。",
    ]
    if has_comparison:
        rows.append(f"2. 打开 `{basename}_验收逐行对比.xlsx` 按验收表逐行翻验。")
    rows.extend(
        [
            "3. 打开“问题清单”查看差异项与 AI 复核建议。",
            "4. 打开“配线表(验收格式)”按人工验收表抽查重点记录。",
            "5. 打开“对账-字段差异”和“对账-缺失”确认差异来源。",
            "6. 如需追溯原始证据，再查看 `evidence/` 下的 JSON 文件。",
            "",
            "## 包内文件",
            "",
            f"- `{basename}.xlsx`：Excel 交付工作簿。",
            "- `DELIVERY_MANIFEST.md`：本交付清单。",
        ]
    )
    if has_comparison:
        rows.append(f"- `{basename}_验收逐行对比.xlsx`：独立验收逐行对比工作簿。")
    rows.extend(f"- `evidence/{name}`：证据数据。" for name in evidence_files)
    rows.append("")
    return "\n".join(rows)


def build_delivery_package(output_dir: Path, meta: JobMeta) -> bytes:
    workbook = output_dir / "dxf_semantic_result.xlsx"
    if not workbook.exists():
        raise FileNotFoundError("Excel 尚未生成")
    comparison = output_dir / COMPARISON_FILE
    basename = delivery_basename(meta)

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(workbook, f"{basename}.xlsx")
        if comparison.exists():
            archive.write(comparison, f"{basename}_验收逐行对比.xlsx")
        included_evidence = []
        for name in EVIDENCE_FILES:
            path = output_dir / name
            if path.exists():
                archive.write(path, f"evidence/{name}")
                included_evidence.append(name)
        archive.writestr(
            "DELIVERY_MANIFEST.md",
            build_manifest(output_dir, meta, included_evidence, comparison.exists()),
        )
    return buffer.getvalue()
