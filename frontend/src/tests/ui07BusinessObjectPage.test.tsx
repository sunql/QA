/** UI-V07 · V31 业务对象页「样板搜索与操作栏」（页面级）。
 *
 * 验收口径（任务书 UI-V07 §5）：
 * - 1440 下标题与搜索共两行；
 * - 零结果 / 无写权限两种情形；
 * - 保留代码与名称检索、重置（换筛选 ⇒ 回第 1 页）与分页语义。
 *
 * 组件级（单行结构 / 四种权限情形 / 窄屏面板）见 ui07BusinessObjectToolbar.test.tsx。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, useLocation } from "react-router-dom";

import { i18n, zhCN as zhDict } from "../i18n";
import { VIEWPORT_QUERIES } from "../hooks/useResponsiveLayout";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";

const api = vi.hoisted(() => ({
  listBusinessObjects: vi.fn(),
  getBusinessObject: vi.fn(),
  createBusinessObject: vi.fn(),
  updateBusinessObject: vi.fn(),
  deleteBusinessObject: vi.fn(),
  listDataDomains: vi.fn(),
}));
vi.mock("../api/businessObject", () => api);
vi.mock("../api/dataDomain", () => ({
  listDataDomains: api.listDataDomains,
}));
vi.mock("../api/ontology", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/ontology")>();
  return { ...actual, listClasses: vi.fn().mockResolvedValue([]) };
});

import BusinessObjectPage from "../pages/BusinessObjectPage";

const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "ui07-admin",
  displayName: "UI07 admin",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["user", "admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

const BO_ROW = {
  code: "SUPPLIER",
  name: "供应商",
  graphLabel: "Supplier",
  headerClassId: 11,
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: [],
  description: null,
  createdTime: "2026-09-04T00:00:00Z",
  updatedTime: "2026-09-04T00:00:00Z",
};

const originalMatchMedia = window.matchMedia;

/** 视口档位 → 对应的 media 查询（与 useResponsiveLayout 的命名一致）。 */
const VIEWPORT_QUERIES_BY_CLASS = {
  wide: VIEWPORT_QUERIES.wide,
  medium: VIEWPORT_QUERIES.desktop,
  overlay: VIEWPORT_QUERIES.tablet,
  mobile: VIEWPORT_QUERIES.mobile,
} as const;

