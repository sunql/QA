/** NAV-03：路由匹配矩阵（契约 §7）。
 *
 * 覆盖：重定向、query 页签深链、最长路径边界、详情/内页映射、别名/视角
 * presentation 选择、未知/未授权不回落父叶、面包屑、workspace/utility。
 */
import { describe, expect, it } from "vitest";

import { normalizeNavigation } from "../navigation/centerNavigationAdapter";
import {
  isPathForCenter,
  resolveCenterRouteMatch,
} from "../navigation/centerRouteMatcher";
import type {
  NavigationConfig,
  NavPage,
  NavPerspective,
} from "../types/menuConfig";
import { loadNavFixture } from "./navTestFixtures";

function leaf(
  code: string,
  path: string,
  sortOrder: number,
  options: {
    perspective?: NavPerspective | null;
    placement?: NavPage["placement"];
    presentationId?: string;
    canonical?: boolean;
    aliasOf?: string | null;
    focusTarget?: NavPage["focusTarget"];
    presentations?: NavPage["presentations"];
  } = {},
): NavPage {
  const presentationId =
    options.presentationId ?? `${code}#${options.perspective ?? "global"}`;
  return {
    code,
    kind: "page",
    labelKey: code,
    iconCode: null,
    sortOrder,
    path,
    placement: options.placement ?? "global",
    flag: null,
    presentationId,
    canonical: options.canonical ?? true,
    aliasOf: options.aliasOf ?? null,
    ...(options.focusTarget ? { focusTarget: options.focusTarget } : {}),
    presentations: options.presentations ?? [
      {
        id: presentationId,
        perspective: options.perspective ?? null,
        canonical: options.canonical ?? true,
        labelKey: code,
        ...(options.focusTarget ? { focusTarget: options.focusTarget } : {}),
      },
    ],
  };
}

function fullOpsNav(): NavigationConfig {
  return {
    version: "nav-v1",
    configVersion: "nav-config-v1",
    centers: [
      {
        code: "center.ops",
        kind: "center",
        labelKey: "nav.center.ops",
        shortLabelKey: "nav.center.ops.short",
        iconCode: "setting",
        sortOrder: 50,
        perspectives: [],
        defaultPerspective: null,
        children: [
          {
            code: "group.ops.workflow",
            kind: "group",
            labelKey: "nav.group.ops.workflow",
            sortOrder: 10,
            perspectives: [],
            children: [
              leaf("item.workflowInstances", "/workflow", 10),
              leaf("item.workflowDefinitions", "/workflow/definitions", 20),
              leaf("item.workflowApprovals", "/workflow/approvals", 30),
            ],
          },
        ],
      },
      {
        code: "center.app",
        kind: "center",
        labelKey: "nav.center.app",
        shortLabelKey: "nav.center.app.short",
        iconCode: "appstore",
        sortOrder: 20,
        perspectives: [],
        defaultPerspective: null,
        children: [
          {
            code: "group.app.research",
            kind: "group",
            labelKey: "nav.group.app.research",
            sortOrder: 10,
            perspectives: [],
            children: [
              leaf("item.researchSession", "/research", 10),
              leaf("item.researchCompare", "/research/compare", 20),
            ],
          },
          {
            code: "group.app.procurement",
            kind: "group",
            labelKey: "nav.group.app.procurement",
            sortOrder: 20,
            perspectives: [],
            children: [
              leaf("item.procurementChase", "/procurement/chase", 10, {
                placement: "workspace",
              }),
            ],
          },
        ],
      },
      {
        code: "center.knowledge",
        kind: "center",
        labelKey: "nav.center.knowledge",
        shortLabelKey: "nav.center.knowledge.short",
        iconCode: "book",
        sortOrder: 30,
        perspectives: [],
        defaultPerspective: null,
        children: [
          {
            code: "group.knowledge.asset",
            kind: "group",
            labelKey: "nav.group.knowledge.asset",
            sortOrder: 10,
            perspectives: [],
            children: [
              leaf("item.documents", "/documents", 10),
              leaf("item.wikiConflicts", "/admin/wiki-conflicts", 20),
            ],
          },
        ],
      },
      {
        code: "center.data",
        kind: "center",
        labelKey: "nav.center.data",
        shortLabelKey: "nav.center.data.short",
        iconCode: "cluster",
        sortOrder: 40,
        perspectives: ["technical"],
        defaultPerspective: "technical",
        children: [
          {
            code: "group.data.tech.quality",
            kind: "group",
            labelKey: "nav.group.data.tech.quality",
            sortOrder: 10,
            perspectives: ["technical"],
            children: [
              leaf("item.dataQuality", "/data-quality", 10, {
                perspective: "technical",
                focusTarget: {
                  path: "/data-quality",
                  allowedQuery: {
                    tab: [
                      "rules",
                      "scores",
                      "governanceQuality",
                      "reports",
                      "generate",
                    ],
                  },
                },
              }),
              leaf(
                "item.dataQualityRuleParams",
                "/data-quality/rule-params",
                20,
                { perspective: "technical" },
              ),
              leaf(
                "item.dataQualityGenerate",
                "/data-quality/generate",
                30,
                {
                  perspective: "technical",
                  focusTarget: {
                    path: "/data-quality",
                    query: { tab: "generate" },
                  },
                },
              ),
              leaf("item.dataQualityReport", "/data-quality/reports", 40, {
                perspective: "technical",
                focusTarget: {
                  path: "/data-quality",
                  query: { tab: "reports" },
                },
              }),
            ],
          },
          {
            code: "group.data.tech.ontology",
            kind: "group",
            labelKey: "nav.group.data.tech.ontology",
            sortOrder: 20,
            perspectives: ["technical"],
            children: [
              leaf("item.ontology", "/ontology", 10, {
                perspective: "technical",
                focusTarget: {
                  path: "/ontology",
                  allowedQuery: {
                    tab: [
                      "class",
                      "property",
                      "metric",
                      "join",
                      "semanticRelation",
                      "canvas",
                      "drafts",
                    ],
                  },
                },
              }),
              leaf("item.ontologyProperties", "/ontology-properties", 20, {
                perspective: "technical",
              }),
            ],
          },
        ],
      },
    ],
    utilities: [leaf("item.home", "/home", 10, { placement: "utility" })],
    warnings: [],
  };
}

