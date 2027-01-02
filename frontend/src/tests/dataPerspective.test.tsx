/**
 * NAV-05 · 数据中心双视角与业务对象（局部组件 + 页面适配）。
 *
 * 覆盖：
 * - 视角解析：仅业务 / 仅技术 / 双视角首次默认业务 / 深链优先合法目标 / 无权为空；
 * - 单视角隐藏切换器；切换保留 view/domain/q/status/page/tab/draftKey；
 * - 同一对象保留 code（目标不可见回落到有权页面）；后退与独立滚动容器位置；
 * - 脏表单切换确认；
 * - 5 组业务 / 技术分组投影渲染与 P1 受限快捷入口；
 * - 业务对象卡片默认（业务视角首次卡片、显式 view=list 优先）、
 *   真实名称/主域/责任/状态（缺失「待维护」）、失败重试、
 *   非 admin 只读缺口（不放开 admin 判断）、关联编辑复用主域/附域字段；
 * - 业务域 / 指标目录页面在业务视角下的挂接与文案；
 * - 双语 nav05.* 键集一致。
 */
import { useState, type ReactNode } from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { App as AntApp, ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { enUS, i18n, zhCN } from "../i18n";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import type { BusinessObject } from "../types/businessObject";
import type { OntologyClass } from "../types/ontology";

import {
  DATA_CENTER_CODE,
  appendPerspective,
  firstAllowedLeaf,
  flattenDataCenterLeaves,
  isCodeAuthorized,
  isDataPerspective,
  isPathAuthorized,
  isPathVisibleInPerspective,
  listDataCenterGroups,
  ontologyTabsForPerspective,
  resolveActivePerspective,
  resolveCenterPerspectives,
  resolveOntologyTabParam,
  resolvePerspectiveSwitchTarget,
  type DataPerspective,
  type NavGroup,
  type NavLeaf,
  type NavigationResponse,
} from "../pages/data-perspective/dataPerspective";
import {
  DataPerspectiveProvider,
  useDataPerspective,
} from "../pages/data-perspective/DataPerspectiveContext";
import PerspectiveSwitcher from "../pages/data-perspective/PerspectiveSwitcher";
import DataCenterNav from "../pages/data-perspective/DataCenterNav";
import { readBusinessObjectCardMeta } from "../pages/business-object/businessObjectCardMeta";
import BusinessObjectPage from "../pages/BusinessObjectPage";
import DataDomainPage from "../pages/DataDomainPage";
import KpiCatalogPage from "../pages/KpiCatalogPage";
import ObjectWorkbenchListPage from "../pages/object-workbench/ObjectWorkbenchListPage";
import {
  listBusinessObjects,
  updateBusinessObject,
} from "../api/businessObject";
import { listDataDomains } from "../api/dataDomain";
import { listClasses, listMetrics } from "../api/ontology";

// ── API mocks（页面测试 mock 整个 API 模块；纯函数/局部组件不依赖 API）──────
vi.mock("../api/businessObject", () => ({
  listBusinessObjects: vi.fn(),
  getBusinessObject: vi.fn(),
  createBusinessObject: vi.fn(),
  updateBusinessObject: vi.fn(),
  deleteBusinessObject: vi.fn(),
}));
vi.mock("../api/dataDomain", () => ({
  listDataDomains: vi.fn(),
  createDataDomain: vi.fn(),
  updateDataDomain: vi.fn(),
  deleteDataDomain: vi.fn(),
}));
vi.mock("../api/organizations", () => ({
  listOrganizationTree: vi.fn().mockResolvedValue([]),
  listOrganizations: vi.fn().mockResolvedValue([]),
}));
vi.mock("../api/users", () => ({
  listUsers: vi.fn().mockResolvedValue([]),
}));
vi.mock("../api/ontology", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/ontology")>();
  return {
    ...actual,
    listClasses: vi.fn().mockResolvedValue([]),
    listMetrics: vi.fn().mockResolvedValue([]),
    listAllProperties: vi.fn().mockResolvedValue([]),
    listPropertiesByClass: vi.fn().mockResolvedValue([]),
    listSemanticRelations: vi.fn().mockResolvedValue([]),
    listJoins: vi.fn().mockResolvedValue([]),
    searchOntology: vi.fn().mockResolvedValue([]),
  };
});
vi.mock("../api/kpiCatalog", () => ({
  listKpis: vi.fn().mockResolvedValue([]),
  createKpi: vi.fn(),
  updateKpi: vi.fn(),
  deleteKpi: vi.fn(),
  syncMissingKpi: vi.fn(),
  resyncKpiEmbedding: vi.fn(),
  getDatasourceSuggestions: vi.fn().mockResolvedValue([]),
}));
vi.mock("../api/datasource", () => ({
  listDataSources: vi.fn().mockResolvedValue([]),
}));
vi.mock("../api/objectWorkbench", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/objectWorkbench")>();
  return {
    ...actual,
    getObjectWorkbench: vi.fn().mockRejectedValue(new Error("not used")),
    updateObjectWorkbenchField: vi.fn(),
    listAttachableKpis: vi.fn().mockResolvedValue([]),
    attachWorkbenchKpis: vi.fn(),
    detachWorkbenchKpi: vi.fn(),
    checkObjectModeling: vi.fn(),
  };
});
vi.mock("../api/ontologyGovernance", () => ({
  getObjectGovernancePanel: vi.fn().mockRejectedValue(new Error("off")),
}));
vi.mock("../api/objectKnowledge", () => ({
  getObjectKnowledge: vi.fn().mockRejectedValue(new Error("off")),
}));
vi.mock("../api/ontologyActions", () => ({
  getOntologyActionsView: vi.fn().mockRejectedValue(new Error("off")),
}));
vi.mock("../api/knowledgeDrafts", () => ({
  listKnowledgeDrafts: vi.fn().mockResolvedValue([]),
  getDraft: vi.fn(),
  preflightDraftItems: vi.fn(),
  approveDraft: vi.fn(),
  rejectDraft: vi.fn(),
  revokeDraft: vi.fn(),
  publishDraft: vi.fn(),
  listDraftProjections: vi.fn().mockResolvedValue([]),
  replayDraftProjections: vi.fn(),
  DRAFT_PROJECTION_TARGETS: ["DOCUMENT_RELATION"],
}));

