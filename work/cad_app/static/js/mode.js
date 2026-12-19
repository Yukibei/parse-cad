import { state } from "./state.js?v=13";

export function hasDrawingResult(target = state) {
  const summary = target.summary || {};
  return Boolean(
    Number(summary.source_file_count || 0)
    || Number(summary.wiring_count || 0)
    || Number(summary.component_count || 0)
    || (target.wiring || []).length
    || (target.components || []).length,
  );
}

export function hasAcceptanceReconcile(target = state) {
  const summary = target.reconcile?.summary || {};
  return Boolean(target.reconcile?.available && Number(summary["参考记录数"] || 0));
}

export function currentMode(target = state) {
  const acceptanceReady = hasAcceptanceReconcile(target);
  const wantsAcceptance = target.activeTab === "reconcile" || target.modePreference === "acceptance"
    || (target.modePreference === "auto" && acceptanceReady);
  if (wantsAcceptance) {
    return {
      id: "acceptance",
      dataReady: acceptanceReady,
      badge: acceptanceReady ? "验收对账模式" : "验收对账待接入",
      title: acceptanceReady ? "验收总览" : "等待验收表",
      hint: acceptanceReady
        ? "已完成图纸配线与验收记录的逐条比对。"
        : "当前没有可用 XLSX 对账结果；可先查看图纸解析，或补充验收表后重新解析。",
    };
  }
  if (hasDrawingResult(target)) {
    return {
      id: "drawing",
      dataReady: true,
      badge: "图纸解析模式",
      title: "图纸总览",
      hint: "当前按 DWG/DXF 图纸事实输出结构化结果、证据链和待确认项。",
    };
  }
  return {
    id: "empty",
    dataReady: false,
    badge: "等待图纸",
    title: "CAD 图纸解析",
    hint: "导入 DWG/DXF 后生成图纸侧结果；附带 XLSX 时自动增强为验收对账。",
  };
}

const ACCEPTANCE_LABELS = {
  "#heroMetricLabel": "匹配率",
  "#terminalModeCode": "SYS_MATCH",
  "#terminalSourceCode": "XLS",
  "#terminalActiveCode": "RATE",
  "#terminalFootCode": "VERIFY",
  "#qualityMetricLabel": "精确匹配",
  "#secondaryMetricLabel": "精确匹配率",
  "#reviewMetricLabel": "字段差异",
  "#issueMetricLabel": "待确认项",
};

const DRAWING_LABELS = {
  "#heroMetricLabel": "配线记录",
  "#terminalModeCode": "CAD_PARSE",
  "#terminalSourceCode": "DWG",
  "#terminalActiveCode": "COUNT",
  "#terminalFootCode": "EVIDENCE",
  "#qualityMetricLabel": "两侧互证",
  "#secondaryMetricLabel": "器件对象",
  "#reviewMetricLabel": "标题字段",
  "#issueMetricLabel": "待确认项",
};

export function overviewLabels(modeId) {
  return modeId === "acceptance" ? ACCEPTANCE_LABELS : DRAWING_LABELS;
}
