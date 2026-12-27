/** 响应式布局断点（设计规范 §4）。
 *
 * | 视口 | 导航形态 |
 * |------|----------|
 * | ≥1280 | 双层固定展开（auto/expanded，默认三栏） |
 * | 1024–1279 | 88px 图标轨，可折叠/展开（点击/悬停浮层） |
 * | 768–1023 | 88px 图标轨，点击覆盖面板 |
 * | <768 | Drawer |
 *
 * 视口判断走 matchMedia（而不是只看 innerWidth）：浏览器端能订阅跨断点
 * 事件；测试/SSR 环境下若 media 信息缺失（所有 query 都不命中）则回落
 * `wide`，保证默认桌面布局可预测。
 */
import { useEffect, useState } from "react";

import type { SidebarMode } from "../stores/layoutStore";

export type ViewportClass = "wide" | "medium" | "overlay" | "mobile";
export type ResponsiveMode = "expanded" | "rail" | "overlay" | "drawer";

export const BREAKPOINTS = {
  wide: 1280,
  desktop: 1024,
  tablet: 768,
} as const;

export const VIEWPORT_QUERIES = {
  wide: `(min-width: ${BREAKPOINTS.wide}px)`,
  desktop: `(min-width: ${BREAKPOINTS.desktop}px)`,
  tablet: `(min-width: ${BREAKPOINTS.tablet}px)`,
  mobile: `(max-width: ${BREAKPOINTS.tablet - 1}px)`,
} as const;

export interface ResponsiveLayout {
  viewport: ViewportClass;
  /** 实际渲染模式（drawer 时 AppLayout 改用 antd Drawer）。 */
  mode: ResponsiveMode;
  /** 当前是否允许「悬停临时展开」浮层（仅图标轨模式）。 */
  canHoverExpand: boolean;
}

function mediaMatches(query: string): boolean {
  if (typeof window === "undefined") return false;
  if (typeof window.matchMedia !== "function") return false;
  return window.matchMedia(query).matches;
}

/** 读取当前视口档位。media 信息缺失时按最宽的桌面档处理。 */
export function readViewportClass(): ViewportClass {
  if (mediaMatches(VIEWPORT_QUERIES.wide)) return "wide";
  if (mediaMatches(VIEWPORT_QUERIES.desktop)) return "medium";
  if (mediaMatches(VIEWPORT_QUERIES.tablet)) return "overlay";
  if (mediaMatches(VIEWPORT_QUERIES.mobile)) return "mobile";
  return "wide";
}

/** 视口 + 用户偏好 → 实际布局模式。 */
export function resolveLayoutMode(
  viewport: ViewportClass,
  sidebarMode: SidebarMode,
): ResponsiveMode {
  switch (viewport) {
    case "mobile":
      return "drawer";
    case "overlay":
      return "overlay";
    case "medium":
      return sidebarMode === "expanded" ? "expanded" : "rail";
    case "wide":
      return sidebarMode === "rail" ? "rail" : "expanded";
  }
}

export function useResponsiveLayout(sidebarMode: SidebarMode): ResponsiveLayout {
  const [viewport, setViewport] = useState<ViewportClass>(() =>
    readViewportClass(),
  );

  useEffect(() => {
    const update = (): void => setViewport(readViewportClass());
    update();

    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const mediaList = Object.values(VIEWPORT_QUERIES).map((query) =>
      window.matchMedia(query),
    );
    mediaList.forEach((media) => {
      if (typeof media.addEventListener === "function") {
        media.addEventListener("change", update);
      } else {
        media.addListener(update);
      }
    });
    window.addEventListener("resize", update);

    return () => {
      mediaList.forEach((media) => {
        if (typeof media.removeEventListener === "function") {
          media.removeEventListener("change", update);
        } else {
          media.removeListener(update);
        }
      });
      window.removeEventListener("resize", update);
    };
  }, []);

  const mode = resolveLayoutMode(viewport, sidebarMode);
  return { viewport, mode, canHoverExpand: mode === "rail" };
}
