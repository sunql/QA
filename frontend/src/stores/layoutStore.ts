/** 布局偏好 store（设计规范 §4/§5/§7）。
 *
 * **只持久化 sidebarMode**：权限菜单、展开的分组、抽屉开关等临时状态
 * 都不落盘 —— 菜单的 SSOT 是后端，布局偏好才是用户本地选择。
 *
 * - `auto`：按断点自动（≥1440 展开，1024–1439 图标轨）。
 * - `expanded`：用户手动固定展开。
 * - `rail`：用户手动固定 72px 纯图标轨。
 */
import { create } from "zustand";
import { persist } from "zustand/middleware";

export type SidebarMode = "auto" | "expanded" | "rail";

export const LAYOUT_STORAGE_KEY = "easy-ai-layout-v1";

interface LayoutState {
  sidebarMode: SidebarMode;
  setSidebarMode: (mode: SidebarMode) => void;
}

export const useLayoutStore = create<LayoutState>()(
  persist(
    (set) => ({
      sidebarMode: "auto",
      setSidebarMode: (sidebarMode) => set({ sidebarMode }),
    }),
    {
      name: LAYOUT_STORAGE_KEY,
      partialize: (state) => ({ sidebarMode: state.sidebarMode }),
    },
  ),
);
