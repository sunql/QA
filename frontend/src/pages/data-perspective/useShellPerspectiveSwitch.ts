/**
 * DEV-07 · 「壳是否已提供视角切换入口」判定。
 *
 * 契约依据（UI-V04 任务书 §3.3「七中心样板只在导航提供切换」/ §5「双权限恰一处」）：
 * 七中心壳（`NavigationOutletContext.mode === "centers"`）内，视角切换入口唯一位于
 * 二级栏导航（宽屏二级栏列 / 1024–1279 图标轨浮层 / <768 抽屉导航），页内切换器让位，
 * 避免同一屏出现两组视角切换入口（V1.3 视觉验收标准「双视角只一组」）。
 *
 * 旧壳（legacy）与页内独立挂载（无壳上下文）返回 false ⇒ 页内入口保留。
 */
import { useOutletContext } from "react-router-dom";

import type { NavigationOutletContext } from "../../navigation/navigationContext";

/** 七中心壳是否已提供视角切换入口（二级栏导航）。 */
export function useShellProvidesPerspectiveSwitch(): boolean {
  const context = useOutletContext<NavigationOutletContext | null>();
  return context?.mode === "centers";
}
