"""DWG/DXF 配线表提取主管线。

流程：读 DXF → 表格结构化重建（端子排表/插针表/对应图）→ 跨图融合 →
与验收表真对账（可选）→ AI 审查（可选）→ 导出 JSON/CSV/Excel。
"""
from __future__ import annotations

import argparse
import csv
import json
from dataclasses import asdict
from pathlib import Path

from dxf_semantic.ai_review import attach_suggestions, load_model_config, review_issues
from dxf_semantic.dxf_reader import read_dxf
from dxf_semantic.merge import acceptance_rows, merge_half_wires
from dxf_semantic.models import ComponentCandidate, DrawingData, TitleField
from dxf_semantic.reconcile import load_reference, reconcile
from dxf_semantic.schematic import enrich_with_schematic, parse_schematic
from dxf_semantic.semantic import build_components
from dxf_semantic.tables import parse_connector_tables, parse_terminal_tables, parse_vertical_connector_map
from dxf_semantic.wire_legend import collect_legend
from sheets_py.workbook import build_workbook


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dxf-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--reference", default="", help="可选的验收配线表 XLSX 路径")
    return parser.parse_args()


def component_row(item: ComponentCandidate) -> dict[str, object]:
    return {
        "器件": item.device,
        "类型": item.kind,
        "对象口径": item.object_scope,
        "BOM口径": item.bom_scope,
        "出现次数": item.occurrence_count,
        "关联线数": item.related_wire_count,
        "端子数": item.terminal_count,
        "来源图纸": item.source_files,
        "置信度": item.confidence,
        "本体来源": item.body_source,
        "本体说明": item.body_note,
        "本体图": item.body_image,
        "样式来源": item.style_source,
        "样式说明": item.style_note,
        "样式图": item.style_image,
    }


def title_row(item: TitleField) -> dict[str, object]:
    return {"文件": item.file, "块名": item.block_name, "字段": item.tag, "值": item.value}


def write_json(path: Path, rows: object) -> None:
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, object]], headers: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def is_resolved_missing_pin(issue: dict[str, object], rows: list[dict[str, object]]) -> bool:
    if issue.get("类别") != "器件侧脚位缺失":
        return False
    text = str(issue.get("说明") or "")
    try:
        anchor, rest = text.split(" 线号 ", 1)
        device, pin = anchor.split(":", 1)
        wire_no, peer_rest = rest.split(" 去 ", 1)
        peer = peer_rest.split("，", 1)[0]
    except ValueError:
        return False
    pin = pin.lstrip("上")
    return any(
        str(row.get("线号") or "") == wire_no
        and str(row.get("起始器件") or "") == device
        and str(row.get("起始脚位") or "").lstrip("上") == pin
        and str(row.get("终止器件") or "") == peer
        and bool(str(row.get("终止脚位") or ""))
        for row in rows
    )


def final_issue_rows(
    raw_issues: list[dict[str, object]],
    rows: list[dict[str, object]],
    reconcile_payload: dict[str, list[dict[str, object]]] | None,
) -> list[dict[str, object]]:
    result = [item for item in raw_issues if not is_resolved_missing_pin(item, rows)]
    if reconcile_payload is None:
        return result
    for item in reconcile_payload["missing"]:
        result.append(
            {
                "类别": "对账缺失",
                "说明": f"{item.get('起始', '')} -> {item.get('终止', '')} 在识别结果中无对应线",
                "线号": item.get("线号", ""),
                "来源": f"人工验收表 #{item.get('验收序号', '')}",
            }
        )
    for item in reconcile_payload["field_diffs"]:
        result.append(
            {
                "类别": "字段差异",
                "说明": f"{item.get('字段', '')}: 识别={item.get('提取值', '')} vs 人工={item.get('验收值', '')}",
                "线号": item.get("线号", ""),
                "来源": f"人工验收表 #{item.get('验收序号', '')}",
            }
        )
    for item in reconcile_payload["extra"]:
        result.append(
            {
                "类别": "对账多余",
                "说明": item.get("说明", ""),
                "线号": item.get("线号", ""),
                "来源": item.get("来源", ""),
            }
        )
    return result


def main() -> None:
    args = parse_args()
    run(Path(args.dxf_dir), Path(args.output), args.reference)


def stage(name: str, detail: str = "") -> None:
    print(f"[stage] {name}", flush=True)
    if detail:
        print(detail, flush=True)


