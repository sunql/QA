/** NAV-09 · 导航树 → C 线应用叶转换（纯函数）测试。 */
import { describe, expect, it } from "vitest";

import {
  applicationLeavesForShell,
  collectAuthorizedCodes,
  collectUtilityPages,
  navPageToApplicationLeaf,
  toApplicationLeaves,
} from "../navigation/navigationLeaves";
import type {
  NavCenter,
  NavPage,
  NavigationConfig,
} from "../types/menuConfig";
import { loadNavFixture } from "./navTestFixtures";

function page(
  code: string,
  path: string,
  sortOrder: number,
  extra: Partial<NavPage> = {},
): NavPage {
  const presentationId = extra.presentationId ?? `${code}#global`;
  return {
    code,
    kind: "page",
    labelKey: code,
    iconCode: null,
    sortOrder,
    path,
    placement: "global",
    flag: null,
    presentationId,
    canonical: true,
    aliasOf: null,
    presentations: [
      {
        id: presentationId,
        perspective: null,
        canonical: true,
        labelKey: code,
      },
    ],
    ...extra,
  };
}

function center(
  code: string,
  sortOrder: number,
  children: NavCenter["children"],
): NavCenter {
  return {
    code,
    kind: "center",
    labelKey: code,
    shortLabelKey: `${code}.short`,
    iconCode: null,
    sortOrder,
    perspectives: [],
    defaultPerspective: null,
    children,
  };
}

function nav(
  centers: NavCenter[],
  utilities: NavPage[] = [],
): NavigationConfig {
  return {
    version: "nav-v1",
    configVersion: "nav-config-v1",
    centers,
    utilities,
    warnings: [],
  };
}

describe("NAV-09 navigationLeaves", () => {
  it("navPageToApplicationLeaf 逐字段映射且默认可见", () => {
    const source = page("item.chase", "/procurement/chase", 20, {
      labelKey: "催货",
      flag: "ENABLE_X",
      placement: "workspace",
    });
    expect(navPageToApplicationLeaf(source)).toEqual({
      code: "item.chase",
      path: "/procurement/chase",
      labelKey: "催货",
      visible: true,
      placement: "workspace",
      flag: "ENABLE_X",
      sortOrder: 20,
    });
  });

  it("转换 NAV-01 业务夹具：中心/分组叶 + utilities 全部输出并按 sortOrder/code 排序", () => {
    const fixture = loadNavFixture("business");
    const leaves = toApplicationLeaves(fixture);
    expect(leaves).toBeDefined();
    const codes = leaves!.map((leaf) => leaf.code);
    expect(codes).toContain("item.businessObjects");
    expect(codes).toContain("item.home");
    expect(leaves!.find((leaf) => leaf.code === "item.home")).toMatchObject({
      path: "/home",
      placement: "utility",
      visible: true,
    });
    for (let index = 1; index < leaves!.length; index += 1) {
      const previous = leaves![index - 1];
      const current = leaves![index];
      const previousOrder = previous.sortOrder ?? 0;
      const currentOrder = current.sortOrder ?? 0;
      expect(
        previousOrder < currentOrder ||
          (previousOrder === currentOrder && previous.code <= current.code),
      ).toBe(true);
    }
  });

  it("同一 code 多投影按 code 去重，且优先 canonical 投影", () => {
    const projection = page("item.ontology", "/ontology", 1, {
      labelKey: "业务语义",
      canonical: false,
      aliasOf: "item.ontology",
      presentationId: "item.ontology#business-semantics",
      presentations: [
        {
          id: "item.ontology#business-semantics",
          perspective: "business",
          canonical: false,
          labelKey: "业务语义",
        },
      ],
    });
    const canonical = page("item.ontology", "/ontology", 30, {
      labelKey: "本体管理",
      canonical: true,
      presentationId: "item.ontology#technical",
    });
    const leaves = toApplicationLeaves(
      nav([
        center("center.data", 40, [
          {
            code: "group.data.business",
            kind: "group",
            labelKey: "业务",
            sortOrder: 10,
            perspectives: ["business"],
            children: [projection],
          },
          {
            code: "group.data.tech",
            kind: "group",
            labelKey: "技术",
            sortOrder: 20,
            perspectives: ["technical"],
            children: [canonical],
          },
        ]),
      ]),
    );
    expect(leaves).toHaveLength(1);
    expect(leaves![0]).toMatchObject({
      code: "item.ontology",
      labelKey: "本体管理",
      sortOrder: 30,
    });
    expect(leaves![0]).not.toHaveProperty("canonical");
  });

  it("跳过无 path 的叶；空导航对象返回 []，null/undefined 返回 undefined", () => {
    const missingPath = page("item.broken", "/x", 1, { path: "" });
    const leaves = toApplicationLeaves(
      nav([center("center.x", 1, [missingPath])]),
    );
    expect(leaves).toEqual([]);
    expect(toApplicationLeaves(nav([]))).toEqual([]);
    expect(toApplicationLeaves(null)).toBeUndefined();
    expect(toApplicationLeaves(undefined)).toBeUndefined();
  });

  it("applicationLeavesForShell：仅在 centers 模式且导航已加载时转换，legacy 返回 undefined", () => {
    const fixture = loadNavFixture("business");
    const fromCenters = applicationLeavesForShell({
      mode: "centers",
      navigation: fixture,
    });
    expect(fromCenters?.map((leaf) => leaf.code)).toEqual(
      toApplicationLeaves(fixture)?.map((leaf) => leaf.code),
    );
    expect(
      applicationLeavesForShell({
        mode: "legacy",
        navigation: fixture,
      }),
    ).toBeUndefined();
    expect(
      applicationLeavesForShell({ mode: "centers", navigation: null }),
    ).toBeUndefined();
  });

  it("collectAuthorizedCodes 与 collectUtilityPages 覆盖全部叶并排序", () => {
    const fixture = nav(
      [
        center("center.app", 20, [
          page("item.chase", "/procurement/chase", 20, {
            placement: "workspace",
          }),
          page("item.copilot", "/procurement/copilot", 10, {
            placement: "workspace",
          }),
        ]),
      ],
      [
        page("item.home", "/home", 10, { placement: "utility" }),
        page("item.changePassword", "/change-password", 5, {
          placement: "utility",
        }),
      ],
    );
    expect([...collectAuthorizedCodes(fixture)].sort()).toEqual([
      "item.changePassword",
      "item.chase",
      "item.copilot",
      "item.home",
    ]);
    expect(collectUtilityPages(fixture).map((item) => item.code)).toEqual([
      "item.changePassword",
      "item.home",
    ]);
    expect(collectAuthorizedCodes(null).size).toBe(0);
    expect(collectUtilityPages(null)).toEqual([]);
  });
});
