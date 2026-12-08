/** 首页展示格式化纯函数（批 6 T8）。
 *
 * 口径约定：
 * - `formatPercent` 入参**已经是百分数**（`82.5` = 82.5%），不再 ×100。
 *   到货率 `arrivalRate` 由后端按百分数下发（见 `types/home.ts` 注释），
 *   这里若再 ×100 会显示成 8250%（2026-12-08 审查裁决）。
 * - 缺失值一律显示「—」，绝不用 0 冒充。
 */

const MS_PER_DAY = 86_400_000;
const UNKNOWN = "—";
const NO_DUE_DATE = "无期限";

/** 千分位整数展示（`1204` → `1,204`）。 */
export function formatCount(value: number): string {
  return value.toLocaleString("zh-CN");
}

/** 百分数展示（入参已是百分数：`82.5` → `82.5%`）；null/NaN ⇒ `—`。 */
export function formatPercent(rate: number | null): string {
  if (rate === null || Number.isNaN(rate)) return UNKNOWN;
  return `${rate.toFixed(1)}%`;
}

/** 相对时间（今天 / 昨天 / N 天前）；null 或非法时间 ⇒ `—`。 */
export function formatRelativeTime(iso: string | null): string {
  if (!iso) return UNKNOWN;
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return UNKNOWN;
  const diffDays = Math.floor((Date.now() - then) / MS_PER_DAY);
  if (diffDays <= 0) return "今天";
  if (diffDays === 1) return "昨天";
  return `${diffDays} 天前`;
}

/** 到期标签（剩 N 天 / 今天到期 / 已逾期 N 天）；null 或非法时间 ⇒ `无期限`。 */
export function formatDueLabel(dueAt: string | null): string {
  if (!dueAt) return NO_DUE_DATE;
  const due = new Date(dueAt).getTime();
  if (Number.isNaN(due)) return NO_DUE_DATE;
  const diffDays = Math.ceil((due - Date.now()) / MS_PER_DAY);
  if (diffDays < 0) return `已逾期 ${Math.abs(diffDays)} 天`;
  if (diffDays === 0) return "今天到期";
  return `剩 ${diffDays} 天`;
}
