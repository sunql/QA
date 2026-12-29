/** C01 · 业务对象卡片列表与字段契约收口（V1.0 收口 · C 线 · W1）。
 *
 * 覆盖：
 * - 责任部门 / 责任人独立展示，缺哪项哪项「待维护」，部门不冒充责任人；
 * - 禁止 objectOwner / 旧合并字段冒充责任人；标识无显示名 ⇒ 待维护；
 * - 发布状态只读 publishStatus（B01 映射），null = 未知（待维护）；
 * - 业务视角卡片隐藏对象码 / 域码（技术视角保留）；
 * - 对象类型图标（供应商 / 物料 / 订单 / 到货 / 未知兜底）；
 * - 列表与卡片共用状态、责任映射（两视图一致）；
 * - 分组：对象类型 / 责任部门 / 责任人，缺字段进「未维护」组；
 * - 卡片分页与分组分页走同一 URL 页码；
 * - 详情页头显示同一套状态 / 责任部门 / 责任人。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, useLocation } from "react-router-dom";

import { enUS, i18n, zhCN } from "../i18n";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import type { BusinessObject } from "../types/businessObject";
import type { OntologyClass } from "../types/ontology";
import { DataPerspectiveProvider } from "../pages/data-perspective/DataPerspectiveContext";

const api = vi.hoisted(() => ({
  listBusinessObjects: vi.fn(),
  getBusinessObject: vi.fn(),
  createBusinessObject: vi.fn(),
  updateBusinessObject: vi.fn(),
  deleteBusinessObject: vi.fn(),
  listDataDomains: vi.fn(),
  listClasses: vi.fn(),
}));
vi.mock("../api/businessObject", () => ({
  listBusinessObjects: api.listBusinessObjects,
  getBusinessObject: api.getBusinessObject,
  createBusinessObject: api.createBusinessObject,
  updateBusinessObject: api.updateBusinessObject,
  deleteBusinessObject: api.deleteBusinessObject,
}));
vi.mock("../api/dataDomain", () => ({
  listDataDomains: api.listDataDomains,
}));
vi.mock("../api/ontology", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/ontology")>();
  return { ...actual, listClasses: api.listClasses };
});

import BusinessObjectPage from "../pages/BusinessObjectPage";
import BusinessObjectCardGrid from "../pages/business-object/BusinessObjectCardGrid";
import {
  readBusinessObjectCardMeta,
  formatBusinessObjectStatus,
} from "../pages/business-object/businessObjectCardMeta";
import {
  groupBusinessObjects,
  resolveBusinessObjectGroupDimension,
} from "../pages/business-object/businessObjectGrouping";
import { resolveBusinessObjectKind } from "../pages/business-object/businessObjectKind";
import { WorkbenchIdentity } from "../pages/object-workbench/ObjectWorkbenchIntro";

const ADMIN_USER: AuthMeRead = {
  id: 31,
  username: "c01-admin",
  displayName: "C01 admin",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["user", "admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

function makeClass(overrides: Partial<OntologyClass> & { id: number; className: string }): OntologyClass {
  return {
    classAlias: null,
    description: null,
    sourceTable: null,
    parentClassId: null,
    objectType: null,
    objectOwner: null,
    createdBy: null,
    createdTime: null,
    updatedTime: null,
    version: 1,
    validFrom: null,
    validTo: null,
    ...overrides,
  };
}

const CLASSES: OntologyClass[] = [
  makeClass({ id: 11, className: "Supplier", classAlias: "供应商", objectType: "Master" }),
  makeClass({ id: 12, className: "PurchaseOrder", classAlias: "采购订单", objectType: "Transaction" }),
  makeClass({ id: 13, className: "Receipt", classAlias: "到货单", objectType: "Transaction" }),
  makeClass({ id: 14, className: "WorkOrder", classAlias: "生产工单", objectType: "Reference" }),
  makeClass({ id: 15, className: "CustomClass", classAlias: "自定义类", objectType: null }),
  makeClass({ id: 16, className: "GhostClass", classAlias: "幽灵责任", objectType: "Event" }),
];

function baseRow(overrides: Partial<BusinessObject> = {}): BusinessObject {
  return {
    code: "C01BOTH",
    name: "供应商",
    headerClassId: 11,
    primaryDomainId: "PROCUREMENT",
    attachedDomainIds: [],
    graphLabel: "Supplier",
    description: null,
    createdTime: "2026-12-29T00:00:00Z",
    updatedTime: "2026-12-29T00:00:00Z",
    ...overrides,
  };
}

/** 真实数据矩阵：仅部门 / 仅人 / 都缺 / 都全 × 已发布 / 待维护 / 归档等。 */
const MATRIX_ROWS: BusinessObject[] = [
  baseRow({
    code: "C01BOTH",
    name: "供应商",
    headerClassId: 11,
    graphLabel: "Supplier",
    responsibleDepartment: "d01_org_proc",
    responsibleDepartmentName: "D01 采购部",
    responsibleUser: "d01_buyer_proc",
    responsibleUserName: "D01 采购角色",
    publishStatus: "PUBLISHED",
    publishedReleaseId: 1,
    publishedReleaseVersion: "c01-release-active",
  }),
  baseRow({
    code: "C01DEPT",
    name: "采购订单",
    headerClassId: 12,
    graphLabel: "PurchaseOrder",
    responsibleDepartment: "d01_org_legal",
    responsibleDepartmentName: "D01 法务部",
    responsibleUser: null,
    responsibleUserName: null,
    publishStatus: null,
  }),
  baseRow({
    code: "C01USER",
    name: "到货单",
    headerClassId: 13,
    graphLabel: "Receipt",
    responsibleDepartment: null,
    responsibleDepartmentName: null,
    responsibleUser: "d01_legal_proc",
    responsibleUserName: "D01 法务角色",
    publishStatus: "ARCHIVED",
    publishedReleaseId: 2,
  }),
  baseRow({
    code: "C01NONE",
    name: "生产工单",
    headerClassId: 14,
    graphLabel: "WorkOrder",
    responsibleDepartment: null,
    responsibleDepartmentName: null,
    responsibleUser: null,
    responsibleUserName: null,
    publishStatus: null,
  }),
  baseRow({
    code: "C01GHOST",
    name: "幽灵责任对象",
    headerClassId: 16,
    graphLabel: "GhostClass",
    responsibleDepartment: "ghost_dept",
    responsibleDepartmentName: null,
    responsibleUser: "ghost_user",
    responsibleUserName: null,
    publishStatus: "DRAFT",
  }),
  baseRow({
    code: "C01CUSTOM",
    name: "Custom English Object",
    headerClassId: 15,
    graphLabel: null,
    responsibleDepartment: "d01_org_plain",
    responsibleDepartmentName: "D01 普通业务组",
    responsibleUser: "d01_user_plain",
    responsibleUserName: "D01 普通角色",
    publishStatus: "PENDING",
  }),
];

