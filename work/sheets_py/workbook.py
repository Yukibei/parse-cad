"""生成配线审查工作簿与本次任务的核验说明。"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XlsxImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(bold=True, color="FFFFFF")
TITLE_FONT = Font(bold=True, size=14, color="1F4E78")
NOTE_FILL = PatternFill("solid", fgColor="FFF4E5")
THIN = Side(style="thin", color="D9E2F3")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
STATUS_FILLS = {
    "两侧互证": PatternFill("solid", fgColor="E2EFDA"),
    "表内完整": PatternFill("solid", fgColor="DDEBF7"),
    "器件侧脚位待补": PatternFill("solid", fgColor="FFF2CC"),
    "单侧记录": PatternFill("solid", fgColor="FCE4D6"),
}


def write_table(sheet, headers: list[str], rows: list[dict[str, object]], start_row: int = 1, status_key: str = "") -> None:
    for col, header in enumerate(headers, start=1):
        cell = sheet.cell(row=start_row, column=col, value=header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for row_offset, row in enumerate(rows, start=start_row + 1):
        fill = STATUS_FILLS.get(str(row.get(status_key, ""))) if status_key else None
        for col, header in enumerate(headers, start=1):
            cell = sheet.cell(row=row_offset, column=col, value=row.get(header, ""))
            cell.border = BORDER
            if fill is not None:
                cell.fill = fill
    sheet.freeze_panes = sheet.cell(row=start_row + 1, column=1)
    autofit(sheet, headers, rows)


def autofit(sheet, headers: list[str], rows: list[dict[str, object]]) -> None:
    for col, header in enumerate(headers, start=1):
        width = max(
            [visual_len(header)] + [visual_len(str(row.get(header, ""))) for row in rows[:200]] or [8]
        )
        sheet.column_dimensions[get_column_letter(col)].width = min(46, max(8, width + 2))


def visual_len(value: str) -> int:
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in value)


def review_notes(report: dict[str, list[dict[str, object]]] | None, ai_message: str) -> list[str]:
    notes = [
        "长度列留给布线工艺人员填写。器件图来自 DXF 局部重绘。",
        "两侧互证表示端子排表与插针表相互印证。原理图补全表示使用了原理图中的连接信息。",
    ]
    if report is None:
        notes.append("本次未提供验收表，未执行对账。")
    else:
        matched = len(report["matched"])
        missing = len(report["missing"])
        extra = len(report["extra"])
        notes.append(f"本次验收 {matched + missing} 条，匹配 {matched} 条，缺失 {missing} 条，多余 {extra} 条。")
        if missing:
            notes.append("请在「对账-缺失」中核对未能匹配的验收记录。")
        if extra:
            notes.append("请在「对账-多余」中核对未能匹配的图纸记录。")
        if report["field_diffs"]:
            notes.append(f"本次有 {len(report['field_diffs'])} 项字段差异，请逐项查看「对账-字段差异」。")
    notes.append(f"AI 审查：{ai_message}")
    return notes


def add_summary_sheet(workbook: Workbook, summary_rows: list[tuple[str, object]], notes: list[str]) -> None:
    sheet = workbook.active
    sheet.title = "摘要"
    sheet.sheet_view.showGridLines = False
    sheet.cell(row=1, column=1, value="CAD 配线表自动提取结果").font = TITLE_FONT
    row = 3
    for label, value in summary_rows:
        sheet.cell(row=row, column=1, value=label).font = Font(bold=True)
        sheet.cell(row=row, column=2, value=value)
        row += 1
    row += 1
    sheet.cell(row=row, column=1, value="说明").font = Font(bold=True)
    for note in notes:
        row += 1
        cell = sheet.cell(row=row, column=1, value=note)
        cell.fill = NOTE_FILL
        cell.alignment = Alignment(wrap_text=True)
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
        sheet.row_dimensions[row].height = 18
    sheet.column_dimensions["A"].width = 30
    sheet.column_dimensions["B"].width = 24


def add_component_sheet(workbook: Workbook, rows: list[dict[str, object]], output_dir: Path) -> None:
    sheet = workbook.create_sheet("器件候选表")
    sheet.sheet_view.showGridLines = False
    headers = [
        "器件", "型号", "类型", "对象口径", "BOM口径", "出现次数", "关联线数", "端子数",
        "来源图纸", "置信度", "本体来源", "本体说明", "图纸本体图", "样式来源", "样式说明", "来源局部",
    ]
    write_table(sheet, headers, rows)
    body_col = headers.index("图纸本体图") + 1
    source_col = headers.index("来源局部") + 1
    sheet.column_dimensions[get_column_letter(body_col - 1)].width = 36
    sheet.column_dimensions[get_column_letter(body_col)].width = 42
    sheet.column_dimensions[get_column_letter(source_col - 1)].width = 42
    sheet.column_dimensions[get_column_letter(source_col)].width = 58
    for index, row in enumerate(rows, start=2):
        sheet.row_dimensions[index].height = 170
        add_image_to_cell(sheet, output_dir, row.get("本体图"), body_col, index, 270, 160)
        add_image_to_cell(sheet, output_dir, row.get("样式图"), source_col, index, 360, 220)


def add_image_to_cell(
    sheet,
    output_dir: Path,
    relative_path: object,
    column: int,
    row: int,
    max_width: int,
    max_height: int,
) -> None:
    image_rel = str(relative_path or "")
    image_path = output_dir / image_rel
    if image_rel and image_path.exists():
        image = XlsxImage(str(image_path))
        scale = min(max_width / image.width, max_height / image.height, 1.0)
        image.width = int(image.width * scale)
        image.height = int(image.height * scale)
        sheet.add_image(image, f"{get_column_letter(column)}{row}")


def build_workbook(
    output_dir: Path,
    summary_rows: list[tuple[str, object]],
    ai_message: str,
    acceptance: list[dict[str, object]],
    issues: list[dict[str, object]],
    reconcile_payload: dict[str, list[dict[str, object]]] | None,
    components: list[dict[str, object]],
    materials: list[dict[str, object]],
    title_fields: list[dict[str, object]],
) -> Path:
    workbook = Workbook()
    add_summary_sheet(workbook, summary_rows, review_notes(reconcile_payload, ai_message))

    acceptance_sheet = workbook.create_sheet("配线表(验收格式)")
    acceptance_sheet.sheet_view.showGridLines = False
    acceptance_headers = [
        "序号", "线型", "长度", "线号",
        "起始线号", "起始器件", "起始位置", "起始代号", "起始脚位", "方向1",
        "终止线号", "终止器件", "终止位置", "终止代号", "终止脚位", "方向2",
        "备注", "融合状态", "来源", "置信度",
    ]
    write_table(acceptance_sheet, acceptance_headers, acceptance, status_key="融合状态")

    issue_sheet = workbook.create_sheet("问题清单")
    issue_sheet.sheet_view.showGridLines = False
    issue_headers = ["类别", "说明", "线号", "来源"]
    if any("AI诊断" in row for row in issues):
        issue_headers.append("AI诊断")
    write_table(issue_sheet, issue_headers, issues)

    if reconcile_payload is not None:
        matched_sheet = workbook.create_sheet("对账-匹配")
        write_table(matched_sheet, ["验收序号", "线号", "起始", "终止", "级别", "来源"], reconcile_payload["matched"])
        missing_sheet = workbook.create_sheet("对账-缺失")
        write_table(missing_sheet, ["验收序号", "线号", "起始", "终止", "线型", "备注"], reconcile_payload["missing"])
        extra_sheet = workbook.create_sheet("对账-多余")
        write_table(extra_sheet, ["线号", "起始", "终止", "来源", "说明"], reconcile_payload["extra"])
        diff_sheet = workbook.create_sheet("对账-字段差异")
        write_table(diff_sheet, ["验收序号", "线号", "字段", "提取值", "验收值"], reconcile_payload["field_diffs"])

    add_component_sheet(workbook, components, output_dir)

    material_sheet = workbook.create_sheet("连接器物料")
    material_sheet.sheet_view.showGridLines = False
    write_table(material_sheet, ["器件", "部件角色", "厂商料号", "规格", "来源图纸"], materials)

    title_sheet = workbook.create_sheet("标题栏字段")
    title_sheet.sheet_view.showGridLines = False
    write_table(title_sheet, ["文件", "块名", "字段", "值"], title_fields)

    target = output_dir / "dxf_semantic_result.xlsx"
    workbook.save(target)
    return target