function match(location: string, nav = fullOpsNav(), preferred: Record<string, NavPerspective> = {}) {
  return resolveCenterRouteMatch(normalizeNavigation(nav), location, preferred);
}

describe("最长路径与面包屑", () => {
  it("/workflow/definitions 命中定义页而非父路径 /workflow", () => {
    const m = match("/workflow/definitions");
    expect(m.activeLeafCode).toBe("item.workflowDefinitions");
    expect(m.activeCenter?.code).toBe("center.ops");
    expect(m.activeGroup?.code).toBe("group.ops.workflow");
    expect(m.breadcrumb.map((b) => b.kind)).toEqual(["center", "group", "leaf"]);
    expect(m.breadcrumb.map((b) => b.code)).toEqual([
      "center.ops",
      "group.ops.workflow",
      "item.workflowDefinitions",
    ]);
  });

  it("/workflow 命中实例页；/workflow/approvals 命中审批页", () => {
    expect(match("/workflow").activeLeafCode).toBe("item.workflowInstances");
    expect(match("/workflow/approvals").activeLeafCode).toBe(
      "item.workflowApprovals",
    );
  });

  it("/research/compare 命中对比页，/research/history 与 /research/:id/report 归研究分析", () => {
    expect(match("/research/compare").activeLeafCode).toBe(
      "item.researchCompare",
    );
    expect(match("/research/history").activeLeafCode).toBe(
      "item.researchSession",
    );
    expect(match("/research/123").activeLeafCode).toBe("item.researchSession");
    expect(match("/research/123/report").activeLeafCode).toBe(
      "item.researchSession",
    );
  });

  it("/business-objects/:code 归业务对象；/documents/workbook-review/:id 归文档", () => {
    const nav = fullOpsNav();
    nav.centers.push({
      code: "center.data2",
      kind: "center",
      labelKey: "c",
      shortLabelKey: "c",
      iconCode: null,
      sortOrder: 60,
      perspectives: [],
      defaultPerspective: null,
      children: [
        {
          code: "g",
          kind: "group",
          labelKey: "g",
          sortOrder: 1,
          perspectives: [],
          children: [
            leaf("item.businessObjects", "/business-objects", 1),
            leaf("item.documents", "/documents", 2),
          ],
        },
      ],
    });
    expect(match("/business-objects/SUPPLIER", nav).activeLeafCode).toBe(
      "item.businessObjects",
    );
    expect(match("/documents/workbook-review/9", nav).activeLeafCode).toBe(
      "item.documents",
    );
    // item.documents 同时存在于 knowledge 中心；路径匹配选择首个/对应条目
  });

  it("未知路径不高亮；/login 不渲染导航", () => {
    expect(match("/definitely-unknown").activeLeaf).toBeNull();
    expect(match("/login").activeLeaf).toBeNull();
    expect(match("/login").breadcrumb).toEqual([]);
  });

  it("未授权/隐藏叶的已知路由 ⇒ 不高亮且不回落到父叶", () => {
    const nav = fullOpsNav();
    // 删掉 definitions 叶，只保留 /workflow
    const ops = nav.centers.find((c) => c.code === "center.ops")!;
    const workflow = ops.children[0] as {
      children: NavPage[];
    };
    workflow.children = workflow.children.filter(
      (p) => p.code !== "item.workflowDefinitions",
    );
    const m = match("/workflow/definitions", nav);
    expect(m.activeLeafCode).toBeNull();
    expect(m.activeCenter).toBeNull();
    expect(m.activeGroup).toBeNull();
    expect(m.activePresentationId).toBeNull();
  });

  it("已知详情路由对应叶未授权 ⇒ 不高亮（不回落父叶）", () => {
    const nav = fullOpsNav();
    // /preview 归 item.documents；删掉 documents 后不高亮
    const docCenter = nav.centers.find((c) => c.code === "center.knowledge")!;
    const group = docCenter.children[0] as { children: NavPage[] };
    group.children = group.children.filter((p) => p.code !== "item.documents");
    expect(match("/preview", nav).activeLeafCode).toBeNull();
    // /data-quality/reports/new 归 dataQualityReport；保留 dataQuality 也不回落
    const dataCenter = nav.centers.find((c) => c.code === "center.data")!;
    const quality = dataCenter.children[0] as { children: NavPage[] };
    quality.children = quality.children.filter(
      (p) => p.code !== "item.dataQualityReport",
    );
    expect(match("/data-quality/reports/new", nav).activeLeafCode).toBeNull();
    expect(match("/data-quality?tab=reports", nav).activeLeafCode).toBeNull();
  });

  it("已注册隐藏/无权的高亮语义：隐藏项不在导航树 ⇒ 不高亮", () => {
    const nav = fullOpsNav();
    const docCenter = nav.centers.find((c) => c.code === "center.knowledge")!;
    const group = docCenter.children[0] as { children: NavPage[] };
    group.children = group.children.filter(
      (p) => p.code !== "item.wikiConflicts",
    );
    expect(match("/admin/wiki-conflicts", nav).activeLeafCode).toBeNull();
  });

  it("/preview 在 item.documents 存在时归文档中心", () => {
    const m = match("/preview");
    expect(m.activeLeafCode).toBe("item.documents");
    expect(m.activeCenter?.code).toBe("center.knowledge");
  });
});