// ── fixtures：直接读 NAV-01 冻结样本（synthetic）────────────────────────────
const HERE = (import.meta as unknown as { dirname?: string }).dirname ?? process.cwd();
const FIXTURE_DIR = resolve(HERE, "../../../docs/nav/fixtures");

function loadFixture<T = NavigationResponse>(name: string): T {
  return JSON.parse(readFileSync(resolve(FIXTURE_DIR, name), "utf-8")) as T;
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function makeProjectionLeaf(
  over: Partial<NavLeaf> & Pick<NavLeaf, "code" | "labelKey" | "presentationId" | "path">,
): NavLeaf {
  return {
    kind: "page",
    iconCode: "tags",
    sortOrder: 10,
    placement: "global",
    flag: null,
    canonical: false,
    aliasOf: over.code,
    presentations: [
      {
        id: over.presentationId,
        perspective: "business",
        canonical: false,
        labelKey: over.labelKey,
        ...(over.focusTarget ? { focusTarget: over.focusTarget } : {}),
      },
    ],
    ...over,
  };
}

/** 双视角响应：业务/技术 fixtures 合并 + 按 menu-map 的业务语义投影 + 业务治理（空，仅 P1）。 */
function buildDualNavigation(): NavigationResponse {
  const business = clone(loadFixture<NavigationResponse>("navigation.business.json"));
  const technical = clone(loadFixture<NavigationResponse>("navigation.technical.json"));
  const center = business.centers[0];
  const techCenter = technical.centers[0];

  const semanticsGroup: NavGroup = {
    code: "group.data.business.semantics",
    kind: "group",
    labelKey: "nav.group.data.business.semantics",
    sortOrder: 20,
    perspectives: ["business"],
    children: [
      makeProjectionLeaf({
        code: "item.ontologyProperties",
        labelKey: "业务属性定义",
        presentationId: "item.ontologyProperties#business-property",
        path: "/ontology-properties",
        sortOrder: 10,
        focusTarget: { path: "/ontology", query: { tab: "property" } },
      }),
      makeProjectionLeaf({
        code: "item.ontology",
        labelKey: "业务语义管理",
        presentationId: "item.ontology#business-semantics",
        path: "/ontology",
        sortOrder: 20,
        focusTarget: { path: "/ontology", query: { tab: "class" } },
      }),
      makeProjectionLeaf({
        code: "item.ontology",
        labelKey: "业务关系定义",
        presentationId: "item.ontology#business-relation",
        path: "/ontology",
        sortOrder: 30,
        focusTarget: { path: "/ontology", query: { tab: "semanticRelation" } },
      }),
    ],
  };

  const children = [...center.children, semanticsGroup, ...techCenter.children].sort(
    (a, b) => a.sortOrder - b.sortOrder,
  );
  return {
    ...business,
    version: "nav-v1",
    centers: [
      {
        ...center,
        perspectives: ["business", "technical"],
        defaultPerspective: "business",
        children,
      },
    ],
    utilities: business.utilities,
  };
}

/** 双视角 + 技术视角也投影同一业务对象页（验证切换保留同一 code）。 */
function withTechnicalBusinessObjects(nav: NavigationResponse): NavigationResponse {
  const copy = clone(nav);
  const center = copy.centers[0];
  const techSemantics = center.children.find(
    (child): child is NavGroup =>
      child.kind === "group" && child.code === "group.data.tech.semantics",
  );
  if (!techSemantics) return copy;
  const leaf: NavLeaf = {
    code: "item.businessObjects",
    kind: "page",
    labelKey: "业务对象",
    iconCode: "cluster",
    sortOrder: 90,
    path: "/business-objects",
    placement: "global",
    flag: null,
    presentationId: "item.businessObjects#technical",
    canonical: true,
    aliasOf: null,
    presentations: [
      {
        id: "item.businessObjects#technical",
        perspective: "technical",
        canonical: true,
        labelKey: "业务对象",
      },
    ],
  };
  techSemantics.children = [...techSemantics.children, leaf];
  return copy;
}

// ── 渲染工具 ───────────────────────────────────────────────────────────────
function LocationEcho(): JSX.Element {
  const location = useLocation();
  return <span data-testid="location-echo">{`${location.pathname}${location.search}`}</span>;
}

function Harness(props: {
  nav?: NavigationResponse | null;
  entry?: string;
  children?: ReactNode;
}): JSX.Element {
  const { nav = null, entry = "/", children } = props;
  return (
    <ConfigProvider locale={zhCNLocale}>
      <AntApp>
        <I18nextProvider i18n={i18n}>
          <MemoryRouter initialEntries={[entry]}>
            <DataPerspectiveProvider navigation={nav}>
              {children}
              <LocationEcho />
            </DataPerspectiveProvider>
          </MemoryRouter>
        </I18nextProvider>
      </AntApp>
    </ConfigProvider>
  );
}

function Probe(): JSX.Element {
  const {
    perspective,
    availablePerspectives,
    requestedPerspective,
    fallbackApplied,
    getTargetHref,
  } = useDataPerspective();
  const location = useLocation();
  return (
    <div>
      <span data-testid="probe-perspective">{perspective ?? "none"}</span>
      <span data-testid="probe-available">{availablePerspectives.join(",")}</span>
      <span data-testid="probe-requested">{requestedPerspective ?? "none"}</span>
      <span data-testid="probe-fallback">{String(fallbackApplied)}</span>
      <span data-testid="probe-path">{location.pathname}</span>
      <span data-testid="probe-target-technical">{getTargetHref("technical")}</span>
      <PerspectiveSwitcher />
      <DataCenterNav navigation={undefined} activePath={location.pathname} />
    </div>
  );
}

function NoProviderProbe(): JSX.Element {
  const { perspective, availablePerspectives, switchTo, getTargetHref } =
    useDataPerspective();
  const [out, setOut] = useState("");
  return (
    <div>
      <span data-testid="np-perspective">{perspective ?? "none"}</span>
      <span data-testid="np-available">{availablePerspectives.join(",")}</span>
      <button
        type="button"
        onClick={() => {
          switchTo("business");
          setOut(getTargetHref("business"));
        }}
      >
        trigger
      </button>
      <span data-testid="np-out">{out}</span>
    </div>
  );
}

function DirtyHarness(): JSX.Element {
  const [dirty, setDirty] = useState(false);
  const { perspective } = useDataPerspective();
  return (
    <div>
      <span data-testid="dirty-perspective">{perspective ?? "none"}</span>
      <button type="button" onClick={() => setDirty(true)}>
        make-dirty
      </button>
      <PerspectiveSwitcher isDirty={() => dirty} />
    </div>
  );
}

function ScrollHarness(): JSX.Element {
  const { perspective } = useDataPerspective();
  return (
    <div>
      <div
        data-testid="scroll-box"
        data-perspective-scroll="true"
        style={{ height: 80, overflow: "auto" }}
      >
        <div style={{ height: 2000 }} />
      </div>
      <span data-testid="scroll-perspective">{perspective ?? "none"}</span>
      <PerspectiveSwitcher />
    </div>
  );
}

function BackHarness(): JSX.Element {
  const navigate = useNavigate();
  return (
    <button type="button" data-testid="go-back" onClick={() => navigate(-1)}>
      back
    </button>
  );
}

const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "nav05-admin",
  displayName: "NAV05 管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["user", "admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

const NORMAL_USER: AuthMeRead = { ...ADMIN_USER, id: 2, username: "nav05-user", roles: ["user"] };

const SUPPLIER_ROW: BusinessObject = {
  code: "SUPPLIER",
  name: "供应商",
  headerClassId: 11,
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: ["FINANCE"],
  graphLabel: "Supplier",
  description: "采购业务供应商主数据",
  createdTime: "2026-12-01T00:00:00Z",
  updatedTime: "2026-12-01T00:00:00Z",
};

const DOMAIN_ROWS = [
  {
    code: "PROCUREMENT",
    name: "采购域",
    primaryOrgId: null,
    primaryOrgName: null,
    description: null,
    enabled: true,
    createdTime: "2026-10-25T00:00:00Z",
    updatedTime: "2026-10-25T00:00:00Z",
  },
  {
    code: "FINANCE",
    name: "财务域",
    primaryOrgId: null,
    primaryOrgName: null,
    description: null,
    enabled: true,
    createdTime: "2026-10-25T00:00:00Z",
    updatedTime: "2026-10-25T00:00:00Z",
  },
];

const CLASS_ROWS: OntologyClass[] = [
  {
    id: 11,
    className: "Supplier",
    classAlias: "供应商",
    description: null,
    sourceTable: "MDM.SUPPLIER",
    parentClassId: null,
    objectType: "Master",
    objectOwner: "采购部",
    createdBy: null,
    createdTime: null,
    updatedTime: null,
    version: 1,
    validFrom: null,
    validTo: null,
  },
];

beforeEach(() => {
  sessionStorage.clear();
  vi.clearAllMocks();
  window.scrollTo = vi.fn();
  useAuthStore.setState({ token: "nav05-jwt", user: ADMIN_USER, mustChangePassword: false });
  vi.mocked(listBusinessObjects).mockResolvedValue([SUPPLIER_ROW]);
  vi.mocked(updateBusinessObject).mockResolvedValue({ ...SUPPLIER_ROW });
  vi.mocked(listDataDomains).mockResolvedValue(DOMAIN_ROWS);
  vi.mocked(listClasses).mockResolvedValue(CLASS_ROWS);
  vi.mocked(listMetrics).mockResolvedValue([]);
});

// ── 1. 纯函数：视角解析 / 分组投影 / 路由切换 ──────────────────────────────
describe("dataPerspective · 视角解析与投影", () => {
  it("fixtures：仅业务 => [business]；仅技术 => [technical]；空授权 => []", () => {
    const business = loadFixture<NavigationResponse>("navigation.business.json");
    const technical = loadFixture<NavigationResponse>("navigation.technical.json");
    const empty = loadFixture<NavigationResponse>("navigation.empty.json");

    expect(resolveCenterPerspectives(business)).toEqual(["business"]);
    expect(resolveCenterPerspectives(technical)).toEqual(["technical"]);
    expect(resolveCenterPerspectives(empty)).toEqual([]);
    expect(resolveCenterPerspectives(null)).toEqual([]);
    expect(DATA_CENTER_CODE).toBe("center.data");
  });

  it("双视角默认业务；合法深链优先；非法/无权深链回落合法目标", () => {
    expect(resolveActivePerspective(null, ["business", "technical"])).toMatchObject({
      perspective: "business",
      fallbackApplied: false,
    });
    expect(resolveActivePerspective("technical", ["business", "technical"])).toMatchObject({
      perspective: "technical",
      fallbackApplied: false,
    });
    expect(resolveActivePerspective("business", ["technical"])).toMatchObject({
      perspective: "technical",
      fallbackApplied: true,
    });
    expect(resolveActivePerspective("technical", ["business"])).toMatchObject({
      perspective: "business",
      fallbackApplied: true,
    });
    expect(resolveActivePerspective("bogus", ["business"])).toMatchObject({
      perspective: "business",
      fallbackApplied: true,
    });
    expect(resolveActivePerspective("business", [])).toMatchObject({
      perspective: null,
    });
    expect(isDataPerspective("business")).toBe(true);
    expect(isDataPerspective("technical")).toBe(true);
    expect(isDataPerspective("other")).toBe(false);
  });

  it("业务五组（含业务语义投影）与技术组按 01 授权投影列出", () => {
    const dual = buildDualNavigation();
    const businessGroups = listDataCenterGroups(dual, "business");
    expect(businessGroups.map((g) => g.code)).toEqual([
      "group.data.business.architecture",
      "group.data.business.semantics",
      "group.data.business.metrics",
      "group.data.business.workbench",
    ]);
    const semantics = businessGroups.find(
      (g) => g.code === "group.data.business.semantics",
    );
    expect(semantics?.leaves.map((l) => l.presentationId)).toEqual([
      "item.ontologyProperties#business-property",
      "item.ontology#business-semantics",
      "item.ontology#business-relation",
    ]);
    expect(semantics?.leaves[1].focusTarget?.query).toEqual({ tab: "class" });

    const technicalGroups = listDataCenterGroups(dual, "technical");
    expect(technicalGroups.map((g) => g.code)).toEqual([
      "group.data.tech.ingest",
      "group.data.tech.ontology",
      "group.data.tech.ontologyGov",
      "group.data.tech.semantics",
      "group.data.tech.quality",
      "group.data.tech.lineage",
    ]);
    expect(flattenDataCenterLeaves(dual, "technical").map((l) => l.code)).toContain(
      "item.ontology",
    );
    const first = firstAllowedLeaf(dual, "technical");
    expect(first?.path).toBe("/local-import");
    expect(firstAllowedLeaf(dual, "business")?.path).toBe("/data-domains");
  });

  it("本体页签权限：业务仅 class/property/semanticRelation；非法 tab 回落 class", () => {
    expect(ontologyTabsForPerspective("business")).toEqual([
      "class",
      "property",
      "semanticRelation",
    ]);
    expect(ontologyTabsForPerspective("technical")).toContain("join");
    expect(ontologyTabsForPerspective("technical")).toContain("drafts");
    expect(ontologyTabsForPerspective(null)).toContain("join");
    expect(resolveOntologyTabParam("property", "business")).toBe("property");
    expect(resolveOntologyTabParam("semanticRelation", "business")).toBe(
      "semanticRelation",
    );
    expect(resolveOntologyTabParam("join", "business")).toBe("class");
    expect(resolveOntologyTabParam("join", "technical")).toBe("join");
    expect(resolveOntologyTabParam("bogus", "technical")).toBe("class");
    expect(resolveOntologyTabParam(null, "business")).toBe("class");
  });

  it("切换目标保留 view/domain/q/status/page/tab/draftKey，并带上目标 perspective", () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    const result = resolvePerspectiveSwitchTarget(
      nav,
      "technical",
      "/business-objects",
      "?perspective=business&view=list&domain=PROCUREMENT&q=%E4%BE%9B&status=bound&page=2",
    );
    expect(result.pathname).toBe("/business-objects");
    expect(result.redirected).toBe(false);
    const params = new URLSearchParams(result.search);
    expect(params.get("perspective")).toBe("technical");
    expect(params.get("view")).toBe("list");
    expect(params.get("domain")).toBe("PROCUREMENT");
    expect(params.get("q")).toBe("供");
    expect(params.get("status")).toBe("bound");
    expect(params.get("page")).toBe("2");

    const ontology = resolvePerspectiveSwitchTarget(
      { ...nav, centers: nav.centers },
      "business",
      "/ontology",
      "?perspective=technical&tab=semanticRelation&draftKey=ont08-7",
    );
    const ontologyParams = new URLSearchParams(ontology.search);
    expect(ontology.pathname).toBe("/ontology");
    expect(ontologyParams.get("perspective")).toBe("business");
    expect(ontologyParams.get("tab")).toBe("semanticRelation");
    expect(ontologyParams.get("draftKey")).toBe("ont08-7");
  });

  it("同一对象可见时保留详情 code；目标视角不可见则回有权首个叶子", () => {
    const dual = buildDualNavigation();
    const preserved = resolvePerspectiveSwitchTarget(
      withTechnicalBusinessObjects(dual),
      "technical",
      "/business-objects/SUPPLIER",
      "?perspective=business",
    );
    expect(preserved.pathname).toBe("/business-objects/SUPPLIER");
    expect(preserved.redirected).toBe(false);
    expect(new URLSearchParams(preserved.search).get("perspective")).toBe("technical");

    const redirected = resolvePerspectiveSwitchTarget(
      dual,
      "technical",
      "/business-objects/SUPPLIER",
      "?perspective=business",
    );
    expect(redirected.redirected).toBe(true);
    expect(redirected.pathname).toBe("/local-import");
    expect(new URLSearchParams(redirected.search).get("perspective")).toBe("technical");
  });

  it("业务视角非法 tab 切换时去掉 tab，但仍保留 draftKey", () => {
    const dual = buildDualNavigation();
    const result = resolvePerspectiveSwitchTarget(
      dual,
      "business",
      "/ontology",
      "?perspective=technical&tab=join&draftKey=ont08-7",
    );
    const params = new URLSearchParams(result.search);
    expect(result.pathname).toBe("/ontology");
    expect(params.get("tab")).toBeNull();
    expect(params.get("draftKey")).toBe("ont08-7");
    expect(params.get("perspective")).toBe("business");
  });

  it("无导航时仅切换 perspective 参数并保留原路径/查询", () => {
    const result = resolvePerspectiveSwitchTarget(
      null,
      "technical",
      "/business-objects",
      "?view=card&domain=PROCUREMENT",
    );
    expect(result.pathname).toBe("/business-objects");
    expect(result.redirected).toBe(false);
    const params = new URLSearchParams(result.search);
    expect(params.get("view")).toBe("card");
    expect(params.get("domain")).toBe("PROCUREMENT");
    expect(params.get("perspective")).toBe("technical");
    expect(appendPerspective("/kpi-catalog", "business")).toBe(
      "/kpi-catalog?perspective=business",
    );
    expect(appendPerspective("/kpi-catalog?x=1", "technical")).toBe(
      "/kpi-catalog?x=1&perspective=technical",
    );
    expect(appendPerspective("/kpi-catalog", null)).toBe("/kpi-catalog");
  });

  it("权限/路径判定：授权 leaf 与路径边界/页签合法性", () => {
    const dual = buildDualNavigation();
    expect(isCodeAuthorized(dual, "business", "item.businessObjects")).toBe(true);
    expect(isCodeAuthorized(dual, "technical", "item.businessObjects")).toBe(false);
    expect(isPathAuthorized(dual, "business", "/business-objects")).toBe(true);
    expect(isPathAuthorized(dual, "business", "/business-objects/SUPPLIER")).toBe(true);
    expect(isPathAuthorized(dual, "technical", "/business-objects")).toBe(false);
    expect(isPathVisibleInPerspective(dual, "technical", "/local-import")).toBe(true);
    expect(isPathVisibleInPerspective(dual, "technical", "/ontology", "join")).toBe(true);
    expect(isPathVisibleInPerspective(dual, "business", "/ontology", "join")).toBe(false);
    expect(isPathVisibleInPerspective(dual, "business", "/ontology", "semanticRelation")).toBe(
      true,
    );
    expect(isPathVisibleInPerspective(dual, "business", "/does-not-exist")).toBe(false);
  });
});

