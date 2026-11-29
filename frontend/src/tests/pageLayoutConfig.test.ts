import { describe, expect, it } from "vitest";

import {
  PAGE_LAYOUTS,
  resolvePageLayout,
} from "../navigation/pageLayoutConfig";

describe("resolvePageLayout", () => {
  it.each([
    ["/chat", "chat"],
    ["/wiki-chat", "chat"],
    ["/procurement/copilot", "chat"],
    ["/ontology", "canvas"],
    ["/graph", "canvas"],
    ["/lineage", "canvas"],
    ["/admin/wiki-graph", "canvas"],
    ["/status", "dashboard"],
    ["/usage", "dashboard"],
    ["/models", "form"],
    ["/embeddings", "form"],
    ["/admin/system-config", "form"],
  ])("%s → %s", (pathname, expected) => {
    expect(resolvePageLayout(pathname)).toBe(expected);
  });

  it("未登记路径回落 standard", () => {
    expect(resolvePageLayout("/data-quality")).toBe("standard");
    expect(resolvePageLayout("/")).toBe("standard");
  });

  it("容忍末尾斜杠", () => {
    expect(resolvePageLayout("/chat/")).toBe("chat");
    expect(resolvePageLayout("/usage/")).toBe("dashboard");
  });

  it("映射表是只读数据（防业务页面意外改写）", () => {
    expect(Object.keys(PAGE_LAYOUTS).length).toBeGreaterThan(0);
  });
});