const DOMAINS = [
  { code: "PROCUREMENT", name: "采购域", primaryOrgId: null, primaryOrgName: null, description: null, enabled: true, createdTime: "2026-10-01T00:00:00Z", updatedTime: "2026-10-01T00:00:00Z" },
  { code: "LOGISTICS", name: "物流域", primaryOrgId: null, primaryOrgName: null, description: null, enabled: true, createdTime: "2026-10-01T00:00:00Z", updatedTime: "2026-10-01T00:00:00Z" },
  { code: "QUALITY", name: "质量域", primaryOrgId: null, primaryOrgName: null, description: null, enabled: true, createdTime: "2026-10-01T00:00:00Z", updatedTime: "2026-10-01T00:00:00Z" },
];

function withProviders(children: React.ReactNode) {
  return (
    <ConfigProvider locale={zhCNLocale}>
      <I18nextProvider i18n={i18n}>{children}</I18nextProvider>
    </ConfigProvider>
  );
}

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="c01-location">{location.search}</span>;
}

function renderPage(options: {
  entry?: string;
  perspective?: "business" | "technical";
  rows?: BusinessObject[];
  classes?: OntologyClass[];
} = {}) {
  useAuthStore.setState({ token: "test-jwt", user: ADMIN_USER });
  api.listBusinessObjects.mockResolvedValue(options.rows ?? MATRIX_ROWS);
  api.listClasses.mockResolvedValue(options.classes ?? CLASSES);
  api.getBusinessObject.mockResolvedValue((options.rows ?? MATRIX_ROWS)[0]);
  const perspective = options.perspective ?? "business";
  return render(
    <MemoryRouter initialEntries={[options.entry ?? "/business-objects"]}>
      {withProviders(
        <DataPerspectiveProvider perspectives={[perspective, "technical"] as never}>
          <BusinessObjectPage />
          <LocationProbe />
        </DataPerspectiveProvider>,
      )}
    </MemoryRouter>,
  );
}