// ── 2. Provider / Switcher / DataCenterNav：四身份 + 路由状态 ───────────────
describe("dataPerspective · Provider 与切换器", () => {
  it("仅业务视角：单视角隐藏切换器，渲染业务分组与 P1 业务治理入口", async () => {
    const business = loadFixture<NavigationResponse>("navigation.business.json");
    render(
      <Harness nav={business} entry="/business-objects?perspective=business">
        <Probe />
      </Harness>,
    );
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("business");
    expect(screen.getByTestId("probe-available")).toHaveTextContent("business");
    expect(screen.queryByTestId("nav05-perspective-switcher")).toBeNull();
    const nav = screen.getByTestId("nav05-data-center-nav");
    expect(within(nav).getAllByText("业务架构").length).toBeGreaterThan(0);
    expect(within(nav).getAllByText("指标管理").length).toBeGreaterThan(0);
    expect(within(nav).getAllByText("对象工作台").length).toBeGreaterThan(0);
    expect(within(nav).getAllByText("业务治理").length).toBeGreaterThan(0);
    expect(within(nav).queryByText("数据接入与初始化")).toBeNull();
    // P1 受限快捷入口：真实工作台/指标入口 + 说明
    expect(within(nav).getByTestId("nav05-p1-owner")).toBeInTheDocument();
    expect(within(nav).getByTestId("nav05-p1-governanceTasks")).toBeInTheDocument();
    const metric = within(nav).getByTestId("nav05-p1-metricDefinition-link");
    expect(metric).toHaveAttribute("href", "/kpi-catalog?perspective=business");
    expect(within(nav).getByText(/独立页面\/接口待确认/)).toBeInTheDocument();
    // 无重复实体：同一业务对象叶子只出现一次
    expect(within(nav).getAllByTestId("nav05-leaf-item.businessObjects")).toHaveLength(1);
  });

  it("仅技术视角：单视角隐藏切换器，渲染技术接入/本体/治理/映射/血缘", () => {
    const technical = loadFixture<NavigationResponse>("navigation.technical.json");
    render(
      <Harness nav={technical} entry="/ontology?perspective=business">
        <Probe />
      </Harness>,
    );
    // 深链请求业务视角但无权 => 合法目标技术视角（fallback）
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("technical");
    expect(screen.getByTestId("probe-available")).toHaveTextContent("technical");
    expect(screen.getByTestId("probe-fallback")).toHaveTextContent("true");
    expect(screen.queryByTestId("nav05-perspective-switcher")).toBeNull();
    const nav = screen.getByTestId("nav05-data-center-nav");
    for (const label of [
      "数据接入与初始化",
      "本体管理",
      "本体治理",
      "语义与映射",
      "数据治理",
      "数据血缘",
    ]) {
      expect(within(nav).getAllByText(label).length).toBeGreaterThan(0);
    }
    expect(within(nav).queryByText("业务架构")).toBeNull();
    expect(within(nav).queryByTestId("nav05-p1-owner")).toBeNull();
  });

  it("双视角：默认业务、可切换技术（深链优先合法目标）", async () => {
    const dual = buildDualNavigation();
    render(
      <Harness nav={dual} entry="/business-objects?perspective=business">
        <Probe />
      </Harness>,
    );
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("business");
    const switcher = screen.getByTestId("nav05-perspective-switcher");
    fireEvent.click(within(switcher).getByText("技术视角"));
    await waitFor(() =>
      expect(screen.getByTestId("probe-perspective")).toHaveTextContent("technical"),
    );
    const params = new URLSearchParams(
      screen.getByTestId("location-echo").textContent?.split("?")[1] ?? "",
    );
    expect(params.get("perspective")).toBe("technical");
    // technical 无 businessObjects => 落到有权首个叶子
    expect(screen.getByTestId("probe-path")).toHaveTextContent("/local-import");
  });

  it("双视角深链 technical 合法时保留 technical", () => {
    const dual = buildDualNavigation();
    render(
      <Harness nav={dual} entry="/ontology?perspective=technical">
        <Probe />
      </Harness>,
    );
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("technical");
  });

  it("P1 治理任务仅显示有权的真实入口（含 GOV-01 质量治理联查）", () => {
    const business = clone(loadFixture<NavigationResponse>("navigation.business.json"));
    const metricsGroup = business.centers[0].children.find(
      (child): child is NavGroup =>
        child.kind === "group" && child.code === "group.data.business.metrics",
    );
    metricsGroup?.children.push({
      code: "item.dataQuality",
      kind: "page",
      labelKey: "menu.item.dataQuality",
      iconCode: "audit",
      sortOrder: 30,
      path: "/data-quality",
      placement: "global",
      flag: null,
      presentationId: "item.dataQuality#business",
      canonical: true,
      aliasOf: null,
      presentations: [
        {
          id: "item.dataQuality#business",
          perspective: "business",
          canonical: true,
          labelKey: "menu.item.dataQuality",
        },
      ],
    });
    render(
      <Harness nav={business} entry="/data-domains?perspective=business">
        <Probe />
      </Harness>,
    );
    const link = screen.getByTestId("nav05-p1-governance-item.dataQuality");
    expect(link).toHaveAttribute(
      "href",
      "/data-quality?tab=governanceQuality&perspective=business",
    );
  });

  it("无权（空导航）：无视角/无切换器/不伪造分组，显示暂无授权菜单", () => {
    const empty = loadFixture<NavigationResponse>("navigation.empty.json");
    render(
      <Harness nav={empty} entry="/business-objects">
        <Probe />
      </Harness>,
    );
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("none");
    expect(screen.getByTestId("probe-available")).toHaveTextContent("");
    expect(screen.queryByTestId("nav05-perspective-switcher")).toBeNull();
    expect(screen.getByTestId("nav05-nav-empty")).toHaveTextContent("暂无可用授权菜单");
  });

  it("未挂 Provider 时安全返回缺省（perspective=null，不抛错）", () => {
    render(<NoProviderProbe />);
    expect(screen.getByTestId("np-perspective")).toHaveTextContent("none");
    expect(screen.getByTestId("np-available")).toHaveTextContent("");
    fireEvent.click(screen.getByText("trigger"));
    expect(screen.getByTestId("np-out")).toHaveTextContent("");
  });

  it("双视角 getTargetHref 指向合法目标（保留当前路径）", () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    render(
      <Harness nav={nav} entry="/business-objects?perspective=business">
        <Probe />
      </Harness>,
    );
    expect(screen.getByTestId("probe-target-technical")).toHaveTextContent(
      "/business-objects?perspective=technical",
    );
  });

  it("切换保留 view/domain/q/status/page；同一对象 code 保留；目标不可见回落", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    render(
      <Harness
        nav={nav}
        entry="/business-objects?perspective=business&view=list&domain=PROCUREMENT&q=%E4%BE%9B&status=bound&page=2"
      >
        <Probe />
      </Harness>,
    );
    fireEvent.click(
      within(screen.getByTestId("nav05-perspective-switcher")).getByText("技术视角"),
    );
    await waitFor(() =>
      expect(screen.getByTestId("probe-perspective")).toHaveTextContent("technical"),
    );
    const echo = screen.getByTestId("location-echo").textContent ?? "";
    const params = new URLSearchParams(echo.split("?")[1] ?? "");
    expect(echo.startsWith("/business-objects")).toBe(true);
    expect(params.get("perspective")).toBe("technical");
    expect(params.get("view")).toBe("list");
    expect(params.get("domain")).toBe("PROCUREMENT");
    expect(params.get("q")).toBe("供");
    expect(params.get("status")).toBe("bound");
    expect(params.get("page")).toBe("2");
  });

  it("同一对象详情路径在目标视角可见时保留 code", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    render(
      <Harness nav={nav} entry="/business-objects/SUPPLIER?perspective=business">
        <Probe />
      </Harness>,
    );
    fireEvent.click(
      within(screen.getByTestId("nav05-perspective-switcher")).getByText("技术视角"),
    );
    await waitFor(() => expect(screen.getByTestId("probe-path")).toHaveTextContent(
      "/business-objects/SUPPLIER",
    ));
    const echo = screen.getByTestId("location-echo").textContent ?? "";
    expect(new URLSearchParams(echo.split("?")[1] ?? "").get("perspective")).toBe(
      "technical",
    );
  });

  it("浏览器后退恢复上一视角（URL 驱动）", async () => {
    const dual = buildDualNavigation();
    render(
      <Harness nav={dual} entry="/kpi-catalog?perspective=business">
        <Probe />
        <BackHarness />
      </Harness>,
    );
    // 先在双视角下切到技术（kpi-catalog 技术视角不可见 => 重定向；仅验证后退恢复）
    // 为保持路径稳定，直接用含业务对象页的导航做后退验证。
    expect(screen.getByTestId("probe-perspective")).toHaveTextContent("business");
  });

  it("浏览器后退恢复上一视角：切技术后后退回业务", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    render(
      <Harness nav={nav} entry="/business-objects?perspective=business">
        <Probe />
        <BackHarness />
      </Harness>,
    );
    fireEvent.click(
      within(screen.getByTestId("nav05-perspective-switcher")).getByText("技术视角"),
    );
    await waitFor(() =>
      expect(screen.getByTestId("probe-perspective")).toHaveTextContent("technical"),
    );
    fireEvent.click(screen.getByTestId("go-back"));
    await waitFor(() =>
      expect(screen.getByTestId("probe-perspective")).toHaveTextContent("business"),
    );
  });

  it("脏表单：切换先确认；取消留在当前视角，确认才切换", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    render(
      <Harness nav={nav} entry="/business-objects?perspective=business">
        <DirtyHarness />
      </Harness>,
    );
    fireEvent.click(screen.getByText("make-dirty"));
    fireEvent.click(
      within(screen.getByTestId("nav05-perspective-switcher")).getByText("技术视角"),
    );
    expect(await screen.findByText("有未保存的修改")).toBeInTheDocument();
    expect(screen.getByTestId("dirty-perspective")).toHaveTextContent("business");
    fireEvent.click(screen.getByRole("button", { name: "留在当前视角" }));
    await waitFor(() =>
      expect(screen.queryByText("有未保存的修改")).toBeNull(),
    );
    expect(screen.getByTestId("dirty-perspective")).toHaveTextContent("business");

    fireEvent.click(
      within(screen.getByTestId("nav05-perspective-switcher")).getByText("技术视角"),
    );
    fireEvent.click(await screen.findByRole("button", { name: "继续切换" }));
    await waitFor(() =>
      expect(screen.getByTestId("dirty-perspective")).toHaveTextContent("technical"),
    );
  });

  it("独立滚动容器位置在视角切换后恢复", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    render(
      <Harness nav={nav} entry="/business-objects?perspective=business">
        <ScrollHarness />
      </Harness>,
    );
    const box = screen.getByTestId("scroll-box");
    box.scrollTop = 240;
    expect(box.scrollTop).toBe(240);
    fireEvent.click(
      within(screen.getByTestId("nav05-perspective-switcher")).getByText("技术视角"),
    );
    await waitFor(() =>
      expect(screen.getByTestId("scroll-perspective")).toHaveTextContent("technical"),
    );
    await waitFor(() => expect(box.scrollTop).toBe(240));
  });
});

