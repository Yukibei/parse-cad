from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from dxf_semantic.ai_review import chat_completion, load_model_config


def read_json(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    return json.loads(path.read_text(encoding="utf-8"))


def diagnose(root_dir: Path, output_dir: Path) -> dict[str, Any]:
    started = time.perf_counter()
    issues = read_json(output_dir / "issues.json", [])
    summary = read_json(output_dir / "summary.json", {})
    reconcile = read_json(output_dir / "reconcile.json", {})
    ai_review = read_json(output_dir / "ai_review.json", {})
    config = load_model_config(root_dir)
    elapsed = lambda: int((time.perf_counter() - started) * 1000)
    if not config.enabled:
        return {
            "ok": False,
            "error": "未配置 AI 模型（OPENAI_API_KEY），无法生成实时诊断。",
            "diagnosis": rule_based_summary(issues, summary, reconcile),
            "model": "",
            "elapsedMs": elapsed(),
        }
    try:
        text = chat_completion(config, build_prompt(issues, summary, reconcile, ai_review))
        return {"ok": True, "diagnosis": text.strip(), "model": config.model, "elapsedMs": elapsed()}
    except Exception:
        return {
            "ok": False,
            "error": "AI 实时诊断暂不可用，已显示基于对账结果的规则摘要。",
            "diagnosis": rule_based_summary(issues, summary, reconcile),
            "model": config.model,
            "elapsedMs": elapsed(),
        }


def rule_based_summary(issues: list[dict[str, Any]], summary: dict[str, Any], reconcile: dict[str, Any]) -> str:
    """无 AI 时基于实际解析结果生成的确定性摘要（不编造内容）。"""
    lines = ["## 解析结果摘要"]
    wiring = summary.get("wiring_count")
    rc = summary.get("reconcile") or {}
    if wiring:
        lines.append(f"- 共识别 {wiring} 条配线记录。")
    if rc.get("参考记录数") is not None:
        lines.append(
            f"- 验收对账：{rc.get('匹配数', '-')}/{rc.get('参考记录数', '-')} 命中，"
            f"缺失 {rc.get('缺失数', 0)} 条，多余 {rc.get('多余数', 0)} 条。"
        )
    field_diffs = reconcile.get("field_diffs") or []
    if field_diffs:
        lines.append("## 字段差异")
        for diff in field_diffs[:5]:
            lines.append(
                f"- #{diff.get('验收序号', '-')} 线号 {diff.get('线号', '-')}：{diff.get('字段', '字段')}"
                f"图纸侧为 {diff.get('提取值', '-')}，验收表为 {diff.get('验收值', '-')}，建议人工复核。"
            )
    missing = reconcile.get("missing") or []
    if missing:
        lines.append("## 缺失记录")
        for row in missing[:5]:
            lines.append(
                f"- #{row.get('验收序号', '-')}：{row.get('起始', '-')} → {row.get('终止', '-')}"
                f"（线号 {row.get('线号', '-')}），验收表中存在但图纸侧未形成独立记录。"
            )
    if issues:
        lines.append(f"## 问题清单\n- 共 {len(issues)} 条待人工确认项，详见问题清单。")
    if len(lines) == 1:
        lines.append("- 暂无可用解析结果。")
    return "\n".join(lines)


def build_prompt(
    issues: list[dict[str, Any]],
    summary: dict[str, Any],
    reconcile: dict[str, Any],
    ai_review: dict[str, Any],
) -> str:
    return (
        "你是面向电气制图人员的电气审查专家。请基于以下确定性对账结果输出一份中文 Markdown 报告，"
        "不要解释实现方式、技术栈或内部流程，也不要编造数据中不存在的数字或差异。"
        "报告结构必须为：## 总体结论、## 重点差异、## 处置建议、## 风险提示。"
        "重点差异请逐条引用对账数据中的字段差异和缺失记录（验收序号、线号、图纸侧值、验收表值），"
        "语言专业、克制，适合工程评审。\n"
        f"摘要：{json.dumps(summary, ensure_ascii=False, default=str)}\n"
        f"最终问题：{json.dumps(issues, ensure_ascii=False, default=str)}\n"
        f"对账差异：{json.dumps(reconcile, ensure_ascii=False, default=str)[:6000]}\n"
        f"已有 AI 建议：{json.dumps(ai_review, ensure_ascii=False, default=str)}"
    )
