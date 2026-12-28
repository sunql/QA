/** NAV-09 · 新导航 `warnings` 的开发期诊断消费（不向用户展示坏节点）。
 *
 * 契约（docs/nav/contract.md §8.2）：健康分支 200 仍可能带 warnings；前端只在
 * 诊断渠道记录 code/reason，不渲染给用户，也不因 warnings 阻断导航。
 */
import type { NavWarning } from "../types/menuConfig";

export const NAVIGATION_WARNINGS_LOG_TAG = "[nav] navigation warnings";

export type NavWarningLogger = (
  message: string,
  payload: readonly NavWarning[],
) => void;

export function reportNavigationWarnings(
  warnings: readonly NavWarning[] | null | undefined,
  logger: NavWarningLogger = console.warn,
): void {
  if (!warnings || warnings.length === 0) return;
  logger(NAVIGATION_WARNINGS_LOG_TAG, warnings);
}