describe("query 页签深链与重定向", () => {
  it.each([
    ["/data-quality?tab=generate", "item.dataQualityGenerate"],
    ["/data-quality?tab=reports", "item.dataQualityReport"],
    ["/data-quality?tab=rules", "item.dataQuality"],
    ["/data-quality?tab=scores", "item.dataQuality"],
    ["/data-quality?tab=governanceQuality", "item.dataQuality"],
    ["/data-quality", "item.dataQuality"],
    ["/data-quality?tab=bogus", "item.dataQuality"],
  ])("%s ⇒ %s", (location, code) => {
    expect(match(location).activeLeafCode).toBe(code);
  });

  it("重定向：/data-quality/generate ⇒ ?tab=generate，/data-quality/reports ⇒ ?tab=reports", () => {
    expect(match("/data-quality/generate").activeLeafCode).toBe(
      "item.dataQualityGenerate",
    );
    expect(match("/data-quality/reports").activeLeafCode).toBe(
      "item.dataQualityReport",
    );
    // 根路径重定向 / ⇒ /home（utility 叶）
    const root = match("/");
    expect(root.activeLeafCode).toBe("item.home");
    expect(root.activeCenter).toBeNull();
  });

  it("报告详情/新建/比较/分享路由归 dataQualityReport", () => {
    expect(match("/data-quality/reports/new").activeLeafCode).toBe(
      "item.dataQualityReport",
    );
    expect(match("/data-quality/reports/compare").activeLeafCode).toBe(
      "item.dataQualityReport",
    );
    expect(match("/data-quality/reports/12").activeLeafCode).toBe(
      "item.dataQualityReport",
    );
    expect(match("/data-quality/reports/share/tok").activeLeafCode).toBe(
      "item.dataQualityReport",
    );
  });

  it("/data-quality/rules/batch-create 归 dataQuality；/data-quality/rule-params 归规则参数", () => {
    expect(match("/data-quality/rules/batch-create").activeLeafCode).toBe(
      "item.dataQuality",
    );
    expect(match("/data-quality/rule-params").activeLeafCode).toBe(
      "item.dataQualityRuleParams",
    );
  });

  it.each([
    "class",
    "property",
    "metric",
    "join",
    "semanticRelation",
    "canvas",
    "drafts",
  ])("/ontology?tab=%s 归 item.ontology；draftKey 不影响归属", (tab) => {
    expect(match(`/ontology?tab=${tab}`).activeLeafCode).toBe(
      "item.ontology",
    );
    expect(
      match(`/ontology?tab=${tab}&draftKey=abc`).activeLeafCode,
    ).toBe("item.ontology");
  });

  it("业务视角 tab=property 且 item.ontology 不存在而 business-property 投影存在 ⇒ 命中投影", () => {
    const nav: NavigationConfig = {
      version: "nav-v1",
      configVersion: "nav-config-v1",
      centers: [
        {
          code: "center.data",
          kind: "center",
          labelKey: "nav.center.data",
          shortLabelKey: "nav.center.data.short",
          iconCode: "cluster",
          sortOrder: 40,
          perspectives: ["business"],
          defaultPerspective: "business",
          children: [
            {
              code: "group.data.business.semantics",
              kind: "group",
              labelKey: "nav.group.data.business.semantics",
              sortOrder: 10,
              perspectives: ["business"],
              children: [
                leaf("item.ontologyProperties", "/ontology-properties", 10, {
                  perspective: "business",
                  presentationId: "item.ontologyProperties#business-property",
                  canonical: false,
                  aliasOf: "item.ontologyProperties",
                  focusTarget: {
                    path: "/ontology",
                    query: { tab: "property" },
                  },
                }),
              ],
            },
          ],
        },
      ],
      utilities: [],
      warnings: [],
    };
    const m = match("/ontology?tab=property", nav, {
      "center.data": "business",
    });
    expect(m.activeLeafCode).toBe("item.ontologyProperties");
    expect(m.activePresentationId).toBe(
      "item.ontologyProperties#business-property",
    );
    // 技术视角下不命中业务投影
    expect(match("/ontology?tab=property", nav, { "center.data": "technical" }).activeLeafCode).toBeNull();
  });
});