function renderGrid(rows: BusinessObject[], fieldScope: "business" | "technical" = "technical") {
  return render(
    <MemoryRouter>{withProviders(
      <BusinessObjectCardGrid
        rows={rows}
        nameByCode={new Map([["PROCUREMENT", "采购域"], ["LOGISTICS", "物流域"], ["QUALITY", "质量域"]])}
        canMaintain={false}
        onEdit={() => undefined}
        onDelete={() => undefined}
        onOpenDetail={() => undefined}
        fieldScope={fieldScope}
        classById={new Map(CLASSES.map((c) => [c.id, c]))}
      />
    )}</MemoryRouter>,
  );
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  api.listBusinessObjects.mockReset();
  api.getBusinessObject.mockReset();
  api.listDataDomains.mockReset();
  api.listDataDomains.mockResolvedValue(DOMAINS);
  api.listClasses.mockReset();
  api.listClasses.mockResolvedValue(CLASSES);
  api.createBusinessObject.mockReset();
  api.updateBusinessObject.mockReset();
  api.deleteBusinessObject.mockReset();
});

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe("C01 · 字段契约（责任独立 + 发布状态）", () => {
  it("readBusinessObjectCardMeta：部门/责任人各自独立，缺显示名 ⇒ null，不读旧合并字段与 objectOwner", () => {
    expect(readBusinessObjectCardMeta(baseRow())).toEqual({
      department: null,
      user: null,
      status: null,
      releaseVersion: null,
    });
    expect(
      readBusinessObjectCardMeta(
        baseRow({
          responsibleDepartmentName: "采购部",
          responsibleUserName: "张三",
          publishStatus: "PUBLISHED",
          publishedReleaseVersion: "v1",
        }),
      ),
    ).toEqual({
      department: "采购部",
      user: "张三",
      status: "PUBLISHED",
      releaseVersion: "v1",
    });
    // 只有部门 ⇒ 责任人必须为 null（不能把部门当人）
    const deptOnly = readBusinessObjectCardMeta(
      baseRow({ responsibleDepartmentName: "采购部" }),
    );
    expect(deptOnly.department).toBe("采购部");
    expect(deptOnly.user).toBeNull();
    // 标识在但显示名 null（解析不到实体）⇒ 视为未填
    expect(
      readBusinessObjectCardMeta(
        baseRow({
          responsibleDepartment: "ghost_dept",
          responsibleDepartmentName: null,
          responsibleUser: "ghost_user",
          responsibleUserName: null,
        }),
      ),
    ).toMatchObject({ department: null, user: null });
    // 旧合并字段 / ACL objectOwner 一律不认
    const legacy = readBusinessObjectCardMeta(
      baseRow({
        responsibility: "采购部",
        owner: "采购部",
        objectOwner: "采购部",
        status: "PUBLISHED",
      } as Partial<BusinessObject>),
    );
    expect(legacy.department).toBeNull();
    expect(legacy.user).toBeNull();
    expect(legacy.status).toBeNull();
  });

  it("B01 状态映射（含 null 未知不回落已发布）", () => {
    expect(formatBusinessObjectStatus("PUBLISHED", i18n.t.bind(i18n))).toBe("已发布");
    expect(formatBusinessObjectStatus("ARCHIVED", i18n.t.bind(i18n))).toBe("已归档");
    expect(formatBusinessObjectStatus("PENDING", i18n.t.bind(i18n))).toBe("待维护");
    expect(formatBusinessObjectStatus("DRAFT", i18n.t.bind(i18n))).toBe("草稿");
    expect(formatBusinessObjectStatus(null, i18n.t.bind(i18n))).toBe("待维护");
    expect(formatBusinessObjectStatus("CUSTOM_STATE", i18n.t.bind(i18n))).toBe("CUSTOM_STATE");
  });

  it("卡片：责任部门/责任人两行独立，缺一项该项待维护（不把部门当人）", () => {
    renderGrid(MATRIX_ROWS, "business");
    const both = screen.getByTestId("ont01-card-item-C01BOTH");
    expect(within(both).getByTestId("ont01-card-department-C01BOTH")).toHaveTextContent(
      "责任部门：D01 采购部",
    );
    expect(within(both).getByTestId("ont01-card-user-C01BOTH")).toHaveTextContent(
      "责任人：D01 采购角色",
    );

    const deptOnly = screen.getByTestId("ont01-card-item-C01DEPT");
    expect(within(deptOnly).getByTestId("ont01-card-department-C01DEPT")).toHaveTextContent(
      "责任部门：D01 法务部",
    );
    expect(within(deptOnly).getByTestId("ont01-card-user-C01DEPT")).toHaveTextContent(
      "责任人：待维护",
    );

    const userOnly = screen.getByTestId("ont01-card-item-C01USER");
    expect(within(userOnly).getByTestId("ont01-card-department-C01USER")).toHaveTextContent(
      "责任部门：待维护",
    );
    expect(within(userOnly).getByTestId("ont01-card-user-C01USER")).toHaveTextContent(
      "责任人：D01 法务角色",
    );

    const none = screen.getByTestId("ont01-card-item-C01NONE");
    expect(within(none).getByTestId("ont01-card-department-C01NONE")).toHaveTextContent(
      "责任部门：待维护",
    );
    expect(within(none).getByTestId("ont01-card-user-C01NONE")).toHaveTextContent(
      "责任人：待维护",
    );

    // 标识存在但显示名解析不到实体 ⇒ 也是「待维护」，不显示幽灵标识/伪造人名
    const ghost = screen.getByTestId("ont01-card-item-C01GHOST");
    expect(within(ghost).getByTestId("ont01-card-department-C01GHOST")).toHaveTextContent(
      "责任部门：待维护",
    );
    expect(within(ghost).getByTestId("ont01-card-user-C01GHOST")).toHaveTextContent(
      "责任人：待维护",
    );
    expect(ghost.textContent).not.toContain("ghost_dept");
    expect(ghost.textContent).not.toContain("ghost_user");
  });

  it("卡片：状态与责任互不覆盖（空责任仍显示已发布）", () => {
    renderGrid([
      baseRow({ code: "PUBONLY", publishStatus: "PUBLISHED" }),
    ]);
    const status = screen.getByTestId("ont01-card-status-PUBONLY");
    expect(status).toHaveTextContent("已发布");
    expect(screen.getByTestId("ont01-card-department-PUBONLY")).toHaveTextContent("待维护");
    expect(screen.getByTestId("ont01-card-user-PUBONLY")).toHaveTextContent("待维护");
  });
});

