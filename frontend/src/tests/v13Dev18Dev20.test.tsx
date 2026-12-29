/**
 * V1.3 NAV 视觉收口 · DEV-18（只读写面暴露）/ DEV-20（列表视图技术字段泄漏）。
 *
 * 口径：
 * - DEV-18：只读身份（角色不含 admin）下 **不得出现任何写入口**
 *   （「新建」下拉 / 建模向导 / 行内编辑 / 行内删除），
 *   且 **必须保留** 「业务视角只读说明」提示条；
 * - DEV-20：业务视角的列表视图 **不展示技术字段**（对象代码 / 域码），
 *   技术视角 **仍然展示**（技术视角不收窄）。
 *
 * 依据：`docs/nav/evidence/UI-V15-A-before.md` §5.7 第 53 / 55 行；
 *       `docs/nav/contract.md` §11（写面 = admin 口径）；UI-V08 §3.2。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";

import { i18n } from "../i18n";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import { DataPerspectiveProvider } from "../pages/data-perspective/DataPerspectiveContext";

const { listClassesMock } = vi.hoisted(() => ({ listClassesMock: vi.fn() }));
vi.mock("../api/businessObject", () => ({
  listBusinessObjects: vi.fn().mockResolvedValue([]),
  createBusinessObject: vi.fn().mockResolvedValue({}),
  updateBusinessObject: vi.fn().mockResolvedValue({}),
  deleteBusinessObject: vi.fn(),
}));
vi.mock("../api/dataDomain", () => ({
  listDataDomains: vi.fn().mockResolvedValue([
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
  ]),
}));
vi.mock("../api/ontology", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/ontology")>();
  return { ...actual, listClasses: listClassesMock };
});

import BusinessObjectPage from "../pages/BusinessObjectPage";

const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "v13-admin",
  displayName: "admin",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["user", "admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

const VIEWER_USER: AuthMeRead = {
  ...ADMIN_USER,
  id: 8,
  username: "v13viewer",
  roles: ["v13_viewer"],
};

const ROW = {
  code: "SUPPLIER",
  name: "供应商",
  graphLabel: "Supplier",
  headerClassId: 11,
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: ["QUALITY"],
  description: "供应商主数据",
  createdTime: "2026-09-04T00:00:00Z",
  updatedTime: "2026-09-04T00:00:00Z",
};

/** 按视角渲染业务对象页（列表视图）。 */
function renderPage(perspective: "business" | "technical"): void {
  const query = perspective === "technical" ? "?view=list&perspective=technical" : "?view=list";
  render(
    <MemoryRouter initialEntries={[`/business-objects${query}`]}>
      <ConfigProvider locale={zhCN}>
        <I18nextProvider i18n={i18n}>
          <DataPerspectiveProvider perspectives={["business", "technical"]}>
            <BusinessObjectPage />
          </DataPerspectiveProvider>
        </I18nextProvider>
      </ConfigProvider>
    </MemoryRouter>,
  );
}

/** 读取列表视图的真实表头文本。 */
function readHeaders(): string[] {
  return Array.from(document.querySelectorAll(".ant-table-thead th")).map(
    (th) => (th.textContent ?? "").replace(/\s+/g, " ").trim(),
  );
}

describe("DEV-18 · 只读身份不得露出写入口", () => {
  beforeEach(async () => {
    useAuthStore.setState({ token: "test-jwt", user: VIEWER_USER });
    listClassesMock.mockReset();
    listClassesMock.mockResolvedValue([]);
    const { listBusinessObjects } = await import("../api/businessObject");
    vi.mocked(listBusinessObjects).mockReset();
    vi.mocked(listBusinessObjects).mockResolvedValue([ROW]);
  });

  it("只读身份下没有「新建」下拉，也没有建模向导入口", async () => {
    renderPage("business");
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    expect(screen.queryByTestId("bizobj-new-menu")).toBeNull();
    expect(screen.queryByTestId("bizobj-modeling-button")).toBeNull();
  });

  it("只读身份下没有行内编辑 / 删除按钮", async () => {
    renderPage("business");
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    expect(screen.queryByRole("button", { name: /编\s*辑/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /删\s*除/ })).toBeNull();
  });

  it("只读身份下保留「业务视角只读说明」提示条", async () => {
    renderPage("business");
    await waitFor(() =>
      expect(screen.getByTestId("nav05-business-object-readonly")).toBeInTheDocument(),
    );
  });
});

describe("DEV-20 · 列表视图按视角分离业务 / 技术字段", () => {
  beforeEach(async () => {
    useAuthStore.setState({ token: "test-jwt", user: ADMIN_USER });
    listClassesMock.mockReset();
    listClassesMock.mockResolvedValue([]);
    const { listBusinessObjects } = await import("../api/businessObject");
    vi.mocked(listBusinessObjects).mockReset();
    vi.mocked(listBusinessObjects).mockResolvedValue([ROW]);
  });

  it("业务视角：列表不出现「代码」列（对象代码等技术字段）", async () => {
    renderPage("business");
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    const headers = readHeaders();
    expect(headers.length).toBeGreaterThan(0);
    expect(headers.some((text) => text.startsWith("代码"))).toBe(false);
    // 业务字段仍在
    expect(headers.some((text) => text.startsWith("名称"))).toBe(true);
  });

  it("业务视角：详情入口由「名称」承担（链接可点进详情）", async () => {
    renderPage("business");
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    const link = screen.getByTestId("ont01-link-SUPPLIER");
    expect(link).toHaveTextContent("供应商");
    expect(link).not.toHaveTextContent("SUPPLIER");
  });

  it("业务视角：数据域只给中文名，不展示域码", async () => {
    renderPage("business");
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    const row = screen.getByText("供应商").closest("tr") as HTMLElement;
    expect(within(row).getByText("采购域")).toBeInTheDocument();
    expect(within(row).queryByText("PROCUREMENT")).toBeNull();
  });

  it("技术视角：仍然展示「代码」列（技术字段不收窄）", async () => {
    renderPage("technical");
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    const headers = readHeaders();
    expect(headers.some((text) => text.startsWith("代码"))).toBe(true);
  });

  it("技术视角：数据域保留域码（可反查接口）", async () => {
    renderPage("technical");
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    const row = screen.getByText("供应商").closest("tr") as HTMLElement;
    expect(within(row).getByText("采购域")).toBeInTheDocument();
    expect(within(row).getByText("PROCUREMENT")).toBeInTheDocument();
  });
});
