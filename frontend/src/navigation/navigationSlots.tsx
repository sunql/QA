/** NAV-03 为 C 线（NAV-05 视角组件）预留的插槽。
 *
 * 未提供插槽时不注册空入口：
 * - 视角切换有内置 DataPerspectiveSwitch 兜底（数据中心双视角可用）；
 * - 采购工作区局部导航由工作区页面自身渲染（`ProcurementWorkspace`），
 *   **不**在二级侧栏重复渲染（契约 §4.2 步骤 6 / NAV-03 §9）；
 *   Q4-C04 移除原 `applicationWorkspace` 侧栏插槽（“局部导航不重复”）。
 * C 线组件通过 NavigationSlotsProvider 注入，接入点由 A 线统一维护。
 */
import { createContext, useContext } from "react";
import type { ComponentType, ReactNode } from "react";

import type { NavCenter, NavPerspective } from "../types/menuConfig";

export interface DataPerspectiveSwitchProps {
  center: NavCenter;
  perspective: NavPerspective | null;
  availablePerspectives: readonly NavPerspective[];
  onChange: (perspective: NavPerspective) => void;
}

export interface NavigationSlots {
  dataPerspectiveSwitch?: ComponentType<DataPerspectiveSwitchProps>;
}

const EMPTY_SLOTS: NavigationSlots = {};
const NavigationSlotsContext = createContext<NavigationSlots>(EMPTY_SLOTS);

export function NavigationSlotsProvider({
  slots,
  children,
}: {
  slots?: NavigationSlots;
  children: ReactNode;
}): JSX.Element {
  return (
    <NavigationSlotsContext.Provider value={slots ?? EMPTY_SLOTS}>
      {children}
    </NavigationSlotsContext.Provider>
  );
}

export function useNavigationSlots(): NavigationSlots {
  return useContext(NavigationSlotsContext);
}

/** App.tsx 默认注入：视角切换仍用内置兜底（无侧栏级插槽）。 */
export const DEFAULT_NAVIGATION_SLOTS: NavigationSlots = {};