describe("C01 · 卡片视角字段（业务隐藏 code / 域码，技术保留）", () => {
  it("业务视角：卡片不出现对象码与域码；技术视角保留", () => {
    const rows = [
      baseRow({
        code: "C01BOTH",
        name: "供应商",
        primaryDomainId: "PROCUREMENT",
        attachedDomainIds: ["LOGISTICS"],
        graphLabel: "Supplier",
      }),
    ];
    const business = renderGrid(rows, "business");
    const card = screen.getByTestId("ont01-card-item-C01BOTH");
    expect(card.textContent).toContain("供应商");
    expect(card.textContent).toContain("采购域");
    expect(card.textContent).not.toContain("C01BOTH");
    expect(card.textContent).not.toContain("PROCUREMENT");
    expect(card.textContent).not.toContain("LOGISTICS");
    // 图标签属于业务标识，保留
    expect(card.textContent).toContain("本体类");
    expect(card.textContent).toContain("Supplier");
    business.unmount();

    renderGrid(rows, "technical");
    const techCard = screen.getByTestId("ont01-card-item-C01BOTH");
    expect(techCard.textContent).toContain("C01BOTH");
    expect(techCard.textContent).toContain("PROCUREMENT");
    expect(techCard.textContent).toContain("LOGISTICS");
  });
});

