/** NAV-03 为 C 线（NAV-05 视角组件 / NAV-06 应用与采购工作区）预留的插槽。
 *
 * 未提供插槽时不注册空入口：
 * - 视角切换有内置 DataPerspectiveSwitch 兜底（数据中心双视角可用）；
 * - 应用工作区只有占位提示（非可点击假入口），由 NAV-06 提供真实组件。
 * C 线组件通过 NavigationSlotsProvider 注入，接入点由 A 线统一维护。
 */
import { createContext, useContext } from "react";
import type { ComponentType, ReactNode } from "react";

import type { NavCenter, NavPage, NavPerspective } from "../types/menuConfig";
import ApplicationWorkspaceSlot from "./ApplicationWorkspaceSlot";

export interface DataPerspectiveSwitchProps {
  center: NavCenter;
  perspective: NavPerspective | null;
  availablePerspectives: readonly NavPerspective[];
  onChange: (perspective: NavPerspective) => void;
}

export interface ApplicationWorkspaceProps {
  center: NavCenter;
  pages: readonly NavPage[];
  onNavigate: (path: string) => void;
}

export interface NavigationSlots {
  dataPerspectiveSwitch?: ComponentType<DataPerspectiveSwitchProps>;
  applicationWorkspace?: ComponentType<ApplicationWorkspaceProps>;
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

/** App.tsx 默认注入：NAV-09 登记应用工作区默认适配器（视角切换仍用内置兜底）。 */
export const DEFAULT_NAVIGATION_SLOTS: NavigationSlots = {
  applicationWorkspace: ApplicationWorkspaceSlot,
};
