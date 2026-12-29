/** 窄屏判定（<1024px）——工具条在窄屏把筛选控件收进「筛选面板」。
 *
 * 复用仓库统一的断点常量（`hooks/useResponsiveLayout`），避免本包另起一套阈值：
 * `readViewportClass()` 把 <1024px 归为 "overlay"/"mobile" 两档。
 * ⚠️ 为什么不是只在 <768px 才收面板：1024 档仍可能带二级导航（236px），
 *    宽筛选行（域选择 + 状态 + 视图 + 数量 ≈ 600px 常驻）在 768～1023 之间
 *    会把搜索框挤到不可用 ⇒ 该区间一并收进面板。
 * 缺 media 信息时（jsdom / SSR）按宽屏处理 ⇒ 桌面首屏永远看到完整筛选行，
 * 不会因为探测失败把用户挡进面板里。
 */

import { useEffect, useState } from "react";

import {
  BREAKPOINTS,
  readViewportClass,
} from "../../hooks/useResponsiveLayout";

/** 视为「窄屏」的档位（<1024px）。 */
const NARROW_VIEWPORTS = new Set(["overlay", "mobile"]);

/** 窄屏 media 查询：<1024px（与 BREAKPOINTS.desktop 对齐）。 */
const NARROW_MEDIA_QUERY = `(max-width: ${BREAKPOINTS.desktop - 1}px)`;

function isNarrowViewport(): boolean {
  return NARROW_VIEWPORTS.has(readViewportClass());
}

export function useNarrowViewport(): boolean {
  const [isNarrow, setIsNarrow] = useState(isNarrowViewport);

  useEffect(() => {
    const update = (): void => setIsNarrow(isNarrowViewport());
    update();
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    // 监听窄屏边界：跨过 1024px 时在「宽筛选行」与「筛选面板」之间切换
    const media = window.matchMedia(NARROW_MEDIA_QUERY);
    media.addEventListener?.("change", update);
    window.addEventListener("resize", update);
    return () => {
      media.removeEventListener?.("change", update);
      window.removeEventListener("resize", update);
    };
  }, []);

  return isNarrow;
}