describe("视角 presentation 选择", () => {
  it("同一 code 多投影：按视角/query tab 选对应 presentationId", () => {
    const nav: NavigationConfig = {
      version: "nav-v1",
      configVersion: "nav-config-v1",
      centers: [
        {
          code: "center.data",
          kind: "center",
          labelKey: "nav.center.data",
          shortLabelKey: "nav.center.data.short",
          iconCode: "cluster",
          sortOrder: 40,
          perspectives: ["business", "technical"],
          defaultPerspective: "business",
          children: [
            {
              code: "group.data.tech.ontology",
              kind: "group",
              labelKey: "git",
              sortOrder: 10,
              perspectives: ["technical"],
              children: [
                leaf("item.ontology", "/ontology", 10, {
                  perspective: "technical",
                  presentationId: "item.ontology#technical",
                }),
              ],
            },
            {
              code: "group.data.business.semantics",
              kind: "group",
              labelKey: "sem",
              sortOrder: 20,
              perspectives: ["business"],
              children: [
                leaf("item.ontology", "/ontology", 10, {
                  perspective: "business",
                  presentationId: "item.ontology#business-semantics",
                  canonical: false,
                  aliasOf: "item.ontology",
                  focusTarget: {
                    path: "/ontology",
                    query: { tab: "class" },
                  },
                }),
              ],
            },
          ],
        },
      ],
      utilities: [],
      warnings: [],
    };
    const technical = match("/ontology?tab=class", nav, {
      "center.data": "technical",
    });
    expect(technical.activePresentationId).toBe("item.ontology#technical");
    const business = match("/ontology?tab=class", nav, {
      "center.data": "business",
    });
    expect(business.activePresentationId).toBe(
      "item.ontology#business-semantics",
    );
    expect(business.perspective).toBe("business");
  });
});