describe("C01 · 对象类型图标与分组", () => {
  it("对象类型识别：供应商/物料/订单/到货 + 未知兜底", () => {
    expect(resolveBusinessObjectKind({ code: "SUPPLIER", name: "供应商" })).toBe("supplier");
    expect(resolveBusinessObjectKind({ code: "ITEM", name: "物料" })).toBe("material");
    expect(resolveBusinessObjectKind({ code: "PO", name: "采购订单" })).toBe("order");
    expect(resolveBusinessObjectKind({ code: "RECEIPT", name: "到货单" })).toBe("receipt");
    expect(resolveBusinessObjectKind({ code: "X1", name: "自定义对象" })).toBe("unknown");
    expect(resolveBusinessObjectKind({})).toBe("unknown");
  });

  it("卡片按对象类型展示不同图标，未知类型有兜底", () => {
    renderGrid(MATRIX_ROWS, "business");
    expect(screen.getByTestId("ont01-card-icon-C01BOTH")).toHaveAttribute("data-kind", "supplier");
    expect(screen.getByTestId("ont01-card-icon-C01DEPT")).toHaveAttribute("data-kind", "order");
    expect(screen.getByTestId("ont01-card-icon-C01USER")).toHaveAttribute("data-kind", "receipt");
    expect(screen.getByTestId("ont01-card-icon-C01NONE")).toHaveAttribute("data-kind", "order");
    expect(screen.getByTestId("ont01-card-icon-C01CUSTOM")).toHaveAttribute("data-kind", "unknown");
  });

  it("分组维度解析：非法值回落 none", () => {
    expect(resolveBusinessObjectGroupDimension("type")).toBe("type");
    expect(resolveBusinessObjectGroupDimension("department")).toBe("department");
    expect(resolveBusinessObjectGroupDimension("user")).toBe("user");
    expect(resolveBusinessObjectGroupDimension(null)).toBe("none");
    expect(resolveBusinessObjectGroupDimension("whatever")).toBe("none");
  });

  it("按对象类型分组：类型组按固定序，缺/无类型进「未维护」组且排最后", () => {
    const classById = new Map(CLASSES.map((c) => [c.id, c]));
    const groups = groupBusinessObjects(MATRIX_ROWS, "type", classById);
    const labels = groups.map((g) => (g.missing ? "未维护" : g.value));
    expect(labels).toEqual(["Master", "Transaction", "Reference", "Event", "未维护"]);
    expect(groups[groups.length - 1].rows.map((r) => r.code)).toEqual(["C01CUSTOM"]);
    expect(groups[0].rows.map((r) => r.code)).toEqual(["C01BOTH"]);
  });

  it("按责任部门/责任人分组：缺字段各自进「未维护」组且排最后", () => {
    const classById = new Map(CLASSES.map((c) => [c.id, c]));
    const byDept = groupBusinessObjects(MATRIX_ROWS, "department", classById);
    expect(byDept[byDept.length - 1].missing).toBe(true);
    expect(byDept[byDept.length - 1].rows.map((r) => r.code).sort()).toEqual(
      ["C01GHOST", "C01NONE", "C01USER"].sort(),
    );
    expect(byDept.filter((g) => !g.missing).map((g) => g.value).sort()).toEqual(
      ["D01 采购部", "D01 法务部", "D01 普通业务组"].sort(),
    );

    const byUser = groupBusinessObjects(MATRIX_ROWS, "user", classById);
    expect(byUser[byUser.length - 1].missing).toBe(true);
    expect(byUser[byUser.length - 1].rows.map((r) => r.code).sort()).toEqual(
      ["C01DEPT", "C01GHOST", "C01NONE"].sort(),
    );
    // 仅部门（C01DEPT）不能被归到任何人名下
    expect(byUser.filter((g) => !g.missing).map((g) => g.value).sort()).toEqual(
      ["D01 采购角色", "D01 法务角色", "D01 普通角色"].sort(),
    );
  });

  it("页面：group URL 参数渲染分组区块（卡片），分组控件在工具条中", async () => {
    renderPage({ entry: "/business-objects?perspective=business&view=card&group=department" });
    await screen.findByTestId("ont01-card-item-C01BOTH");
    const titles = Array.from(
      document.querySelectorAll('[data-testid^="bizobj-group-title-"]'),
    ).map((el) => (el.textContent ?? "").trim());
    expect(titles).toContain("D01 采购部");
    expect(titles).toContain("D01 法务部");
    expect(titles[titles.length - 1]).toBe("未维护");
    expect(screen.getByTestId("bizobj-group-select")).toBeInTheDocument();
  });

  it("页面：group=user 在列表视图同样按组渲染（列表/卡片共用分组）", async () => {
    renderPage({ entry: "/business-objects?perspective=business&view=list&group=user" });
    await screen.findByTestId("bizobj-group-title-user:D01 采购角色");
    const titles = Array.from(
      document.querySelectorAll('[data-testid^="bizobj-group-title-"]'),
    ).map((el) => (el.textContent ?? "").trim());
    expect(titles[titles.length - 1]).toBe("未维护");
    expect(titles.slice(0, -1).sort()).toEqual(
      ["D01 普通角色", "D01 法务角色", "D01 采购角色"].sort(),
    );
    // 列表每个分组表格都有责任列（两视图一致）
    const tables = screen.getAllByRole("table");
    expect(tables.length).toBe(4);
  });
});

