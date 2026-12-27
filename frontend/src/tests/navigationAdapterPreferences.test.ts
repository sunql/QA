/** NAV-03：按身份记忆最近有权页（localStorage，按 user + 中心隔离）。 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  NAVIGATION_PREFERENCES_KEY,
  clearNavigationPreferences,
  getRememberedCenterPath,
  readNavigationPreferences,
  rememberCenterPath,
} from "../navigation/navigationPreferences";

describe("navigationPreferences", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("按用户 + 中心记忆路径；不同用户/中心互不覆盖", () => {
    rememberCenterPath(1, "center.data", "/business-objects");
    rememberCenterPath(1, "center.ops", "/models");
    rememberCenterPath(2, "center.data", "/local-import");

    expect(getRememberedCenterPath(1, "center.data")).toBe("/business-objects");
    expect(getRememberedCenterPath(1, "center.ops")).toBe("/models");
    expect(getRememberedCenterPath(2, "center.data")).toBe("/local-import");
    expect(getRememberedCenterPath(3, "center.data")).toBeNull();
    expect(getRememberedCenterPath(null, "center.data")).toBeNull();
  });

  it("持久化到固定 key，结构可解析", () => {
    rememberCenterPath(7, "center.data", "/business-objects?tab=x");
    const raw = localStorage.getItem(NAVIGATION_PREFERENCES_KEY);
    expect(raw).not.toBeNull();
    const parsed = JSON.parse(raw!) as {
      centerPaths: Record<string, Record<string, string>>;
    };
    expect(parsed.centerPaths["user:7"]["center.data"]).toBe(
      "/business-objects?tab=x",
    );
  });

  it("更新同一用户同一中心为不可变更新（保留其它条目）", () => {
    rememberCenterPath(1, "center.data", "/a");
    rememberCenterPath(1, "center.ops", "/b");
    rememberCenterPath(1, "center.data", "/c");
    expect(getRememberedCenterPath(1, "center.data")).toBe("/c");
    expect(getRememberedCenterPath(1, "center.ops")).toBe("/b");
  });

  it("损坏/非法 JSON 回落为空偏好，不抛错", () => {
    localStorage.setItem(NAVIGATION_PREFERENCES_KEY, "{not-json");
    expect(readNavigationPreferences()).toEqual({ centerPaths: {} });
    expect(getRememberedCenterPath(1, "center.data")).toBeNull();
  });

  it("形状不合法（缺少 centerPaths）同样回落空偏好", () => {
    localStorage.setItem(NAVIGATION_PREFERENCES_KEY, JSON.stringify({ foo: 1 }));
    expect(readNavigationPreferences()).toEqual({ centerPaths: {} });
  });

  it("localStorage 写失败不抛错（不影响导航）", () => {
    const setItem = vi
      .spyOn(Storage.prototype, "setItem")
      .mockImplementation(() => {
        throw new Error("quota exceeded");
      });
    expect(() =>
      rememberCenterPath(1, "center.data", "/business-objects"),
    ).not.toThrow();
    setItem.mockRestore();
  });

  it("clearNavigationPreferences 清空记忆", () => {
    rememberCenterPath(1, "center.data", "/business-objects");
    clearNavigationPreferences();
    expect(getRememberedCenterPath(1, "center.data")).toBeNull();
  });
});