/** 让某一档 media 查询命中 ⇒ readViewportClass() 判成该档（其余档位不命中）。 */
function mockViewport(viewport: keyof typeof VIEWPORT_QUERIES_BY_CLASS): void {
  window.matchMedia = ((query: string) => ({
    matches: query === VIEWPORT_QUERIES_BY_CLASS[viewport],
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

function withProviders(children: React.ReactNode) {
  return (
    <ConfigProvider locale={zhCNLocale}>
      <I18nextProvider i18n={i18n}>{children}</I18nextProvider>
    </ConfigProvider>
  );
}

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="ui07-location">{location.search}</span>;
}

function renderPage(options: { entry?: string; user?: AuthMeRead } = {}) {
  // ⚠️ 必须在 render 之前写入身份：render 之后 setState 不会触发重渲染
  //    （页面初次渲染已用旧身份算过权限 ⇒ 入口显隐会停在旧值）。
  useAuthStore.setState({
    token: "test-jwt",
    user: options.user ?? ADMIN_USER,
  });
  return render(
    <MemoryRouter initialEntries={[options.entry ?? "/business-objects"]}>
      {withProviders(
        <>
          <BusinessObjectPage />
          <LocationProbe />
        </>,
      )}
    </MemoryRouter>,
  );
}

/** 打开某个下拉并返回**含指定文案**的那个面板（避免拿到页面上别的开着的下拉）。 */
async function openDropdownWith(label: string): Promise<HTMLElement> {
  return await waitFor(() => {
    const panels = Array.from(
      document.querySelectorAll(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden)",
      ),
    ) as HTMLElement[];
    const hit = panels.find((panel) => panel.textContent?.includes(label));
    if (!hit) throw new Error(`下拉未打开或未含「${label}」`);
    return hit;
  });
}

describe("UI-V07 · 页面级（两行结构与结果情形）", () => {
  beforeEach(() => {
    mockViewport("wide");
    api.listBusinessObjects.mockReset();
    api.getBusinessObject.mockReset();
    api.listDataDomains.mockReset();
    api.listDataDomains.mockResolvedValue([
      {
        code: "PROCUREMENT_DOMAIN",
        name: "采购域",
        primaryOrgId: null,
        primaryOrgName: null,
        description: null,
        enabled: true,
        createdTime: "2026-09-04T00:00:00Z",
        updatedTime: "2026-09-04T00:00:00Z",
      },
    ]);
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it("1440：标题与操作一行、搜索一行（页头共两行）", async () => {
    api.listBusinessObjects.mockResolvedValue([BO_ROW]);
    renderPage();
    await screen.findByText("供应商");
    const header = screen.getByTestId("page-header");
    // 页头只有两行：标题行（含操作）+ 搜索行
    expect(header.children).toHaveLength(2);
    // 操作与标题同排
    expect(
      within(header.children[0] as HTMLElement).getByTestId("bizobj-new-menu"),
    ).toBeInTheDocument();
    // 搜索行只有一行
    expect(screen.getByTestId("bizobj-toolbar-row").children).toHaveLength(2);
  });

  it("零结果：显示真实空态与零计数（不是假零）", async () => {
    api.listBusinessObjects.mockResolvedValue([]);
    renderPage();
    expect(
      await screen.findByText(zhDict.businessObject.filters.empty),
    ).toBeVisible();
    expect(screen.getByTestId("ont01-total")).toHaveTextContent(
      zhDict.businessObject.filters.total.replace("{count}", "0"),
    );
  });

  it("无写权限：「新建」与建模入口都不出现（只读提示仍在）", async () => {
    api.listBusinessObjects.mockResolvedValue([BO_ROW]);
    renderPage({ user: { ...ADMIN_USER, roles: ["user"] } });
    await screen.findByText("供应商");
    expect(screen.queryByTestId("bizobj-new-menu")).toBeNull();
    // DEV-18：建模向导的落库动作全是 admin-only 写面（ontology.py requireAdmin
    // + business_object.py requireMaintenanceGrant）⇒ 与「新建」同一条闸门收口。
    expect(screen.queryByTestId("bizobj-modeling-button")).toBeNull();
    // 搜索与筛选仍可用
    expect(screen.getByTestId("bizobj-search")).toBeInTheDocument();
    expect(screen.getByTestId("bizobj-domain-select")).toBeInTheDocument();
  });

  it("检索保留代码与名称两条路径（不区分大小写）", async () => {
    api.listBusinessObjects.mockResolvedValue([BO_ROW]);
    renderPage();
    await screen.findByText("供应商");
    const input = screen.getByTestId("bizobj-search");

    fireEvent.change(input, { target: { value: "supplier" } });
    await waitFor(() => expect(screen.queryByText("供应商")).not.toBeNull(), {
      timeout: 3000,
    });

    fireEvent.change(input, { target: { value: "供应商" } });
    await waitFor(() => expect(screen.queryByText("供应商")).not.toBeNull(), {
      timeout: 3000,
    });

    fireEvent.change(input, { target: { value: "查无此对象" } });
    await waitFor(
      () =>
        expect(
          screen.queryByText(zhDict.businessObject.filters.empty),
        ).not.toBeNull(),
      { timeout: 3000 },
    );
  });

  it("换筛选 ⇒ 回第 1 页（重置与分页语义不变）", async () => {
    api.listBusinessObjects.mockResolvedValue([BO_ROW]);
    renderPage({ entry: "/business-objects?page=3" });
    await screen.findByText("供应商");
    expect(screen.getByTestId("ui07-location")).toHaveTextContent("page=3");

    const holder = screen.getByTestId("bizobj-domain-select");
    fireEvent.mouseDown(holder.querySelector(".ant-select-selector") as HTMLElement);
    const listbox = await openDropdownWith("采购域");
    fireEvent.click(within(listbox).getByText("采购域"));
    await waitFor(() =>
      expect(screen.getByTestId("ui07-location")).toHaveTextContent(
        "domain=PROCUREMENT_DOMAIN",
      ),
    );
    // 旧页码被重置（page=1 是默认值 ⇒ 不写进 URL）
    expect(screen.getByTestId("ui07-location")).not.toHaveTextContent("page=3");
  });

  it("全部域可清空：清空后 URL 去掉 domain 筛选并回落全部域", async () => {
    api.listBusinessObjects.mockResolvedValue([BO_ROW]);
    renderPage({ entry: "/business-objects?domain=PROCUREMENT_DOMAIN" });
    // ⚠️ 带 domain 参数进入 ⇒ 供应商被域筛选挡住，先等工具条出现而不是等行出现
    await screen.findByTestId("bizobj-toolbar-row");
    expect(screen.getByTestId("ui07-location")).toHaveTextContent(
      "domain=PROCUREMENT_DOMAIN",
    );

    const holder = screen.getByTestId("bizobj-domain-select");
    const clear = holder.querySelector(".ant-select-clear") as HTMLElement;
    expect(clear).not.toBeNull();
    fireEvent.mouseDown(clear);
    await waitFor(() =>
      expect(screen.getByTestId("ui07-location")).not.toHaveTextContent("domain="),
    );
    // 回落全部域 ⇒ 结果集不再按域收窄
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());
  });
});
