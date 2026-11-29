import { describe, expect, it } from "vitest";

import {
  DEFAULT_OPENED_SECTIONS,
  buildNavigation,
  flattenMenuItems,
  resolveActiveNavigation,
  resolveInitialExpandedSections,
} from "../navigation/navigationAdapter";
import type { MenuConfig, MenuItem, MenuSection } from "../types/menuConfig";

function item(code: string, path: string, sortOrder: number): MenuItem {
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

function section(
  code: string,
  sortOrder: number,
  children: MenuItem[],
): MenuSection {
  return {
    code,
    labelKey: `menu.section.${code}`,
    iconCode: null,
    sortOrder,
    permissionCode: null,
    roles: [],
    path: null,
    children,
  };
}

describe("buildNavigation", () => {
  it("分组与子项按 sortOrder 升序，并过滤空分组", () => {
    const config: MenuConfig = {
      version: "1",
      sections: [
        section("section.b", 200, [
          item("item.b2", "/b2", 220),
          item("item.b1", "/b1", 210),
        ]),
        section("section.empty", 150, []),
        section("section.a", 100, [item("item.a", "/a", 110)]),
      ],
    };

    const nav = buildNavigation(config);
    expect(nav.map((entry) => entry.code)).toEqual(["section.a", "section.b"]);
    expect(nav[1].children.map((child) => child.code)).toEqual([
      "item.b1",
      "item.b2",
    ]);
  });

  it("不修改入参（不可变更新）", () => {
    const config: MenuConfig = {
      version: "1",
      sections: [
        section("section.b", 200, [item("item.b2", "/b2", 220)]),
        section("section.a", 100, [item("item.a", "/a", 110)]),
      ],
    };
    const originalSections = config.sections.map((entry) => entry.code);

    buildNavigation(config);

    expect(config.sections.map((entry) => entry.code)).toEqual(originalSections);
  });

  it("null / undefined 返回空数组", () => {
    expect(buildNavigation(null)).toEqual([]);
    expect(buildNavigation(undefined)).toEqual([]);
  });
});

describe("resolveActiveNavigation", () => {
  const sections = [
    section("section.aiAgent", 100, [item("item.chat", "/chat", 110)]),
    section("section.bizConfig", 300, [
      item("item.workflow", "/workflow", 377),
      item("item.workflowDefinitions", "/workflow/definitions", 379),
    ]),
  ];

  it("最长匹配同时给出叶子项与一级分组", () => {
    const active = resolveActiveNavigation(sections, "/workflow/definitions");
    expect(active.item?.code).toBe("item.workflowDefinitions");
    expect(active.section?.code).toBe("section.bizConfig");
  });

  it("无匹配时 section/item 都为 null（不错误高亮）", () => {
    const active = resolveActiveNavigation(sections, "/unknown");
    expect(active.item).toBeNull();
    expect(active.section).toBeNull();
  });
});

describe("resolveInitialExpandedSections", () => {
  const sections = [
    section("section.aiAgent", 100, [item("item.chat", "/chat", 110)]),
    section("section.analytics", 200, [item("item.dataQuality", "/dq", 210)]),
  ];

  it("默认只展开 AI Agent", () => {
    expect(DEFAULT_OPENED_SECTIONS).toEqual(["section.aiAgent"]);
    expect(
      resolveInitialExpandedSections(sections, "section.aiAgent"),
    ).toEqual(["section.aiAgent"]);
  });

  it("当前路由在其它分组时追加该分组", () => {
    expect(
      resolveInitialExpandedSections(sections, "section.analytics"),
    ).toEqual(["section.aiAgent", "section.analytics"]);
  });

  it("未知/不在菜单里的分组被忽略", () => {
    expect(
      resolveInitialExpandedSections(sections, "section.nope"),
    ).toEqual(["section.aiAgent"]);
    expect(resolveInitialExpandedSections(sections, null)).toEqual([
      "section.aiAgent",
    ]);
  });
});

describe("flattenMenuItems", () => {
  it("按分组顺序展开全部叶子项", () => {
    const sections = [
      section("section.a", 1, [
        item("item.a1", "/a1", 1),
        item("item.a2", "/a2", 2),
      ]),
      section("section.b", 2, [item("item.b1", "/b1", 1)]),
    ];
    expect(flattenMenuItems(sections).map((entry) => entry.code)).toEqual([
      "item.a1",
      "item.a2",
      "item.b1",
    ]);
  });
});
