import { describe, expect, it } from "vitest";

import {
  findActiveItem,
  findActiveSection,
  isRouteMatch,
  normalizePath,
} from "../navigation/routeMatcher";
import type { MenuItem, MenuSection } from "../types/menuConfig";

function item(
  code: string,
  path: string | null,
  sortOrder = 0,
): MenuItem {
  return {
    code,
    labelKey: `menu.item.${code}`,
    iconCode: null,
    sortOrder,
    permissionCode: null,
    roles: [],
    path,
  };
}

function section(code: string, children: MenuItem[]): MenuSection {
  return {
    ...item(code, null),
    labelKey: `menu.section.${code}`,
    children,
  };
}

describe("normalizePath", () => {
  it("去掉末尾斜杠并把空串归一为 /", () => {
    expect(normalizePath("/a/")).toBe("/a");
    expect(normalizePath("/a///")).toBe("/a");
    expect(normalizePath("/")).toBe("/");
    expect(normalizePath("")).toBe("/");
  });

  it("忽略 query 与 hash", () => {
    expect(normalizePath("/a/b?x=1#h")).toBe("/a/b");
  });
});

describe("isRouteMatch", () => {
  it("精确相等命中", () => {
    expect(isRouteMatch("/workflow", "/workflow")).toBe(true);
  });

  it("子路径命中（以 target/ 为边界）", () => {
    expect(isRouteMatch("/workflow/definitions", "/workflow")).toBe(true);
  });

  it("路径边界：/workflows 不得被 /workflow 命中", () => {
    expect(isRouteMatch("/workflows", "/workflow")).toBe(false);
    expect(isRouteMatch("/workflow-x", "/workflow")).toBe(false);
  });

  it("根路径只做精确匹配", () => {
    expect(isRouteMatch("/", "/")).toBe(true);
    expect(isRouteMatch("/chat", "/")).toBe(false);
  });
});

describe("findActiveItem", () => {
  const items = [
    item("item.workflow", "/workflow"),
    item("item.workflowDefinitions", "/workflow/definitions"),
    item("item.chat", "/chat"),
    item("item.noPath", null),
  ];

  it("按最长路径匹配（子路由不被父路由抢走）", () => {
    expect(findActiveItem(items, "/workflow/definitions")?.code).toBe(
      "item.workflowDefinitions",
    );
    expect(findActiveItem(items, "/workflow")?.code).toBe("item.workflow");
  });

  it("无匹配返回 null（不回落第一个菜单项）", () => {
    expect(findActiveItem(items, "/no-such-page")).toBeNull();
  });

  it("path 为 null 的项永不命中", () => {
    expect(findActiveItem(items, "/")?.code).not.toBe("item.noPath");
  });
});

describe("findActiveSection", () => {
  const sections = [
    section("section.aiAgent", [item("item.chat", "/chat")]),
    section("section.bizConfig", [
      item("item.workflow", "/workflow"),
      item("item.workflowDefinitions", "/workflow/definitions"),
    ]),
  ];

  it("按叶子 code 找到所属分组", () => {
    expect(findActiveSection(sections, "item.workflowDefinitions")?.code).toBe(
      "section.bizConfig",
    );
  });

  it("null / 未知 code 返回 null", () => {
    expect(findActiveSection(sections, null)).toBeNull();
    expect(findActiveSection(sections, "item.nope")).toBeNull();
  });
});