describe("workspace / utility 与中心边界", () => {
  it("workspace 采购路径命中 center.app 下 workspace 叶并带祖先", () => {
    const nav = normalizeNavigation(loadNavFixture("procurement"));
    const m = resolveCenterRouteMatch(nav, "/procurement/chase");
    expect(m.activeLeafCode).toBe("item.procurementChase");
    expect(m.activeCenter?.code).toBe("center.app");
    expect(m.activeGroup?.code).toBe("group.app.procurement");
    expect(m.entry?.page.placement).toBe("workspace");
  });

  it("/applications 归属 center.app 虚拟叶（面包屑带中心；无 center.app 则为空匹配）", () => {
    const nav = normalizeNavigation(loadNavFixture("procurement"));
    const m = resolveCenterRouteMatch(nav, "/applications");
    expect(m.activeCenter?.code).toBe("center.app");
    expect(m.activeLeafCode).toBe("center.app.applications");
    expect(m.matchedPath).toBe("/applications");
    expect(m.breadcrumb.map((segment) => segment.kind)).toEqual([
      "center",
      "leaf",
    ]);
    expect(
      isPathForCenter(nav, "/applications", "center.app", null),
    ).toBe(true);
    // 无 center.app 授权（business fixture 只有 center.data）⇒ 空匹配，不冒充中心
    const noApp = normalizeNavigation(loadNavFixture("business"));
    expect(resolveCenterRouteMatch(noApp, "/applications").activeCenter).toBeNull();
  });

  it("utility 首页命中时无中心，仅叶子面包屑", () => {
    const m = match("/home");
    expect(m.activeLeafCode).toBe("item.home");
    expect(m.activeCenter).toBeNull();
    expect(m.breadcrumb).toEqual([
      expect.objectContaining({ kind: "leaf", code: "item.home" }),
    ]);
  });

  it("isPathForCenter 校验记忆路径仍属于该中心/视角", () => {
    const nav = normalizeNavigation(loadNavFixture("business"));
    expect(
      isPathForCenter(nav, "/business-objects", "center.data", "business"),
    ).toBe(true);
    expect(
      isPathForCenter(nav, "/business-objects", "center.ops", "business"),
    ).toBe(false);
    expect(
      isPathForCenter(
        nav,
        "/business-objects",
        "center.data",
        "technical",
      ),
    ).toBe(false);
  });

  it("query 跟随默认视角（仅业务视角 fixture）", () => {
    const nav = normalizeNavigation(loadNavFixture("business"));
    const m = resolveCenterRouteMatch(nav, "/business-objects/ABC");
    expect(m.activeLeafCode).toBe("item.businessObjects");
    expect(m.perspective).toBe("business");
    expect(m.activePresentationId).toBe("item.businessObjects#business");
  });
});