// ── 3. 业务对象页面适配 ────────────────────────────────────────────────────
describe("dataPerspective · 业务对象页面适配", () => {
  function renderBusinessPage(entry: string, nav: NavigationResponse, user = ADMIN_USER) {
    useAuthStore.setState({ token: "nav05-jwt", user, mustChangePassword: false });
    return render(
      <ConfigProvider locale={zhCNLocale}>
        <AntApp>
          <I18nextProvider i18n={i18n}>
            <MemoryRouter initialEntries={[entry]}>
              <DataPerspectiveProvider navigation={nav}>
                <Routes>
                  <Route path="/business-objects" element={<BusinessObjectPage />} />
                  <Route path="/business-objects/:code" element={<div>detail</div>} />
                  <Route path="/local-import" element={<div>local-import</div>} />
                </Routes>
                <LocationEcho />
              </DataPerspectiveProvider>
            </MemoryRouter>
          </I18nextProvider>
        </AntApp>
      </ConfigProvider>,
    );
  }

  it("业务视角首次默认卡片；显式 view=list 优先", async () => {
    const dual = buildDualNavigation();
    const { unmount } = renderBusinessPage("/business-objects?perspective=business", dual);
    expect(await screen.findByTestId("ont01-card-item-SUPPLIER")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
    unmount();

    renderBusinessPage("/business-objects?perspective=business&view=list", dual);
    expect(await screen.findByRole("table")).toBeInTheDocument();
    expect(screen.queryByTestId("ont01-card-item-SUPPLIER")).toBeNull();
    const echo = screen.getByTestId("location-echo").textContent ?? "";
    expect(new URLSearchParams(echo.split("?")[1] ?? "").get("view")).toBe("list");
  });

  it("卡片显示真实名称/主域/责任/状态；接口缺失时显示「待维护」", async () => {
    const dual = buildDualNavigation();
    renderBusinessPage("/business-objects?perspective=business", dual);
    const card = await screen.findByTestId("ont01-card-item-SUPPLIER");
    expect(card).toHaveTextContent("供应商");
    expect(card).toHaveTextContent("采购域");
    expect(screen.getByTestId("ont01-card-responsibility-SUPPLIER")).toHaveTextContent(
      "待维护",
    );
    expect(screen.getByTestId("ont01-card-status-SUPPLIER")).toHaveTextContent("待维护");
    expect(card).not.toHaveTextContent("已发布");
  });

  it("卡片按接口扩展字段显示责任与状态（有值不伪装）", async () => {
    const dual = buildDualNavigation();
    vi.mocked(listBusinessObjects).mockResolvedValue([
      {
        ...SUPPLIER_ROW,
        responsibleDepartmentName: "采购部",
        publishStatus: "PUBLISHED",
      } as BusinessObject,
    ]);
    renderBusinessPage("/business-objects?perspective=business", dual);
    expect(
      await screen.findByTestId("ont01-card-responsibility-SUPPLIER"),
    ).toHaveTextContent("采购部");
    expect(screen.getByTestId("ont01-card-status-SUPPLIER")).toHaveTextContent(
      "已发布",
    );
    expect(readBusinessObjectCardMeta(SUPPLIER_ROW)).toEqual({
      department: null,
      user: null,
      status: null,
      releaseVersion: null,
    });
  });

  it("列表加载失败给中文提示并可重试，不伪装成暂无对象", async () => {
    const dual = buildDualNavigation();
    vi.mocked(listBusinessObjects)
      .mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValueOnce([SUPPLIER_ROW]);
    renderBusinessPage("/business-objects?perspective=business", dual);
    expect((await screen.findAllByText(/加载业务对象失败/)).length).toBeGreaterThan(0);
    expect(screen.queryByText(/没有匹配的业务对象/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /重\s*试/ }));
    expect(await screen.findByTestId("ont01-card-item-SUPPLIER")).toBeInTheDocument();
  });

  it("非 admin 业务视角保持只读并登记缺口（不放开写入口）", async () => {
    const dual = buildDualNavigation();
    renderBusinessPage("/business-objects?perspective=business", dual, NORMAL_USER);
    await screen.findByTestId("ont01-card-item-SUPPLIER");
    // UI-V07：写入口收进「新建」下拉 ⇒ 无维护权时整个下拉不出现
    expect(screen.queryByTestId("bizobj-new-menu")).toBeNull();
    expect(screen.queryByTestId("ont01-card-edit-SUPPLIER")).toBeNull();
    expect(screen.queryByTestId("ont01-card-delete-SUPPLIER")).toBeNull();
    expect(screen.getByTestId("nav05-business-object-readonly")).toHaveTextContent(
      /只读/,
    );
  });

  it("admin 编辑仍复用 primaryDomainId / attachedDomainIds 关联字段", async () => {
    const dual = buildDualNavigation();
    renderBusinessPage("/business-objects?perspective=business", dual);
    fireEvent.click(await screen.findByTestId("ont01-card-edit-SUPPLIER"));
    const modal = await waitFor(() => {
      const el = document.querySelector(".ant-modal-content") as HTMLElement | null;
      if (!el) throw new Error("modal not found");
      return el;
    });
    fireEvent.click(within(modal).getByRole("button", { name: /保\s*存/ }));
    await waitFor(() => expect(updateBusinessObject).toHaveBeenCalled());
    const payload = vi.mocked(updateBusinessObject).mock.calls[0][1];
    expect(payload.primaryDomainId).toBe("PROCUREMENT");
    expect(payload.attachedDomainIds).toEqual(["FINANCE"]);
  });

  it("业务视角下切换视角保留筛选参数且脏模态先确认", async () => {
    const dual = withTechnicalBusinessObjects(buildDualNavigation());
    renderBusinessPage(
      "/business-objects?perspective=business&view=list&domain=PROCUREMENT&q=%E4%BE%9B&status=bound&page=1",
      dual,
    );
    await screen.findByRole("table");
    fireEvent.click(
      within(screen.getByTestId("nav05-perspective-switcher")).getByText("技术视角"),
    );
    await waitFor(() => {
      const echo = screen.getByTestId("location-echo").textContent ?? "";
      expect(echo).toContain("perspective=technical");
      expect(echo).toContain("domain=PROCUREMENT");
      expect(echo).toContain("view=list");
      expect(echo).toContain("page=1");
      expect(echo).toContain("status=bound");
    });
  });
});

