/** 样板作用域在**外壳根节点**上的挂载行为（V1.3 · UI-V01 / UI-V05）渲染层测试。
 *
 * 纯函数正确 ≠ 真的挂上了：本文件渲染真实外壳，读取根节点的 inline style，
 * 断言 ① 样板路由 + 浅色 ⇒ 挂载标准值；② 普通路由 ⇒ 不挂载；
 * ③ 样板路由 + 暗色 ⇒ 不挂载（暗色模式不受试验样式影响）。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { waitFor } from "@testing-library/react";

import { useThemeStore } from "../stores/themeStore";
import { NAV_SAMPLE_SCOPE_VARS } from "../theme/navSampleScope";
import { renderShell, sevenCentersNav } from "./navShellHelpers";

const navMock = vi.hoisted(() => vi.fn());
const legacyMock = vi.hoisted(() => vi.fn());
vi.mock("../api/menuConfig", () => ({
  fetchNavigationConfig: navMock,
  fetchMenuConfig: legacyMock,
}));

const homeApiMock = vi.hoisted(() => ({
  fetchHomeFavorites: vi.fn().mockResolvedValue([]),
  saveHomeFavorites: vi.fn().mockResolvedValue([]),
}));
vi.mock("../api/home", () => homeApiMock);
vi.mock("../components/MessageBell", () => ({
  default: () => null,
}));

/** 读取外壳根节点（.centersShell / .appShell）的 inline style 变量。 */
function shellScopeVars(): Record<string, string> {
  const shell =
    document.querySelector<HTMLElement>("[class*='centersShell']") ??
    document.querySelector<HTMLElement>("[class*='appShell']");
  if (!shell) return {};
  const out: Record<string, string> = {};
  for (const key of Object.keys(NAV_SAMPLE_SCOPE_VARS)) {
    const value = shell.style.getPropertyValue(key);
    if (value) out[key] = value;
  }
  return out;
}

describe("样板作用域挂载", () => {
  beforeEach(() => {
    navMock.mockResolvedValue(sevenCentersNav());
    legacyMock.mockResolvedValue({ version: "0", sections: [] });
    useThemeStore.setState({ isDark: false });
  });

  afterEach(() => {
    vi.clearAllMocks();
    useThemeStore.setState({ isDark: false });
  });

  it("样板路由 + 浅色 ⇒ 外壳根节点挂载标准值", async () => {
    renderShell({ path: "/business-objects" });
    await waitFor(() => {
      expect(Object.keys(shellScopeVars()).length).toBeGreaterThan(0);
    });
    expect(shellScopeVars()["--header-height"]).toBe("64px");
    expect(shellScopeVars()["--page-title-font-size"]).toBe("20px");
    expect(shellScopeVars()["--nav-published-color"]).toBe("#21966a");
  });

  it("普通路由 ⇒ 不挂载（关闭样板即原样）", async () => {
    renderShell({ path: "/qa" });
    await waitFor(() => {
      expect(document.querySelector("[class*='centersShell']")).not.toBeNull();
    });
    expect(shellScopeVars()).toEqual({});
  });

  it("样板路由 + 暗色模式 ⇒ 不挂载（暗色不受试验样式影响）", async () => {
    useThemeStore.setState({ isDark: true });
    renderShell({ path: "/business-objects" });
    await waitFor(() => {
      expect(document.querySelector("[class*='centersShell']")).not.toBeNull();
    });
    expect(shellScopeVars()).toEqual({});
  });
});