describe("C01 · 列表与卡片两视图一致", () => {
  it("列表包含状态 / 责任部门 / 责任人列，显示同一套映射", async () => {
    renderPage({ entry: "/business-objects?perspective=business&view=list" });
    await screen.findByText("供应商");
    const headers = Array.from(document.querySelectorAll("thead th")).map((th) =>
      (th.textContent ?? "").replace(/[?？]/g, "").trim(),
    );
    expect(headers).toEqual([
      "名称",
      "主数据域",
      "附加数据域",
      "状态",
      "责任归属",
      "图标签",
      "描述",
      "操作",
    ]);
    // C01BOTH 已发布 + 部门 + 责任人（各自独立）
    const both = screen.getByText("供应商").closest("tr") as HTMLElement;
    expect(within(both).getByText("已发布")).toBeInTheDocument();
    expect(within(both).getByTestId("ont01-list-department-C01BOTH")).toHaveTextContent(
      "责任部门：D01 采购部",
    );
    expect(within(both).getByTestId("ont01-list-user-C01BOTH")).toHaveTextContent(
      "责任人：D01 采购角色",
    );
    // C01DEPT 仅部门 ⇒ 行内：状态待维护、责任人待维护（各自独立）
    const deptRow = screen.getByText("采购订单").closest("tr") as HTMLElement;
    expect(within(deptRow).getByTestId("ont01-list-department-C01DEPT")).toHaveTextContent(
      "责任部门：D01 法务部",
    );
    expect(within(deptRow).getByTestId("ont01-list-user-C01DEPT")).toHaveTextContent(
      "责任人：待维护",
    );
  });

  it("业务视角列表不出现对象代码列；技术视角出现", async () => {
    const business = renderPage({ entry: "/business-objects?perspective=business&view=list" });
    await screen.findByText("供应商");
    const businessHeaders = Array.from(document.querySelectorAll("thead th")).map(
      (th) => (th.textContent ?? "").trim(),
    );
    expect(businessHeaders.some((h) => h.startsWith("代码"))).toBe(false);
    business.unmount();

    renderPage({ entry: "/business-objects?perspective=technical&view=list" });
    await screen.findByText("供应商");
    const techHeaders = Array.from(document.querySelectorAll("thead th")).map(
      (th) => (th.textContent ?? "").trim(),
    );
    expect(techHeaders.some((h) => h.startsWith("代码"))).toBe(true);
  });

  it("自定义英文业务数据按原文保留（不误翻译）", async () => {
    renderPage({ entry: "/business-objects?perspective=business&view=card" });
    const card = await screen.findByTestId("ont01-card-item-C01CUSTOM");
    expect(card.textContent).toContain("Custom English Object");
    expect(card.textContent).toContain("D01 普通业务组");
  });
});