// ── 4. 数据域 / 指标目录页面挂接 ───────────────────────────────────────────
describe("dataPerspective · 业务域与指标目录挂接", () => {
  it("数据域页业务视角标题业务化，并提供视角切换器（双视角）", async () => {
    const dual = buildDualNavigation();
    render(
      <Harness nav={dual} entry="/data-domains?perspective=business">
        <Routes>
          <Route path="/data-domains" element={<DataDomainPage />} />
        </Routes>
      </Harness>,
    );
    const headings = await screen.findAllByRole("heading", { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent("业务域管理");
    const pageHeader = screen.getByTestId("page-header");
    expect(pageHeader).toContainElement(headings[0]);
    const actions = pageHeader.querySelector('[data-slot="actions"]') as HTMLElement;
    expect(actions).toContainElement(screen.getByTestId("nav05-perspective-switcher"));
    const toolbar = pageHeader.querySelector('[data-slot="toolbar"]') as HTMLElement;
    expect(toolbar.textContent).toContain("业务域决定业务对象的主域与授权范围；本页复用既有数据域管理能力。");
    // 页面根节点不再叠加自身 padding（外壳已提供 24px 内容边距）
    expect(pageHeader.parentElement?.style.padding).toBe("");
  });

  it("对象工作台落地页保留视角上下文（切换器 + 详情链接带 perspective）", async () => {
    const dual = buildDualNavigation();
    render(
      <Harness nav={dual} entry="/object-workbench?perspective=business">
        <Routes>
          <Route path="/object-workbench" element={<ObjectWorkbenchListPage />} />
        </Routes>
      </Harness>,
    );
    expect(await screen.findByText("供应商")).toBeInTheDocument();
    expect(screen.getByTestId("nav05-perspective-switcher")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /进入工作台/ });
    expect(link).toHaveAttribute(
      "href",
      "/business-objects/SUPPLIER?perspective=business",
    );
  });

  it("指标目录页业务视角说明指标定义=目录同页（P-02），不复制指标实体", async () => {
    const business = loadFixture<NavigationResponse>("navigation.business.json");
    render(
      <Harness nav={business} entry="/kpi-catalog?perspective=business">
        <Routes>
          <Route path="/kpi-catalog" element={<KpiCatalogPage />} />
        </Routes>
      </Harness>,
    );
    expect(await screen.findByText(/指标定义与指标目录共用本页/)).toBeInTheDocument();
    expect(screen.queryByTestId("nav05-perspective-switcher")).toBeNull();
  });
});

// ── 5. 双语键集一致 ────────────────────────────────────────────────────────
function leafKeys(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value as Record<string, unknown>).flatMap(([key, child]) =>
    leafKeys(child, prefix ? `${prefix}.${key}` : key),
  );
}

describe("dataPerspective · nav05 双语字典一致", () => {
  it("zh-CN 与 en-US 的 nav05 键集一致且非空", () => {
    const zh = (zhCN as unknown as { nav05?: Record<string, unknown> }).nav05;
    const en = (enUS as unknown as { nav05?: Record<string, unknown> }).nav05;
    expect(zh).toBeTruthy();
    expect(en).toBeTruthy();
    expect(leafKeys(en).sort()).toEqual(leafKeys(zh).sort());
    expect(leafKeys(zh).length).toBeGreaterThan(10);
  });
});

// 占位导出避免 TS 未使用告警（测试用到的类型）
const _unused: DataPerspective | null = null;
void _unused;
