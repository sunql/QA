/** 首页展示格式化纯函数（批 6 T8 / i18n 化 T9）。
 *
 * 口径约定：
 * - `formatPercent` 入参**已经是百分数**（`82.5` = 82.5%），不再 ×100。
 *   到货率 `arrivalRate` 由后端按百分数下发（见 `types/home.ts` 注释），
 *   这里若再 ×100 会显示成 8250%（2026-12-08 审查裁决）。
 * - 缺失值一律显示「—」，绝不用 0 冒充。
 *
 * i18n（T9 遗留修复）：
 * 相对时间 / 到期文案**不能**硬编码中文（en-US 界面会漏中文）。
 * 这两个函数返回 `{ key, params }` token，由组件层用 `t(token.key, token.params)`
 * 渲染；键集在 zh-CN.ts / en-US.ts 的 `home.format` 下成对维护。
 */

const MS_PER_DAY = 86_400_000;

/** 需要翻译的展示片段：键名 + 插值参数（组件层用 `t()` 渲染）。 */
export type HomeFormatKey =
  | "home.format.unknown"
  | "home.format.today"
  | "home.format.yesterday"
  | "home.format.daysAgo"
  | "home.format.noDueDate"
  | "home.format.dueInDays"
  | "home.format.dueToday"
  | "home.format.overdueDays";

export interface HomeTextToken {
  key: HomeFormatKey;
  params?: Readonly<Record<string, number>>;
}

const UNKNOWN_TOKEN: HomeTextToken = { key: "home.format.unknown" };
const NO_DUE_DATE_TOKEN: HomeTextToken = { key: "home.format.noDueDate" };

/** 千分位整数展示（`1204` → `1,204`）。 */
export function formatCount(value: number): string {
  return value.toLocaleString("zh-CN");
}

/** 百分数展示（入参已是百分数：`82.5` → `82.5%`）；null/NaN ⇒ `—`。 */
export function formatPercent(rate: number | null): string {
  if (rate === null || Number.isNaN(rate)) return "—";
  return `${rate.toFixed(1)}%`;
}

/** 相对时间 token（今天 / 昨天 / N 天前）；null 或非法时间 ⇒ `—`。 */
export function formatRelativeTime(iso: string | null): HomeTextToken {
  if (!iso) return UNKNOWN_TOKEN;
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return UNKNOWN_TOKEN;
  const diffDays = Math.floor((Date.now() - then) / MS_PER_DAY);
  if (diffDays <= 0) return { key: "home.format.today" };
  if (diffDays === 1) return { key: "home.format.yesterday" };
  return { key: "home.format.daysAgo", params: { n: diffDays } };
}

/** 到期标签 token（剩 N 天 / 今天到期 / 已逾期 N 天）；null 或非法时间 ⇒ `无期限`。 */
export function formatDueLabel(dueAt: string | null): HomeTextToken {
  if (!dueAt) return NO_DUE_DATE_TOKEN;
  const due = new Date(dueAt).getTime();
  if (Number.isNaN(due)) return NO_DUE_DATE_TOKEN;
  const diffDays = Math.ceil((due - Date.now()) / MS_PER_DAY);
  if (diffDays < 0) {
    return { key: "home.format.overdueDays", params: { n: Math.abs(diffDays) } };
  }
  if (diffDays === 0) return { key: "home.format.dueToday" };
  return { key: "home.format.dueInDays", params: { n: diffDays } };
}

/** 组件层统一渲染入口：把 token 交给 `t()`（缺参数时保留占位符，不吞错）。 */
export function renderHomeText(
  token: HomeTextToken,
  t: (key: string, vars?: Readonly<Record<string, string | number | boolean>>) => string,
): string {
  return t(token.key, token.params);
}
