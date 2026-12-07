/** 运行看板共享常量与格式化（批 5c T7）。
 *
 * 比例 / 分位 / 秒数无样本时后端返回 null ⇒ 一律显示「—」，绝不拿 0 冒充。
 * severity 颜色与文案由后端 SSOT 的等级驱动；窗口选项与 dataNotes 词表映射也集中在此，
 * 避免页面与各卡片重复硬编码。
 */

import type { OpsDashboardSummary, OpsSeverityLevel } from "../../types/opsDashboard";

export const EM_DASH = "—";
export const DEFAULT_WINDOW_HOURS = 24;
export const HTTP_FORBIDDEN = 403;

export const SEVERITY_COLOR: Record<OpsSeverityLevel, string> = {
  ok: "green",
  warn: "orange",
  error: "red",
  unknown: "default",
};

export const SEVERITY_LABEL_KEY: Record<OpsSeverityLevel, string> = {
  ok: "opsDashboard.severityLevels.ok",
  warn: "opsDashboard.severityLevels.warn",
  error: "opsDashboard.severityLevels.error",
  unknown: "opsDashboard.severityLevels.unknown",
};

export const WINDOW_OPTIONS: ReadonlyArray<{ value: number; labelKey: string }> = [
  { value: 24, labelKey: "opsDashboard.window24h" },
  { value: 72, labelKey: "opsDashboard.window72h" },
  { value: 168, labelKey: "opsDashboard.window7d" },
  { value: 720, labelKey: "opsDashboard.window30d" },
];

/** 比例（0..1）：null ⇒ 「—」，否则百分比一位小数。 */
export function formatRate(rate: number | null): string {
  return rate === null ? EM_DASH : `${(rate * 100).toFixed(1)}%`;
}

/** 毫秒：null ⇒ 「—」（无样本或样本不足）。 */
export function formatMs(value: number | null): string {
  return value === null ? EM_DASH : `${Math.round(value)} ms`;
}

/** 秒：null ⇒ 「—」。 */
export function formatSeconds(value: number | null): string {
  return value === null ? EM_DASH : `${Math.round(value)} s`;
}

/** ISO 时间串 → 本地化展示。 */
export function formatTime(iso: string): string {
  return new Date(iso).toLocaleString();
}

/** 汇总内是否还有需要展示的数据（全零 ⇒ 页面级真空态）。 */
export function hasAnyData(summary: OpsDashboardSummary): boolean {
  const timingSamples = Object.values(summary.timing).some((stats) => stats.sampleCount > 0);
  const workInstruction = summary.review.workInstruction;
  return (
    summary.queue.active > 0 ||
    summary.queue.byStage.length > 0 ||
    timingSamples ||
    summary.failures.byStage.length > 0 ||
    summary.failures.byErrorCode.length > 0 ||
    summary.review.blocks.total > 0 ||
    summary.review.clauseCandidates.total > 0 ||
    workInstruction.graphicRelations.total > 0 ||
    workInstruction.graphicEvidence.total > 0 ||
    workInstruction.workbookIssues.total > 0 ||
    summary.evidence.documents.applicable > 0 ||
    summary.evidence.clauses.reviewed > 0 ||
    summary.recall !== null ||
    summary.dataNotes.length > 0
  );
}
