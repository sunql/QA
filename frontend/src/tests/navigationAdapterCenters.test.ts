/** NAV-03：七中心导航适配器（纯函数，不可变）。
 *
 * 覆盖：排序/空分组剔除、视角过滤、单页中心、中心默认入口（含采购
 * workspace 优先级 D3）、默认落地规则 D1/D2/D9、路由叶子展开、初始展开组、
 * 输入不变异、空配置安全。
 */
import { describe, expect, it } from "vitest";

import {
  collectRouteEntries,
  filterCenterByPerspective,
  isSinglePageCenter,
  normalizeNavigation,
  pageMatchesPerspective,
  resolveCenterEntryPath,
  resolveCenterPerspective,
  resolveDefaultLandingPath,
  resolveInitialExpandedGroups,
} from "../navigation/centerNavigationAdapter";
import type {
  NavCenter,
  NavGroup,
  NavPage,
  NavigationConfig,
} from "../types/menuConfig";
import { loadNavFixture } from "./navTestFixtures";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

function page(
  code: string,
  path: string,
  sortOrder: number,
  extra: Partial<NavPage> = {},
): NavPage {
  const presentationId = `${code}#global`;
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

function group(
  code: string,
  sortOrder: number,
  children: NavPage[],
  perspectives: NavGroup["perspectives"] = [],
): NavGroup {
  return {
    code,
    kind: "group",
    labelKey: code,
    sortOrder,
    perspectives,
    children,
  };
}

function center(
  code: string,
  sortOrder: number,
  children: NavCenter["children"],
  extra: Partial<NavCenter> = {},
): NavCenter {
  return {
    code,
    kind: "center",
    labelKey: code,
    shortLabelKey: `${code}.short`,
    iconCode: "cluster",
    sortOrder,
    perspectives: [],
    defaultPerspective: null,
    children,
    ...extra,
  };
}

function config(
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

describe("normalizeNavigation", () => {
  it("按 sortOrder 排序中心/分组/叶子，剔除空分组与空中心，输入不变异", () => {
    const input = config(
      [
        center("center.b", 20, [
          group("group.b2", 20, [page("item.b2", "/b2", 20)]),
          group("group.empty", 30, []),
          group("group.b1", 10, [page("item.b1", "/b1", 10)]),
        ]),
        center("center.empty", 15, []),
        center("center.a", 10, [page("item.a", "/a", 10)]),
      ],
      [page("item.home", "/home", 20), page("item.home2", "/home2", 10)],
    );
    const before = JSON.stringify(input);

    const normalized = normalizeNavigation(input);

    expect(normalized.centers.map((c) => c.code)).toEqual([
      "center.a",
      "center.b",
    ]);
    expect(normalized.centers[1].children.map((c) => c.code)).toEqual([
      "group.b1",
      "group.b2",
    ]);
    expect(normalized.utilities.map((u) => u.code)).toEqual([
      "item.home2",
      "item.home",
    ]);
    expect(JSON.stringify(input)).toBe(before);
  });

  it("null / undefined 返回空导航", () => {
    const normalized = normalizeNavigation(null);
    expect(normalized.centers).toEqual([]);
    expect(normalized.utilities).toEqual([]);
    expect(normalized.warnings).toEqual([]);
    expect(normalizeNavigation(undefined).centers).toEqual([]);
  });

  it("保留 warnings 与版本字段", () => {
    const normalized = normalizeNavigation({
      ...loadNavFixture("business"),
      warnings: [{ code: "x", reason: "CYCLE" }],
    });
    expect(normalized.version).toBe("nav-v1");
    expect(normalized.configVersion).toBe("nav-config-v1");
    expect(normalized.warnings).toEqual([{ code: "x", reason: "CYCLE" }]);
  });
});

describe("视角过滤", () => {
  const dualCenter = center(
    "center.data",
    40,
    [
      group(
        "group.data.business.architecture",
        10,
        [
          page("item.businessObjects", "/business-objects", 20, {
            presentationId: "item.businessObjects#business",
            presentations: [
              {
                id: "item.businessObjects#business",
                perspective: "business",
                canonical: true,
                labelKey: "业务对象",
              },
            ],
          }),
        ],
        ["business"],
      ),
      group(
        "group.data.tech.ingest",
        60,
        [
          page("item.localImport", "/local-import", 10, {
            presentationId: "item.localImport#technical",
            presentations: [
              {
                id: "item.localImport#technical",
                perspective: "technical",
                canonical: true,
                labelKey: "本地数据初始化",
              },
            ],
          }),
        ],
        ["technical"],
      ),
    ],
    {
      perspectives: ["business", "technical"],
      defaultPerspective: "business",
    },
  );

  it("业务视角只保留业务组，技术视角只保留技术组", () => {
    const business = filterCenterByPerspective(dualCenter, "business");
    expect(business?.children.map((c) => c.code)).toEqual([
      "group.data.business.architecture",
    ]);
    const technical = filterCenterByPerspective(dualCenter, "technical");
    expect(technical?.children.map((c) => c.code)).toEqual([
      "group.data.tech.ingest",
    ]);
    // 原对象保持不变
    expect(dualCenter.children).toHaveLength(2);
  });

  it("按组视角过滤后为空 ⇒ 返回 null（不注册空入口）", () => {
    expect(filterCenterByPerspective(dualCenter, null)).not.toBeNull();
    const onlyBusiness: NavCenter = {
      ...dualCenter,
      perspectives: ["business"],
      children: [dualCenter.children[0]],
    };
    expect(filterCenterByPerspective(onlyBusiness, "technical")).toBeNull();
  });

  it("pageMatchesPerspective 按 presentations 的 perspective 判定", () => {
    const techPage = page("item.ontology", "/ontology", 10, {
      presentations: [
        {
          id: "item.ontology#technical",
          perspective: "technical",
          canonical: true,
          labelKey: "本体管理",
        },
      ],
    });
    expect(pageMatchesPerspective(techPage, "technical")).toBe(true);
    expect(pageMatchesPerspective(techPage, "business")).toBe(false);
    expect(pageMatchesPerspective(techPage, null)).toBe(true);
  });

  it("resolveCenterPerspective：优先合法偏好，否则默认视角，再首个", () => {
    expect(resolveCenterPerspective(dualCenter, "technical")).toBe("technical");
    expect(resolveCenterPerspective(dualCenter, "business")).toBe("business");
    expect(resolveCenterPerspective(dualCenter, null)).toBe("business");
    const noDefault: NavCenter = {
      ...dualCenter,
      defaultPerspective: null,
    };
    expect(resolveCenterPerspective(noDefault, null)).toBe("business");
    expect(
      resolveCenterPerspective({ ...dualCenter, perspectives: [] }, null),
    ).toBeNull();
  });
});

describe("单页中心与默认入口", () => {
  it("单页中心（直接页或单组单页）可直达", () => {
    const qa = center("center.qa", 10, [page("item.chat", "/chat", 10)]);
    expect(isSinglePageCenter(qa, null)).toBe(true);
    const oneGroup = center("center.one", 10, [
      group("group.one", 10, [page("item.one", "/one", 10)]),
    ]);
    expect(isSinglePageCenter(oneGroup, null)).toBe(true);
    const fixture = normalizeNavigation(loadNavFixture("business"));
    expect(isSinglePageCenter(fixture.centers[0], "business")).toBe(false);
  });

  it("默认入口取首个 global 叶；记住路径仍可用时优先记忆", () => {
    const fixture = normalizeNavigation(loadNavFixture("business"));
    const dataCenter = fixture.centers[0];
    expect(resolveCenterEntryPath(dataCenter, "business")).toBe(
      "/data-domains",
    );
    expect(
      resolveCenterEntryPath(dataCenter, "business", "/business-objects"),
    ).toBe("/business-objects");
  });

  it("记忆路径不在该中心/视角 ⇒ 回落默认入口", () => {
    const fixture = normalizeNavigation(loadNavFixture("business"));
    const dataCenter = fixture.centers[0];
    expect(
      resolveCenterEntryPath(dataCenter, "business", "/procurement/chase"),
    ).toBe("/data-domains");
    expect(
      resolveCenterEntryPath(dataCenter, "technical", "/business-objects"),
    ).toBe("/data-domains");
  });

  it("记忆路径是详情/query 深链（前缀归属叶）仍保留", () => {
    const fixture = normalizeNavigation(loadNavFixture("business"));
    const dataCenter = fixture.centers[0];
    expect(
      resolveCenterEntryPath(
        dataCenter,
        "business",
        "/business-objects/SUPPLIER?tab=fields",
      ),
    ).toBe("/business-objects/SUPPLIER?tab=fields");
  });

  it("应用中心（center.app）：点中心固定先落应用目录 /applications（有记忆路径也一样）", () => {
    const appCenter = center("center.app", 20, [
      group("group.app.procurement", 30, [
        page("item.procurementCopilot", "/procurement/copilot", 9, {
          placement: "workspace",
        }),
      ]),
      group("group.app.design", 10, [
        page("item.aiApplications", "/admin/ai-applications", 1),
      ]),
    ]);
    expect(resolveCenterEntryPath(appCenter, null)).toBe("/applications");
    expect(
      resolveCenterEntryPath(appCenter, null, "/procurement/copilot"),
    ).toBe("/applications");
    const fixture = normalizeNavigation(loadNavFixture("procurement"));
    expect(resolveCenterEntryPath(fixture.centers[0], null)).toBe(
      "/applications",
    );
  });

  it("仅 workspace 子功能：默认入口按 D3 优先级（copilot > agents > pending > chase）", () => {
    const reordered = center("center.procurementOnly", 20, [
      group(
        "group.app.procurement",
        30,
        [
          page("item.procurementChase", "/procurement/chase", 1, {
            placement: "workspace",
          }),
          page("item.procurementAgents", "/procurement/agents", 2, {
            placement: "workspace",
          }),
          page("item.procurementPendingDelivery", "/procurement/pending-delivery", 3, {
            placement: "workspace",
          }),
        ],
        [],
      ),
    ]);
    expect(resolveCenterEntryPath(reordered, null)).toBe(
      "/procurement/agents",
    );
    const withCopilot = center("center.procurementOnly", 20, [
      group(
        "group.app.procurement",
        30,
        [
          page("item.procurementChase", "/procurement/chase", 1, {
            placement: "workspace",
          }),
          page("item.procurementCopilot", "/procurement/copilot", 9, {
            placement: "workspace",
          }),
        ],
        [],
      ),
    ]);
    expect(resolveCenterEntryPath(withCopilot, null)).toBe(
      "/procurement/copilot",
    );
  });

  it("单页中心默认入口直达该页", () => {
    const qa = center("center.qa", 10, [page("item.chat", "/chat", 10)]);
    expect(resolveCenterEntryPath(qa, null)).toBe("/chat");
  });
});

describe("resolveDefaultLandingPath（D1/D2/D3/D9）", () => {
  it("有 item.home ⇒ /home", () => {
    expect(
      resolveDefaultLandingPath(normalizeNavigation(loadNavFixture("business"))),
    ).toBe("/home");
  });

  it("无 home 有 chat ⇒ /chat", () => {
    const nav = normalizeNavigation(
      config(
        [center("center.qa", 10, [page("item.chat", "/chat", 10)])],
        [],
      ),
    );
    expect(resolveDefaultLandingPath(nav)).toBe("/chat");
  });

  it("无 home/chat ⇒ 首个有效 global 叶（按中心/分组/叶顺序）", () => {
    const nav = normalizeNavigation(loadNavFixture("technical"));
    expect(resolveDefaultLandingPath(nav)).toBe("/local-import");
  });

  it("仅采购 workspace ⇒ 首个有权子功能（D3 优先级）", () => {
    expect(
      resolveDefaultLandingPath(
        normalizeNavigation(loadNavFixture("procurement")),
      ),
    ).toBe("/procurement/copilot");
  });

  it("仅 utility 且无 home ⇒ 首个有效 utility（D9）", () => {
    const nav = normalizeNavigation(
      config([], [
        page("item.changePassword", "/change-password", 20, {
          placement: "utility",
        }),
      ]),
    );
    expect(resolveDefaultLandingPath(nav)).toBe("/change-password");
  });

  it("空授权 ⇒ null（不伪造默认入口）", () => {
    expect(
      resolveDefaultLandingPath(normalizeNavigation(loadNavFixture("empty"))),
    ).toBeNull();
  });
});

describe("collectRouteEntries 与初始展开组", () => {
  it("展开中心/分组/叶子并带中心与分组祖先；utility 中心为空", () => {
    const fixture = normalizeNavigation(loadNavFixture("business"));
    const entries = collectRouteEntries(fixture);
    const leaf = entries.find((e) => e.page.code === "item.businessObjects");
    expect(leaf?.center?.code).toBe("center.data");
    expect(leaf?.group?.code).toBe("group.data.business.architecture");
    const utility = entries.find((e) => e.page.code === "item.home");
    expect(utility?.center).toBeNull();
    expect(utility?.group).toBeNull();
  });

  it("workspace 叶仍被收集（用于路由匹配与中心入口）但全局侧栏不显示由组件负责", () => {
    const fixture = normalizeNavigation(loadNavFixture("procurement"));
    const entries = collectRouteEntries(fixture);
    expect(entries.map((e) => e.page.code)).toContain("item.procurementChase");
    expect(
      entries.find((e) => e.page.code === "item.procurementChase")?.page
        .placement,
    ).toBe("workspace");
  });

  it("初始展开组 = 当前叶子祖先组；跨视角/不存在的组被忽略", () => {
    const fixture = normalizeNavigation(loadNavFixture("business"));
    const dataCenter = fixture.centers[0];
    expect(
      resolveInitialExpandedGroups(
        dataCenter,
        "business",
        "group.data.business.architecture",
      ),
    ).toEqual(["group.data.business.architecture"]);
    expect(
      resolveInitialExpandedGroups(
        dataCenter,
        "business",
        "group.not.exists",
      ),
    ).toEqual([]);
    expect(
      resolveInitialExpandedGroups(
        dataCenter,
        "technical",
        "group.data.business.architecture",
      ),
    ).toEqual([]);
    expect(resolveInitialExpandedGroups(dataCenter, "business", null)).toEqual(
      [],
    );
  });
});

describe("新版不依赖 section.aiAgent 默认展开", () => {
  it("七中心适配器与外壳不引用 DEFAULT_OPENED_SECTIONS / section.aiAgent", () => {
    const srcRoot = resolve(__dirname, "..");
    const files = [
      ["navigation", "centerNavigationAdapter.ts"],
      ["navigation", "centerRouteMatcher.ts"],
      ["components", "layout", "CentersShell.tsx"],
      ["components", "layout", "CenterSecondaryNav.tsx"],
      ["components", "layout", "CenterRail.tsx"],
      ["components", "layout", "MobileCenterNavigation.tsx"],
    ];
    for (const segments of files) {
      const source = readFileSync(resolve(srcRoot, ...segments), "utf8");
      expect(source, segments.join("/")).not.toContain("DEFAULT_OPENED_SECTIONS");
      expect(source, segments.join("/")).not.toContain("section.aiAgent");
    }
    // 旧壳仍保留既有默认展开逻辑（开关关闭行为不变）。
    const legacy = readFileSync(
      resolve(srcRoot, "navigation", "navigationAdapter.ts"),
      "utf8",
    );
    expect(legacy).toContain('DEFAULT_OPENED_SECTIONS: readonly string[] = ["section.aiAgent"]');
  });
});