describe("C01 · 分页（卡片与分组）", () => {
  const manyRows = Array.from({ length: 25 }, (_, i) =>
    baseRow({
      code: `C01P${String(i + 1).padStart(2, "0")}`,
      name: `对象${i + 1}`,
      headerClassId: i % 2 === 0 ? 11 : 12,
      graphLabel: i % 2 === 0 ? "Supplier" : "PurchaseOrder",
      responsibleDepartmentName: i % 3 === 0 ? "D01 采购部" : null,
    }),
  );

  it("卡片视图按 URL 页码分页（第一页 20、第二页 5）", async () => {
    const first = renderPage({
      entry: "/business-objects?perspective=business&view=card",
      rows: manyRows,
    });
    await waitFor(() =>
      expect(screen.getAllByTestId(/^ont01-card-item-/)).toHaveLength(20),
    );
    expect(screen.getByTestId("c01-location").textContent).not.toContain("page=");
    first.unmount();

    renderPage({
      entry: "/business-objects?perspective=business&view=card&page=2",
      rows: manyRows,
    });
    await waitFor(() =>
      expect(screen.getAllByTestId(/^ont01-card-item-/)).toHaveLength(5),
    );
  });

  it("分组模式下仍按 URL 页码分页", async () => {
    renderPage({
      entry: "/business-objects?perspective=business&view=card&group=type&page=2",
      rows: manyRows,
    });
    await waitFor(() =>
      expect(screen.getAllByTestId(/^ont01-card-item-/)).toHaveLength(5),
    );
  });
});

describe("C01 · 详情页头与列表/卡片一致", () => {
  const t = (key: string, vars?: Record<string, string | number | boolean>) =>
    i18n.t(key, (vars ?? {}) as never);

  it("WorkbenchIdentity 展示状态 / 责任部门 / 责任人（缺项各自待维护）", () => {
    const workbench = {
      code: "C01BOTH",
      name: "供应商",
      bound: true,
      classes: [],
      fields: [],
      kpis: [],
      joins: [],
      relations: [],
      siblings: [],
      capabilities: { canEditFields: false, canQueryInstances: false, canPublish: false, reasons: [] },
    } as never;
    const { unmount } = render(
      withProviders(
        <MemoryRouter>
          <WorkbenchIdentity
            workbench={workbench}
            t={t as never}
            onOpenWizard={() => undefined}
            summary={baseRow({
              responsibleDepartmentName: "D01 采购部",
              responsibleUserName: "D01 采购角色",
              publishStatus: "PUBLISHED",
              publishedReleaseVersion: "c01-release-active",
            })}
          />
        </MemoryRouter>,
      ),
    );
    expect(screen.getByTestId("workbench-publish-status")).toHaveTextContent("已发布");
    expect(screen.getByTestId("workbench-responsible-department")).toHaveTextContent(
      "责任部门：D01 采购部",
    );
    expect(screen.getByTestId("workbench-responsible-user")).toHaveTextContent(
      "责任人：D01 采购角色",
    );
    unmount();

    render(
      withProviders(
        <MemoryRouter>
          <WorkbenchIdentity
            workbench={workbench}
            t={t as never}
            onOpenWizard={() => undefined}
            summary={baseRow({
              code: "C01DEPT",
              responsibleDepartmentName: "D01 法务部",
              publishStatus: null,
            })}
          />
        </MemoryRouter>,
      ),
    );
    expect(screen.getByTestId("workbench-publish-status")).toHaveTextContent("待维护");
    expect(screen.getByTestId("workbench-responsible-department")).toHaveTextContent(
      "责任部门：D01 法务部",
    );
    expect(screen.getByTestId("workbench-responsible-user")).toHaveTextContent(
      "责任人：待维护",
    );
  });
});

describe("C01 · 双语键集与兜底（新文案未入字典前不出现裸 key）", () => {
  function leafKeys(value: unknown, prefix = ""): string[] {
    if (typeof value !== "object" || value === null) return [prefix];
    return Object.entries(value as Record<string, unknown>).flatMap(([key, child]) =>
      leafKeys(child, prefix ? `${prefix}.${key}` : key),
    );
  }

  it("zh-CN 与 en-US 既有 businessObject 键集仍一致（本包未改 i18n 文件）", () => {
    expect(leafKeys(zhCN.businessObject).sort()).toEqual(
      leafKeys(enUS.businessObject).sort(),
    );
  });

  it("分组控件与列提示在两种语言下都不出现裸 key", async () => {
    await i18n.changeLanguage("en-US");
    try {
      renderPage({ entry: "/business-objects?perspective=business&view=list" });
      await screen.findByText("供应商");
      const headers = Array.from(document.querySelectorAll("thead th")).map(
        (th) => th.textContent ?? "",
      );
      expect(headers.join("|")).not.toContain("businessObject.");
      expect(headers.join("|")).toContain("Responsibility");
      expect(headers.join("|")).toContain("Status");
    } finally {
      await i18n.changeLanguage("zh-CN");
    }
  });
});