def run(dxf_dir: Path, output_dir: Path, reference: str = "") -> dict[str, object]:
    output_dir.mkdir(parents=True, exist_ok=True)

    dxf_paths = sorted(dxf_dir.glob("*.dxf"))
    stage("读取图纸实体", f"读取 {len(dxf_paths)} 张 DXF 图纸的文字、线段、块与图层…")
    drawings: list[DrawingData] = [read_dxf(path) for path in dxf_paths]
    legend = collect_legend(drawings)

    stage("解析端子与插针表", "按坐标聚合端子排表、插针表与竖排连接器映射…")
    half_wires = []
    materials = []
    for drawing in drawings:
        half_wires.extend(parse_terminal_tables(drawing))
        connector_wires, connector_materials = parse_connector_tables(drawing)
        half_wires.extend(connector_wires)
        materials.extend(connector_materials)
        half_wires.extend(parse_vertical_connector_map(drawing))

    stage("拓扑吸附与融合", f"对 {len(half_wires)} 条半线建立连通分量并做两侧互证…")
    full_wires, issues = merge_half_wires(half_wires, legend)

    device_models: list[dict[str, object]] = []
    for drawing in drawings:
        nodes, models = parse_schematic(drawing)
        if not nodes and not models:
            continue
        device_models.extend({"器件": m.device, "型号": m.model, "来源图纸": m.source_file} for m in models)
        full_wires, inter_wires, _notes = enrich_with_schematic(full_wires, nodes, drawing.file)
        full_wires = full_wires + inter_wires

    rows = acceptance_rows(full_wires)
    diagnostic_issue_rows = [{"类别": item.kind, "说明": item.message, "线号": item.wire_no, "来源": item.source} for item in issues]
    material_rows = [
        {"器件": m.device, "部件角色": m.part_role, "厂商料号": m.part_no, "规格": m.spec, "来源图纸": m.source_file}
        for m in materials
    ]
    stage("器件聚合与样式取样", "聚合器件对象并生成DXF图纸本体图与来源局部…")
    components = build_components(drawings, output_dir)
    model_of = {item["器件"]: item["型号"] for item in device_models}
    component_rows = []
    for item in components:
        row = component_row(item)
        row["型号"] = model_of.get(item.device, "")
        component_rows.append(row)
    title_rows = [title_row(field) for drawing in drawings for field in drawing.title_fields]

    # 真对账（参考表存在时）
    reconcile_payload: dict[str, list[dict[str, object]]] | None = None
    reconcile_summary: dict[str, object] = {}
    stage("对账与 AI 审查", "读取验收配线表并逐条对账…")
    if reference:
        reference_path = Path(reference)
        result = reconcile(load_reference(reference_path), rows)
        reconcile_payload = {
            "matched": result.matched,
            "missing": result.missing,
            "extra": result.extra,
            "field_diffs": result.field_diffs,
        }
        reconcile_summary = dict(result.summary)
        reconcile_summary["参考表"] = str(reference_path)

    issue_rows = final_issue_rows(diagnostic_issue_rows, rows, reconcile_payload)

    # AI 审查（无 key 自动跳过）
    root_dir = Path(__file__).resolve().parents[2]
    ai_result = review_issues(load_model_config(root_dir), issue_rows, rows)
    issue_rows = attach_suggestions(issue_rows, ai_result)

    verified = sum(1 for w in full_wires if w.status == "两侧互证")
    summary = {
        "source_file_count": len(drawings),
        "half_wire_count": len(half_wires),
        "wiring_count": len(rows),
        "verified_count": verified,
        "component_count": len(component_rows),
        "material_count": len(material_rows),
        "issue_count": len(issue_rows),
        "diagnostic_issue_count": len(diagnostic_issue_rows),
        "title_field_count": len(title_rows),
        "reconcile": reconcile_summary,
        "ai_review": ai_result.get("message", ""),
    }

    stage("生成 Excel 交付", "写出 JSON/CSV 结果并构建内嵌局部源图的 Excel…")
    write_json(output_dir / "wiring_records.json", rows)
    write_json(output_dir / "half_wires.json", [asdict(w) for w in half_wires])
    write_json(output_dir / "issues.json", issue_rows)
    write_json(output_dir / "diagnostic_issues.json", diagnostic_issue_rows)
    write_json(output_dir / "materials.json", material_rows)
    write_json(output_dir / "components.json", component_rows)
    write_json(output_dir / "title_fields.json", title_rows)
    write_json(output_dir / "summary.json", summary)
    write_json(output_dir / "ai_review.json", ai_result)
    if reconcile_payload is not None:
        write_json(output_dir / "reconcile.json", reconcile_payload)
        write_json(
            output_dir / "quality_summary.json",
            {
                "参考记录数": reconcile_summary.get("参考记录数", 0),
                "识别记录数": reconcile_summary.get("识别记录数", 0),
                "匹配数": reconcile_summary.get("匹配数", 0),
                "匹配率": reconcile_summary.get("匹配率", 0.0),
            },
        )
    write_json(
        output_dir / "connector_quality_summary.json",
        {
            "参考记录数": sum(1 for w in half_wires if w.anchor_device.upper().startswith("XSP")),
            "识别记录数": len(rows),
            "匹配数": verified,
            "匹配率": round(verified / len(rows), 4) if rows else 0.0,
        },
    )
    write_csv(output_dir / "wiring_records.csv", rows, list(rows[0].keys()) if rows else [])
    write_csv(output_dir / "components.csv", component_rows, list(component_rows[0].keys()) if component_rows else [])
    write_csv(output_dir / "issues.csv", issue_rows, list(issue_rows[0].keys()) if issue_rows else [])
    diagnostic_headers = list(diagnostic_issue_rows[0].keys()) if diagnostic_issue_rows else []
    write_csv(output_dir / "diagnostic_issues.csv", diagnostic_issue_rows, diagnostic_headers)

    summary_rows = [
        ("源文件数", len(drawings)),
        ("配线记录数", len(rows)),
        ("两侧互证数", verified),
        ("器件数", len(component_rows)),
        ("连接器物料数", len(material_rows)),
        ("问题数", len(issue_rows)),
        ("解析过程告警数", len(diagnostic_issue_rows)),
    ]
    if reconcile_summary:
        summary_rows += [
            ("对账-参考记录数", reconcile_summary.get("参考记录数", "")),
            ("对账-匹配数", reconcile_summary.get("匹配数", "")),
            ("对账-匹配率", reconcile_summary.get("匹配率", "")),
            ("对账-精确匹配率", reconcile_summary.get("精确匹配率", "")),
            ("对账-多余(误报)数", reconcile_summary.get("多余数", "")),
        ]
    build_workbook(
        output_dir=output_dir,
        summary_rows=summary_rows,
        ai_message=str(ai_result.get("message", "")),
        acceptance=rows,
        issues=issue_rows,
        reconcile_payload=reconcile_payload,
        components=component_rows,
        materials=material_rows,
        title_fields=title_rows,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    return summary


if __name__ == "__main__":
    main()
