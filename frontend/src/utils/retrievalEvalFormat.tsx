/** A5 检索评估页的格式化辅助（百分比 / delta 符号 / 日期 / 结论标签）。
 *
 * 与页面分离，便于复用与单测；不包含任何数据请求。
 */

import { Tag } from "antd";
import dayjs from "dayjs";
import type { RetrievalEvalMetricKey } from "../api/retrievalEval";

/** 五项指标键（与后端 `scripts/eval/metrics.py` 的 `METRIC_KEYS` 一致）。 */
export const METRIC_KEYS: readonly RetrievalEvalMetricKey[] = [
  "hitAt3",
  "hitAt5",
  "mrr",
  "pageHitRate",
  "negativeRejectRate",
];

/** delta 语义方向：正 = 改善 / 负 = 退步 / 零与 None = 中性。 */
export type DeltaSign = "up" | "down" | "flat";

export const DELTA_COLOR: Record<DeltaSign, string> = {
  up: "#389e0d",
  down: "#cf1322",
  flat: "#8c8c8c",
};

/** 未达标指标的实际值用红色强调。 */
export const FAILED_COLOR = "#cf1322";

/** 比率 → 百分比（2 位小数）；null / 非有限值 → 「—」。 */
export function formatPercent(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${(value * 100).toFixed(2)}%`;
}

/** delta → 带符号百分比 + 方向（供颜色与测试断言）。 */
export function deltaMeta(value: number | null | undefined): {
  text: string;
  sign: DeltaSign;
} {
  if (value == null || !Number.isFinite(value) || value === 0) {
    return { text: formatPercent(value), sign: "flat" };
  }
  const prefix = value > 0 ? "+" : "-";
  return {
    text: `${prefix}${(Math.abs(value) * 100).toFixed(2)}%`,
    sign: value > 0 ? "up" : "down",
  };
}

export function formatDateTime(value: string | null): string {
  if (!value) return "—";
  const parsed = dayjs(value);
  return parsed.isValid() ? parsed.format("YYYY-MM-DD HH:mm") : value;
}

export function formatDuration(ms: number | null): string {
  if (ms == null || !Number.isFinite(ms)) return "—";
  return `${(ms / 1000).toFixed(1)}s`;
}

/** 结论标签：通过 = 绿 / 未达标 = 红。 */
export function PassedTag({ passed, label }: { passed: boolean; label: string }) {
  return <Tag color={passed ? "green" : "red"}>{label}</Tag>;
}
