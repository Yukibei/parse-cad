function savedModePreference() {
  try {
    return localStorage.getItem("cad-audit-mode") || "auto";
  } catch {
    return "auto";
  }
}

export function displayedJob() {
  const result = state.resultJob;
  if (!result || state.job?.status === "running" || state.job?.job_id === result.id) return state.job || {};
  return {
    status: result.status,
    message: result.status === "failed" ? "历史任务解析失败" : "",
    log_tail: [`历史任务 · ${result.createdAt}`, result.endedAt && `结束时间 · ${result.endedAt}`,
      "该任务未保留实时日志。"].filter(Boolean).join("\n"),
  };
}

export const state = {
  components: [],
  wiring: [],
  reconcile: null,
  issues: [],
  materials: [],
  terminalQuality: null,
  connectorQuality: null,
  summary: null,
  aiReview: null,
  aiDiagnosis: null,
  inputFiles: [],
  odaAvailable: false,
  job: null,
  jobs: [],
  resultJobId: "",
  resultJob: null,
  viewJobId: "", // 用户手动选择查看的历史任务
  workbookUrl: "",
  workbook: null,
  acceptanceComparison: null,
  activeTab: "overview",
  modePreference: savedModePreference(),
  sort: {
    wiring: { key: "", dir: 1 },
    components: { key: "", dir: 1 },
  },
  lastJobStatus: "",
  sawRunning: false,
};
