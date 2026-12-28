import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import {
  BREAKPOINTS,
  VIEWPORT_QUERIES,
  readViewportClass,
  resolveLayoutMode,
  useResponsiveLayout,
  type ViewportClass,
} from "../hooks/useResponsiveLayout";
import type { SidebarMode } from "../stores/layoutStore";

const originalMatchMedia = window.matchMedia;

const VIEWPORT_MATCHES: Record<ViewportClass, string[]> = {
  wide: [VIEWPORT_QUERIES.wide],
  medium: [VIEWPORT_QUERIES.desktop],
  overlay: [VIEWPORT_QUERIES.tablet],
  mobile: [VIEWPORT_QUERIES.mobile],
};

function mockViewport(viewport: ViewportClass): void {
  const matches = VIEWPORT_MATCHES[viewport];
  window.matchMedia = ((query: string) =>
    ({
      matches: matches.includes(query),
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }) as unknown as MediaQueryList) as typeof window.matchMedia;
}

afterEach(() => {
  window.matchMedia = originalMatchMedia;
});

describe("readViewportClass", () => {
  it.each([
    ["wide", "wide"],
    ["medium", "medium"],
    ["overlay", "overlay"],
    ["mobile", "mobile"],
  ] as const)("%s 视口 → %s 档位", (viewport, expected) => {
    mockViewport(viewport);
    expect(readViewportClass()).toBe(expected);
  });

  it("无 media 信息（jsdom 兜底）按宽屏处理", () => {
    // setup.ts 的 matchMedia 对所有 query 都返回 false。
    expect(readViewportClass()).toBe("wide");
  });
});

describe("resolveLayoutMode", () => {
  it.each([
    ["wide", "auto", "expanded"],
    ["wide", "expanded", "expanded"],
    ["wide", "rail", "rail"],
    ["medium", "auto", "rail"],
    ["medium", "rail", "rail"],
    ["medium", "expanded", "expanded"],
    ["overlay", "auto", "overlay"],
    ["overlay", "expanded", "overlay"],
    ["mobile", "auto", "drawer"],
  ] as const)("%s + %s → %s", (viewport, sidebarMode, expected) => {
    expect(resolveLayoutMode(viewport, sidebarMode as SidebarMode)).toBe(
      expected,
    );
  });
});

describe("useResponsiveLayout 断点", () => {
  it.each([
    ["wide", "auto", "expanded", false],
    ["medium", "auto", "rail", true],
    ["overlay", "auto", "overlay", false],
    ["mobile", "auto", "drawer", false],
    ["wide", "rail", "rail", true],
  ] as const)(
    "%s 视口 + %s 偏好 → mode=%s, hover=%s",
    (viewport, sidebarMode, expectedMode, expectedHover) => {
      mockViewport(viewport);
      const { result } = renderHook(() =>
        useResponsiveLayout(sidebarMode as SidebarMode),
      );
      expect(result.current.mode).toBe(expectedMode);
      expect(result.current.canHoverExpand).toBe(expectedHover);
    },
  );

  it("断点常量与设计 §4 对齐", () => {
    expect(BREAKPOINTS).toEqual({ wide: 1280, desktop: 1024, tablet: 768 });
    expect(VIEWPORT_QUERIES.wide).toBe("(min-width: 1280px)");
    expect(VIEWPORT_QUERIES.desktop).toBe("(min-width: 1024px)");
    expect(VIEWPORT_QUERIES.tablet).toBe("(min-width: 768px)");
  });
});
