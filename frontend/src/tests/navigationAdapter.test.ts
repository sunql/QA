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

  it("透传后端字段：permissionCode/roles 与其余字段原样保留（权限逻辑消费）", () => {
    // permissionCode / roles 在导航渲染之外还被权限判断消费（设计 §8：
    // 「permissionCode、roles 原样保留」）。适配器只排序/过滤，不得重建对象
    // 或丢弃字段 —— 这里同时断言**对象同一性**（未被克隆）与逐字段值。
    const roles = ["admin", "auditor"];
    const child: MenuItem = {
      ...item("item.custom", "/custom", 120),
      labelKey: "menu.item.custom",
      iconCode: "shield",
      permissionCode: "perm.custom.read",
      roles,
    };
    const parent: MenuSection = {
      ...section("section.custom", 100, [child]),
      labelKey: "menu.section.custom",
      iconCode: "setting",
      permissionCode: "perm.section.custom.read",
      roles: ["admin"],
    };
    const config: MenuConfig = { version: "1", sections: [parent] };

    const [navSection] = buildNavigation(config);

    expect(navSection.permissionCode).toBe("perm.section.custom.read");
    expect(navSection.roles).toEqual(["admin"]);
    expect(navSection.labelKey).toBe("menu.section.custom");
    expect(navSection.iconCode).toBe("setting");
    // 叶子对象与入参是同一个引用 ⇒ sort 没有重建/丢字段。
    expect(navSection.children[0]).toBe(child);
    expect(navSection.children[0]).toMatchObject({
      code: "item.custom",
      labelKey: "menu.item.custom",
      iconCode: "shield",
      sortOrder: 120,
      permissionCode: "perm.custom.read",
      roles: ["admin", "auditor"],
      path: "/custom",
    });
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

  // 真实深路由（对照 App.tsx 的 Route 定义）：详情/导出等深层路径必须归到
  // 父级菜单项，否则用户在详情页时导航会丢高亮。最长路径匹配负责这点
  // （设计 §8「匹配授权菜单后按路径长度降序选最精确项」）。
  describe("真实深路由归属父菜单", () => {
    const realSections = [
      section("section.documents", 100, [
        item("item.documents", "/documents", 110),
      ]),
      section("section.aiAgent", 200, [
        item("item.agentRegistry", "/agents", 210),
        item("item.agentRuntime", "/agents/run", 220),
      ]),
      section("section.procurement", 300, [
        item("item.chase", "/procurement/chase", 310),
        item("item.copilot", "/procurement/copilot", 320),
      ]),
    ];

    it.each([
      ["/documents/123", "item.documents", "section.documents"],
      ["/agents/run/45", "item.agentRuntime", "section.aiAgent"],
      [
        "/procurement/chase/export",
        "item.chase",
        "section.procurement",
      ],
    ])(
      "%s 归属 %s（分组 %s）",
      (pathname, itemCode, sectionCode) => {
        const active = resolveActiveNavigation(realSections, pathname);
        expect(active.item?.code).toBe(itemCode);
        expect(active.section?.code).toBe(sectionCode);
      },
    );

    it("带 query/hash 与末尾斜杠的深路由仍归属父菜单", () => {
      const active = resolveActiveNavigation(
        realSections,
        "/documents/123/?tab=chunks#top",
      );
      expect(active.item?.code).toBe("item.documents");
    });

    it("/profile 这类不在菜单里的真实路由 ⇒ 不高亮任何菜单项", () => {
      // 无效/无授权路由的兜底：匹配器返回 null，UI 不错误高亮（设计 §8）。
      const active = resolveActiveNavigation(realSections, "/profile");
      expect(active.item).toBeNull();
      expect(active.section).toBeNull();
    });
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
