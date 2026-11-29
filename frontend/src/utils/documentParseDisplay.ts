/** 解析块抽屉（批 2a）的纯展示映射：run/块复核状态标签 + locator 文本。 */

import type {
  BlockReviewStatus,
  ParseBlockLocator,
  ParseQualityStatus,
} from "../api/document";

/** 解析运行质量状态 → 标签颜色 / 文案。 */
export const RUN_STATUS_TAG: Record<ParseQualityStatus, { color: string; label: string }> = {
  READY: { color: "green", label: "READY" },
  PENDING: { color: "blue", label: "PENDING" },
  FAILED: { color: "red", label: "FAILED" },
};

/** 块复核状态 → 标签颜色 / 文案。 */
export const REVIEW_STATUS_TAG: Record<BlockReviewStatus, { color: string; label: string }> = {
  AUTO: { color: "default", label: "AUTO" },
  CONFIRMED: { color: "green", label: "CONFIRMED" },
  CORRECTED: { color: "blue", label: "CORRECTED" },
};

/** locator JSONB → 「第 X 页 · 段名」；全空显示破折号。 */
export function formatLocator(locator: ParseBlockLocator | null): string {
  if (!locator) return "—";
  const parts: string[] = [];
  if (locator.page != null) parts.push(`第 ${locator.page} 页`);
  if (locator.sectionName) parts.push(locator.sectionName);
  return parts.length > 0 ? parts.join(" · ") : "—";
}
