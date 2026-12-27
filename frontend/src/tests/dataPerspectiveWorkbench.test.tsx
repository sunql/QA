/**
 * NAV-05 · 本体页签定位、工作台字段白名单/版本冲突、技术映射与原筛选回退。
 *
 * 覆盖：
 * - 业务视角只展示 class/property/semanticRelation；technical 保留 join/canvas/drafts；
 *   深链 ?tab=property / semanticRelation / join / drafts 与 draftKey 定位/回落；
 * - 业务视角非 admin 保持只读（不放开 admin 判断）；
 * - 工作台字段编辑：业务视角仅发送业务字段白名单（不含 sourceColumn/dataType），
 *   技术字段不被覆盖；拒绝修改技术字段；版本冲突（REVISION_CONFLICT）与
 *   草稿阻塞（DRAFT_BLOCKS_DIRECT_WRITE，未发布不进入问答）；
 * - 同一对象切换视角保留 code 与版本；卡片→详情→工作台→技术映射→后退回到原筛选。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { App as AntApp, ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { i18n } from "../i18n";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import type { BusinessObject } from "../types/businessObject";
import type { ObjectWorkbench } from "../types/objectWorkbench";

import {
  resolveCenterPerspectives,
  resolveOntologyTabParam,
  resolvePerspectiveSwitchTarget,
  type NavGroup,
  type NavLeaf,
  type NavigationResponse,
} from "../pages/data-perspective/dataPerspective";
import { DataPerspectiveProvider } from "../pages/data-perspective/DataPerspectiveContext";
import {
  BUSINESS_FIELD_WRITABLE_KEYS,
  TECHNICAL_FIELD_KEYS,
  buildWorkbenchFieldUpdatePayload,
  describeDisallowedBusinessFieldChange,
} from "../pages/object-workbench/workbenchFieldPolicy";
import ObjectWorkbenchPage from "../pages/object-workbench/ObjectWorkbenchPage";
import OntologyPage from "../pages/OntologyPage";
import BusinessObjectPage from "../pages/BusinessObjectPage";
import { WorkbenchConflictError } from "../api/objectWorkbench";

const wbApi = vi.hoisted(() => ({
  getObjectWorkbench: vi.fn(),
  updateObjectWorkbenchField: vi.fn(),
  checkObjectModeling: vi.fn(),
  listAttachableKpis: vi.fn().mockResolvedValue([]),
  attachWorkbenchKpis: vi.fn(),
  detachWorkbenchKpi: vi.fn(),
}));
vi.mock("../api/objectWorkbench", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/objectWorkbench")>();
  return { ...actual, ...wbApi };
});

const ontologyApi = vi.hoisted(() => ({
  listClasses: vi.fn(),
  getClass: vi.fn(),
  listPropertiesByClass: vi.fn(),
  createClass: vi.fn(),
  updateClass: vi.fn(),
  deleteClass: vi.fn(),
  restoreClass: vi.fn(),
  listClassVersions: vi.fn(),
  getClassGrouping: vi.fn().mockRejectedValue(new Error("off")),
  listAllProperties: vi.fn(),
  createProperty: vi.fn(),
  updateProperty: vi.fn(),
  deleteProperty: vi.fn(),
  listMetrics: vi.fn(),
  getMetric: vi.fn(),
  createMetric: vi.fn(),
  updateMetric: vi.fn(),
  deleteMetric: vi.fn(),
  listSemanticRelations: vi.fn(),
  createSemanticRelation: vi.fn(),
  deleteSemanticRelation: vi.fn(),
  backfillRelations: vi.fn(),
  listJoins: vi.fn(),
  createJoin: vi.fn(),
  deleteJoin: vi.fn(),
  runOntologyBatch: vi.fn(),
  previewOntologyBatch: vi.fn(),
  downloadBatchTemplate: vi.fn(),
  parseBatchCsv: vi.fn(),
  searchOntology: vi.fn(),
  syncClassEmbedding: vi.fn(),
  syncMissingEmbeddings: vi.fn(),
  syncMissingGraph: vi.fn(),
}));
vi.mock("../api/ontology", () => ontologyApi);

const draftApi = vi.hoisted(() => ({
  listKnowledgeDrafts: vi.fn().mockResolvedValue([]),
  getDraft: vi.fn().mockResolvedValue({
    draftKey: "ont08-7",
    status: "DRAFT",
    baseReleaseId: 3,
    createdBy: "admin",
    createdTime: "2026-12-27T00:00:00Z",
    items: [],
    releaseId: null,
    releaseIdConflict: false,
    sourceType: null,
    sourceRef: null,
  }),
  preflightDraftItems: vi.fn(),
  approveDraft: vi.fn(),
  rejectDraft: vi.fn(),
  revokeDraft: vi.fn(),
  publishDraft: vi.fn(),
  listDraftProjections: vi.fn().mockResolvedValue([]),
  replayDraftProjections: vi.fn(),
}));
vi.mock("../api/knowledgeDrafts", () => ({
  ...draftApi,
  DRAFT_PROJECTION_TARGETS: [
    "DOCUMENT_RELATION",
    "SEMANTIC_RELATION",
    "GRAPH",
    "VECTOR",
  ],
}));
vi.mock("../api/organizations", () => ({
  listOrganizations: vi.fn().mockResolvedValue([]),
  listOrganizationTree: vi.fn().mockResolvedValue([]),
}));
vi.mock("../api/users", () => ({ listUsers: vi.fn().mockResolvedValue([]) }));

const boApi = vi.hoisted(() => ({
  listBusinessObjects: vi.fn(),
  getBusinessObject: vi.fn(),
  createBusinessObject: vi.fn(),
  updateBusinessObject: vi.fn(),
  deleteBusinessObject: vi.fn(),
}));
vi.mock("../api/businessObject", () => boApi);
vi.mock("../api/dataDomain", () => ({
  listDataDomains: vi.fn().mockResolvedValue([]),
  createDataDomain: vi.fn(),
  updateDataDomain: vi.fn(),
  deleteDataDomain: vi.fn(),
}));
vi.mock("../api/datasource", () => ({
  listDataSources: vi.fn().mockResolvedValue([]),
}));
vi.mock("../api/ontologyGovernance", () => ({
  getObjectGovernancePanel: vi.fn().mockRejectedValue(new Error("off")),
}));
vi.mock("../api/objectKnowledge", () => ({
  getObjectKnowledge: vi.fn().mockRejectedValue(new Error("off")),
}));
vi.mock("../api/ontologyActions", () => ({
  getOntologyActionsView: vi.fn().mockRejectedValue(new Error("off")),
}));
vi.mock("../api/ontologyCanvas", () => ({
  canvasErrorCode: () => null,
  getCanvasCards: vi.fn().mockResolvedValue([]),
  getCanvasClassDetail: vi.fn(),
  getCanvasDraft: vi.fn().mockResolvedValue({}),
  getCanvasGraph: vi.fn().mockResolvedValue({ nodes: [], edges: [] }),
  getCanvasTree: vi.fn().mockResolvedValue([]),
  submitCanvasDraft: vi.fn(),
  validateCanvas: vi.fn(),
  revokeCanvasDraft: vi.fn(),
  getCanvasImpact: vi.fn(),
  getCanvasLayout: vi.fn(),
  saveCanvasLayout: vi.fn(),
}));

// ── 导航 fixtures（与 dataPerspective.test 同口径）──────────────────────────
const HERE = (import.meta as unknown as { dirname?: string }).dirname ?? process.cwd();
const FIXTURE_DIR = resolve(HERE, "../../../docs/nav/fixtures");

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}
function loadFixture<T = NavigationResponse>(name: string): T {
  return JSON.parse(readFileSync(resolve(FIXTURE_DIR, name), "utf-8")) as T;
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

// ── 公共 fixtures ──────────────────────────────────────────────────────────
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
const NORMAL_USER: AuthMeRead = {
  ...ADMIN_USER,
  id: 2,
  username: "nav05-user",
  roles: ["user"],
};

const SUPPLIER_ROW: BusinessObject = {
  code: "SUPPLIER",
  name: "供应商",
  headerClassId: 11,
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: [],
  graphLabel: "Supplier",
  description: "采购业务供应商主数据",
  createdTime: "2026-12-01T00:00:00Z",
  updatedTime: "2026-12-01T00:00:00Z",
};

function makeWorkbench(over: Partial<ObjectWorkbench> = {}): ObjectWorkbench {
  return {
    code: "SUPPLIER",
    name: "供应商",
    description: "采购业务供应商主数据",
    primaryDomainId: "PROCUREMENT",
    attachedDomainIds: [],
    graphLabel: "Supplier",
    headerClassId: 11,
    bound: true,
    revision: "obj-rev-1",
    updatedTime: "2026-12-15T00:00:00Z",
    classes: [
      {
        id: 11,
        className: "Supplier",
        classAlias: "供应商",
        role: "HEADER",
        sourceTable: "MDM.SUPPLIER",
        objectType: "Master",
        objectOwner: "采购部",
        version: 3,
        updatedTime: "2026-12-15T00:00:00Z",
        sharedWithCount: 1,
        shared: false,
        impactObjectCodes: ["SUPPLIER"],
      },
    ],
    fields: [
      {
        id: 101,
        classId: 11,
        className: "Supplier",
        businessName: "供应商名称",
        technicalName: "SUPPLIER_NAME",
        dataType: "STRING",
        unit: null,
        allowedValues: null,
        source: "MDM.SUPPLIER.SUPPLIER_NAME",
        sourceColumn: "SUPPLIER_NAME",
        isNullable: true,
        isPrimaryKey: false,
        isForeignKey: false,
        refClassId: null,
        description: "供应商法定名称",
        revision: "field-rev-1",
        editable: true,
        impactObjectCodes: [],
      },
    ],
    kpis: [],
    joins: [],
    relations: [],
    siblings: [],
    capabilities: {
      canEditFields: true,
      canQueryInstances: true,
      canPublish: true,
      reasons: [],
    },
    ...over,
  };
}

function LocationEcho(): JSX.Element {
  const location = useLocation();
  return <span data-testid="location-echo">{`${location.pathname}${location.search}`}</span>;
}
function BackButton(): JSX.Element {
  const navigate = useNavigate();
  return (
    <button type="button" data-testid="go-back" onClick={() => navigate(-1)}>
      back
    </button>
  );
}

function wrap(entry: string, nav: NavigationResponse, children: React.ReactNode) {
  return (
    <ConfigProvider locale={zhCNLocale}>
      <AntApp>
        <I18nextProvider i18n={i18n}>
          <MemoryRouter initialEntries={[entry]}>
            <DataPerspectiveProvider navigation={nav}>
              {children}
              <LocationEcho />
              <BackButton />
            </DataPerspectiveProvider>
          </MemoryRouter>
        </I18nextProvider>
      </AntApp>
    </ConfigProvider>
  );
}

beforeEach(() => {
  sessionStorage.clear();
  vi.clearAllMocks();
  window.scrollTo = vi.fn();
  useAuthStore.setState({ token: "nav05-jwt", user: ADMIN_USER, mustChangePassword: false });
  ontologyApi.listClasses.mockResolvedValue([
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
      version: 3,
      validFrom: null,
      validTo: null,
    },
  ]);
  ontologyApi.listAllProperties.mockResolvedValue([]);
  ontologyApi.listSemanticRelations.mockResolvedValue([]);
  ontologyApi.listJoins.mockResolvedValue([]);
  ontologyApi.listMetrics.mockResolvedValue([]);
  wbApi.getObjectWorkbench.mockResolvedValue(makeWorkbench());
  wbApi.updateObjectWorkbenchField.mockResolvedValue({
    field: makeWorkbench().fields[0],
    revision: "field-rev-2",
  });
  boApi.listBusinessObjects.mockResolvedValue([SUPPLIER_ROW]);
  boApi.getBusinessObject.mockResolvedValue(SUPPLIER_ROW);
  boApi.updateBusinessObject.mockResolvedValue(SUPPLIER_ROW);
});

// ── 1. 字段白名单 / 版本冲突纯策略 ─────────────────────────────────────────
describe("NAV-05 工作台字段策略（业务字段白名单）", () => {
  const field = makeWorkbench().fields[0];
  const draft = {
    businessName: "新业务名",
    description: "新说明",
    unit: "天",
    allowedValues: ["A", "B"],
    sourceColumn: "CHANGED_COLUMN",
  };

  it("业务视角 payload 只含业务字段白名单，不含 sourceColumn/dataType", () => {
    expect([...BUSINESS_FIELD_WRITABLE_KEYS]).toEqual([
      "businessName",
      "description",
      "unit",
      "allowedValues",
    ]);
    expect([...TECHNICAL_FIELD_KEYS]).toContain("sourceColumn");
    expect([...TECHNICAL_FIELD_KEYS]).toContain("dataType");
    const payload = buildWorkbenchFieldUpdatePayload(draft, "field-rev-1", "business");
    expect(payload).toEqual({
      expectedRevision: "field-rev-1",
      businessName: "新业务名",
      description: "新说明",
      unit: "天",
      allowedValues: ["A", "B"],
    });
    expect(payload).not.toHaveProperty("sourceColumn");
    expect(payload).not.toHaveProperty("dataType");
  });

  it("技术/无视角保留既有 sourceColumn 透传（原语义不变）", () => {
    const payload = buildWorkbenchFieldUpdatePayload(draft, "field-rev-1", "technical");
    expect(payload.sourceColumn).toBe("CHANGED_COLUMN");
    expect(payload.expectedRevision).toBe("field-rev-1");
    const legacy = buildWorkbenchFieldUpdatePayload(draft, "field-rev-1", null);
    expect(legacy.sourceColumn).toBe("CHANGED_COLUMN");
  });

  it("业务视角修改技术字段被显式拒绝（未改则放行）", () => {
    expect(describeDisallowedBusinessFieldChange(draft, field, "business")).toBe(
      "nav05.workbench.technicalFieldsLocked",
    );
    expect(
      describeDisallowedBusinessFieldChange(
        { ...draft, sourceColumn: field.sourceColumn },
        field,
        "business",
      ),
    ).toBeNull();
    expect(describeDisallowedBusinessFieldChange(draft, field, "technical")).toBeNull();
    expect(describeDisallowedBusinessFieldChange(draft, field, null)).toBeNull();
  });
});

// ── 2. 本体页签：业务/技术视角定位与只读 ───────────────────────────────────
describe("NAV-05 本体页签视角定位", () => {
  function renderOntology(entry: string, nav: NavigationResponse, user = ADMIN_USER) {
    useAuthStore.setState({ token: "nav05-jwt", user, mustChangePassword: false });
    return render(
      wrap(
        entry,
        nav,
        <Routes>
          <Route path="/ontology" element={<OntologyPage />} />
          <Route path="/ontology-properties" element={<div>props</div>} />
          <Route path="/local-import" element={<div>local-import</div>} />
        </Routes>,
      ),
    );
  }

  it("业务视角只展示 class/property/semanticRelation（隐藏 join/canvas/drafts）", async () => {
    const dual = buildDualNavigation();
    renderOntology("/ontology?perspective=business&tab=semanticRelation", dual);
    expect(await screen.findByText("业务语义管理")).toBeInTheDocument();
    const tabs = screen.getByRole("tablist");
    // 业务视角隐藏技术页签（i18n 既有页签名）
    const tabLabel = (key: string): string =>
      i18n.t(`forms.ontology.tabs.${key}`, { lng: "zh-CN" }) as string;
    expect(within(tabs).getByText(tabLabel("semanticRelations"))).toBeInTheDocument();
    expect(within(tabs).queryByText(tabLabel("joins"))).toBeNull();
    expect(within(tabs).queryByText(tabLabel("drafts"))).toBeNull();
    expect(within(tabs).queryByText(tabLabel("canvas"))).toBeNull();
    // 深链 semanticRelation 保留在业务视角
    expect(screen.getByRole("tab", { selected: true })).toHaveTextContent(
      tabLabel("semanticRelations"),
    );
    expect(resolveOntologyTabParam("semanticRelation", "business")).toBe(
      "semanticRelation",
    );
  });

  it("业务视角深链 tab=property 定位业务属性；tab=join 非法回 class", async () => {
    const dual = buildDualNavigation();
    const { unmount } = renderOntology(
      "/ontology?perspective=business&tab=property",
      dual,
    );
    const tabs = await screen.findByRole("tablist");
    expect(within(tabs).getByRole("tab", { selected: true })).toHaveTextContent(
      i18n.t("forms.ontology.tabs.properties", { lng: "zh-CN" }) as string,
    );
    unmount();

    renderOntology("/ontology?perspective=business&tab=join", dual);
    const tabs2 = await screen.findByRole("tablist");
    expect(within(tabs2).getByRole("tab", { selected: true })).toHaveTextContent(
      i18n.t("forms.ontology.tabs.classes", { lng: "zh-CN" }) as string,
    );
    expect(within(tabs2).queryByText(
      i18n.t("forms.ontology.tabs.joins", { lng: "zh-CN" }) as string,
    )).toBeNull();
  });

  it("技术视角 deep link join / drafts+draftKey 可定位且保留 draftKey", async () => {
    const dual = buildDualNavigation();
    const { unmount } = renderOntology("/ontology?perspective=technical&tab=join", dual);
    const tabs = await screen.findByRole("tablist");
    expect(within(tabs).getByRole("tab", { selected: true })).toHaveTextContent(
      i18n.t("forms.ontology.tabs.joins", { lng: "zh-CN" }) as string,
    );
    unmount();

    renderOntology(
      "/ontology?perspective=technical&tab=drafts&draftKey=ont08-7",
      dual,
    );
    const tabs2 = await screen.findByRole("tablist");
    expect(within(tabs2).getByRole("tab", { selected: true })).toHaveTextContent(
      i18n.t("forms.ontology.tabs.drafts", { lng: "zh-CN" }) as string,
    );
    await waitFor(() => expect(draftApi.getDraft).toHaveBeenCalled());
    expect(draftApi.getDraft.mock.calls[0][0]).toBe("ont08-7");
  });

  it("双视角切换保留 tab 与 draftKey；业务->技术后同一本体资产（同 code）", async () => {
    const dual = buildDualNavigation();
    renderOntology("/ontology?perspective=technical&tab=drafts&draftKey=ont08-7", dual);
    await screen.findByRole("tablist");
    fireEvent.click(
      within(screen.getByTestId("nav05-perspective-switcher")).getByText("业务视角"),
    );
    await waitFor(() => {
      const echo = screen.getByTestId("location-echo").textContent ?? "";
      expect(echo).toContain("perspective=business");
      expect(echo).toContain("draftKey=ont08-7");
      // drafts 对业务视角非法 => tab 被清理，回落到 class（不展示草稿管理）
      expect(echo).not.toContain("tab=drafts");
    });
    const tabs = await screen.findByRole("tablist");
    expect(within(tabs).getByRole("tab", { selected: true })).toHaveTextContent(
      i18n.t("forms.ontology.tabs.classes", { lng: "zh-CN" }) as string,
    );
  });

  it("业务视角非 admin 保持只读并提示缺口", async () => {
    const dual = buildDualNavigation();
    renderOntology("/ontology?perspective=business&tab=semanticRelation", dual, NORMAL_USER);
    expect(await screen.findByTestId("nav05-business-readonly")).toHaveAttribute(
      "disabled",
    );
    expect(screen.getByText(/业务语义只读说明/)).toBeInTheDocument();
  });

  it("resolvePerspectiveSwitchTarget 带 draftKey 切换保留（纯函数补充）", () => {
    const dual = buildDualNavigation();
    expect(resolveCenterPerspectives(dual)).toEqual(["business", "technical"]);
    const res = resolvePerspectiveSwitchTarget(
      dual,
      "technical",
      "/ontology",
      "?perspective=business&tab=class&draftKey=k1",
    );
    const params = new URLSearchParams(res.search);
    expect(params.get("tab")).toBe("class");
    expect(params.get("draftKey")).toBe("k1");
    expect(params.get("perspective")).toBe("technical");
  });
});

// ── 3. 对象工作台：业务字段编辑 / 技术字段保护 / 冲突 / 草稿阻塞 ───────────
describe("NAV-05 对象工作台业务视角", () => {
  function renderWorkbench(
    entry: string,
    nav: NavigationResponse,
    user = ADMIN_USER,
    code = "SUPPLIER",
  ) {
    useAuthStore.setState({ token: "nav05-jwt", user, mustChangePassword: false });
    return render(
      wrap(entry, nav, <ObjectWorkbenchPage code={code} />),
    );
  }

  async function openFieldDrawer(): Promise<HTMLElement> {
    fireEvent.click(await screen.findByRole("button", { name: /打开字段 供应商名称 的维护抽屉/ }));
    return waitFor(() => {
      const drawer = document.querySelector(".ant-drawer-content") as HTMLElement | null;
      if (!drawer) throw new Error("drawer not found");
      return drawer;
    });
  }

  it("业务视角提示写面范围与 P-06 缺口（不放开 admin 判断）", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    renderWorkbench("/business-objects/SUPPLIER?perspective=business", nav);
    expect(
      await screen.findByTestId("nav05-workbench-business-notice"),
    ).toHaveTextContent(/业务视角只开放业务字段/);
    expect(screen.getByTestId("nav05-workbench-business-notice")).toHaveTextContent(
      /管理员校验/,
    );
  });

  it("字段抽屉：业务视角只允许业务字段，源列只读；保存 payload 不含技术字段", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    renderWorkbench("/business-objects/SUPPLIER?perspective=business", nav);
    const drawer = await openFieldDrawer();
    const sourceInput = within(drawer).getByLabelText("源列") as HTMLInputElement;
    expect(sourceInput).toBeDisabled();
    const businessInput = within(drawer).getByLabelText("业务名") as HTMLInputElement;
    fireEvent.change(businessInput, { target: { value: "供应商新名称" } });
    fireEvent.click(within(drawer).getByRole("button", { name: /保\s*存/ }));
    await waitFor(() => expect(wbApi.updateObjectWorkbenchField).toHaveBeenCalled());
    const [code, fieldId, payload] = wbApi.updateObjectWorkbenchField.mock.calls[0];
    expect(code).toBe("SUPPLIER");
    expect(fieldId).toBe(101);
    expect(payload.expectedRevision).toBe("field-rev-1");
    expect(payload.businessName).toBe("供应商新名称");
    expect(payload).not.toHaveProperty("sourceColumn");
    expect(payload).not.toHaveProperty("dataType");
    // 技术字段值未被覆盖（服务端读模型原值仍展示）
    expect(screen.getAllByText("SUPPLIER_NAME").length).toBeGreaterThan(0);
    expect(screen.getAllByText("MDM.SUPPLIER.SUPPLIER_NAME").length).toBeGreaterThan(0);
  });

  it("版本冲突（REVISION_CONFLICT）展示服务端当前值且保留输入", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    wbApi.updateObjectWorkbenchField.mockRejectedValue(
      new WorkbenchConflictError({
        code: "REVISION_CONFLICT",
        expectedRevision: "field-rev-1",
        currentRevision: "field-rev-9",
        current: { ...makeWorkbench().fields[0], businessName: "服务端新值" },
      }),
    );
    renderWorkbench("/business-objects/SUPPLIER?perspective=business", nav);
    const drawer = await openFieldDrawer();
    const input = within(drawer).getByLabelText("业务名") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "本地未保存值" } });
    fireEvent.click(within(drawer).getByRole("button", { name: /保\s*存/ }));
    expect(
      await within(drawer).findByText(
        /字段已被他人修改，请复核服务端当前值后再提交/,
      ),
    ).toBeInTheDocument();
    expect(within(drawer).getByText("服务端新值")).toBeInTheDocument();
    expect((within(drawer).getByLabelText("业务名") as HTMLInputElement).value).toBe(
      "本地未保存值",
    );
  });

  it("未发布草稿阻塞直写（#334）：提示 draftKey 且不进入问答", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    wbApi.updateObjectWorkbenchField.mockRejectedValue(
      new WorkbenchConflictError({
        code: "DRAFT_BLOCKS_DIRECT_WRITE",
        draftKey: "ont08-7",
        targetKind: "PROPERTY",
        targetId: 101,
      } as unknown as {
        code: "REVISION_CONFLICT";
      }),
    );
    renderWorkbench("/business-objects/SUPPLIER?perspective=business", nav);
    const drawer = await openFieldDrawer();
    const input = within(drawer).getByLabelText("业务名") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "待审草稿值" } });
    fireEvent.click(within(drawer).getByRole("button", { name: /保\s*存/ }));
    expect(
      await within(drawer).findByText(/该字段已有未发布草稿（ont08-7）/),
    ).toBeInTheDocument();
    expect(within(drawer).getByText(/未发布草稿不会进入问答/)).toBeInTheDocument();
  });

  it("非 admin 字段只读：保存禁用且不发起写请求", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    wbApi.getObjectWorkbench.mockResolvedValue(
      makeWorkbench({
        fields: [{ ...makeWorkbench().fields[0], editable: false }],
        capabilities: {
          canEditFields: false,
          canQueryInstances: false,
          canPublish: false,
          reasons: ["当前身份没有维护权限"],
        },
      }),
    );
    renderWorkbench("/business-objects/SUPPLIER?perspective=business", nav, NORMAL_USER);
    const drawer = await openFieldDrawer();
    expect(within(drawer).getByText("该字段只读")).toBeInTheDocument();
    const save = within(drawer).getByRole("button", { name: /保\s*存/ });
    expect(save).toBeDisabled();
    fireEvent.click(save);
    expect(wbApi.updateObjectWorkbenchField).not.toHaveBeenCalled();
  });

  it("越权写入被服务端拒绝（403）后数据未变", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    wbApi.updateObjectWorkbenchField.mockRejectedValue(
      Object.assign(new Error("无权限"), { status: 403 }),
    );
    renderWorkbench("/business-objects/SUPPLIER?perspective=business", nav);
    const drawer = await openFieldDrawer();
    fireEvent.change(within(drawer).getByLabelText("业务名"), {
      target: { value: "越权修改" },
    });
    fireEvent.click(within(drawer).getByRole("button", { name: /保\s*存/ }));
    await waitFor(() => expect(wbApi.updateObjectWorkbenchField).toHaveBeenCalled());
    // 不触发成功重载/覆盖；服务端读模型保持不变
    expect(wbApi.getObjectWorkbench).toHaveBeenCalledTimes(1);
    expect(screen.getByText("供应商名称")).toBeInTheDocument();
  });

  it("双视角切换同一对象保留 code 与版本（同一读模型）", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    renderWorkbench("/business-objects/SUPPLIER?perspective=business", nav);
    expect(await screen.findByText("供应商")).toBeInTheDocument();
    fireEvent.click(
      within(screen.getByTestId("nav05-perspective-switcher")).getByText("技术视角"),
    );
    await waitFor(() => {
      const echo = screen.getByTestId("location-echo").textContent ?? "";
      expect(echo).toContain("/business-objects/SUPPLIER");
      expect(echo).toContain("perspective=technical");
    });
    // 同一对象读模型（code / revision / 主类版本）未变，未复制实体
    expect(screen.getByText("SUPPLIER")).toBeInTheDocument();
    expect(screen.getByText(/v3/)).toBeInTheDocument();
    expect(wbApi.getObjectWorkbench.mock.calls.every(([code]) => code === "SUPPLIER")).toBe(
      true,
    );
    // 技术视角下技术映射快捷入口按技术视角可见
    expect(screen.getAllByText("供应商").length).toBeGreaterThan(0);
  });

  it("业务视角提供技术映射快捷入口；切换技术视角可见技术页签", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    renderWorkbench("/business-objects/SUPPLIER?perspective=business", nav);
    const link = await screen.findByTestId("nav05-technical-mapping-link");
    expect(link).toHaveAttribute(
      "href",
      "/ontology?tab=join&perspective=technical",
    );
    // P1 业务治理快捷入口存在且说明受限动作
    expect(screen.getByTestId("nav05-workbench-quick-entries")).toBeInTheDocument();
    expect(screen.getByText(/独立业务治理接口尚未提供/)).toBeInTheDocument();
    expect(screen.getByTestId("nav05-quick-owner")).toHaveTextContent("采购部");
  });
});

// ── 4. 卡片 → 详情/工作台 → 技术映射 → 后退回到原筛选 ─────────────────────
describe("NAV-05 业务路径与筛选恢复", () => {
  it("卡片→详情/工作台→技术映射→后退两次回到原筛选列表", async () => {
    const nav = withTechnicalBusinessObjects(buildDualNavigation());
    render(
      wrap(
        "/business-objects?perspective=business&domain=PROCUREMENT&q=%E4%BE%9B&status=bound",
        nav,
        <Routes>
          <Route path="/business-objects" element={<BusinessObjectPage />} />
          <Route path="/business-objects/:code" element={<BusinessObjectPage />} />
          <Route path="/ontology" element={<OntologyPage />} />
          <Route path="/local-import" element={<div>local-import</div>} />
        </Routes>,
      ),
    );
    const card = await screen.findByTestId("ont01-card-item-SUPPLIER");
    // 点击卡片主体进入详情（工作台）
    fireEvent.click(within(card).getByText("供应商"));
    expect(await screen.findByText("供应商名称")).toBeInTheDocument();
    // 工作台业务视角有技术映射快捷入口；同页跳转（保留历史以便后退）
    fireEvent.click(await screen.findByTestId("nav05-technical-mapping-link"));
    await waitFor(() => {
      const echo = screen.getByTestId("location-echo").textContent ?? "";
      expect(echo).toContain("/ontology");
      expect(echo).toContain("perspective=technical");
      expect(echo).toContain("tab=join");
    });
    // 后退：技术映射 -> 详情/工作台
    fireEvent.click(screen.getByTestId("go-back"));
    await waitFor(() => {
      const echo = screen.getByTestId("location-echo").textContent ?? "";
      expect(echo).toContain("/business-objects/SUPPLIER");
    });
    expect(await screen.findByText("供应商名称")).toBeInTheDocument();
    // 再后退：详情 -> 原筛选列表
    fireEvent.click(screen.getByTestId("go-back"));
    await waitFor(() => {
      const echo = screen.getByTestId("location-echo").textContent ?? "";
      expect(echo).toContain("/business-objects?");
      expect(echo).toContain("domain=PROCUREMENT");
      expect(echo).toContain("q=%E4%BE%9B");
      expect(echo).toContain("status=bound");
      expect(echo).toContain("perspective=business");
    });
    expect(await screen.findByTestId("ont01-card-item-SUPPLIER")).toBeInTheDocument();
  });
});
