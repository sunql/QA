/** UI-V07 · V31 业务对象页「样板搜索与操作栏」。
 *
 * 验收口径（任务书 UI-V07 §5）：
 * - 1440 下标题与搜索共两行；20 个域不增加行数；
 * - 分别测：仅新建（无建模权）、仅建模、无写权限、零结果；
 * - 390 下无裁切（窄屏收进筛选面板）。
 *
 * 另外回归：代码与名称检索、重置（换筛选 ⇒ 回第 1 页）、分页语义。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, useLocation } from "react-router-dom";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { i18n, zhCN as zhDict } from "../i18n";
import { VIEWPORT_QUERIES } from "../hooks/useResponsiveLayout";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import type { DataDomain } from "../types/dataDomain";
import BusinessObjectToolbar, {
  buildDomainOptions,
  matchesDomain,
} from "../pages/business-object/BusinessObjectToolbar";
import BusinessObjectToolbarActions from "../pages/business-object/BusinessObjectToolbarActions";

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

function makeDomains(count: number): DataDomain[] {
  return Array.from({ length: count }, (_, index) => ({
    code: `DOMAIN_${index + 1}`,
    name: `数据域${index + 1}`,
    primaryOrgId: null,
    primaryOrgName: null,
    description: null,
    enabled: true,
    createdTime: "2026-09-04T00:00:00Z",
    updatedTime: "2026-09-04T00:00:00Z",
  }));
}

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

interface ToolbarRenderOptions {
  domains?: DataDomain[];
  domain?: string;
  status?: string;
  view?: "list" | "card";
  total?: number;
  showTotal?: boolean;
  onDomainChange?: (domain: string) => void;
  onStatusChange?: (status: string) => void;
  onViewChange?: (view: "list" | "card") => void;
  onSearchChange?: (value: string) => void;
}

function renderToolbar(options: ToolbarRenderOptions = {}) {
  const onDomainChange = vi.fn(options.onDomainChange ?? (() => undefined));
  const onStatusChange = vi.fn(options.onStatusChange ?? (() => undefined));
  const onViewChange = vi.fn(options.onViewChange ?? (() => undefined));
  const onSearchChange = vi.fn(options.onSearchChange ?? (() => undefined));
  const view = options.view ?? "card";
  const result = render(
    withProviders(
      <BusinessObjectToolbar
        domains={options.domains ?? []}
        view={view}
        domain={options.domain ?? ""}
        status={options.status ?? "all"}
        searchInput=""
        total={options.total ?? 0}
        showTotal={options.showTotal ?? true}
        onViewChange={onViewChange}
        onDomainChange={onDomainChange}
        onStatusChange={onStatusChange}
        onSearchChange={onSearchChange}
      />,
    ),
  );
  return { ...result, onDomainChange, onStatusChange, onViewChange, onSearchChange };
}

function renderActions(
  options: { canMaintain: boolean; canModel?: boolean },
) {
  const onCreate = vi.fn();
  const onOpenModeling = vi.fn();
  const result = render(
    withProviders(
      <BusinessObjectToolbarActions
        canMaintain={options.canMaintain}
        canModel={options.canModel}
        onCreate={onCreate}
        onOpenModeling={onOpenModeling}
      />,
    ),
  );
  return { ...result, onCreate, onOpenModeling };
}

/** 打开「新建」下拉并返回菜单。 */
async function openNewMenu(): Promise<HTMLElement> {
  fireEvent.click(screen.getByTestId("bizobj-new-menu"));
  return await screen.findByRole("menu");
}

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="ui07-location">{location.search}</span>;
}

function renderPage(options: { entry?: string; user?: AuthMeRead } = {}) {
  // ⚠️ 必须在 render 之前写入：render 之后 setState 不会触发重渲染（zustand 订阅已建立，
  //    但页面初次渲染已用旧身份算过权限 ⇒ 按钮显隐会停在旧值）。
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

describe("UI-V07 · 搜索与操作栏（宽屏一行）", () => {
  beforeEach(() => {
    mockViewport("wide");
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it("搜索与筛选合并成一行：域选择 + 宽搜索在左，状态 / 视图 / 数量在右", () => {
    renderToolbar({
      domains: makeDomains(3),
      domain: "DOMAIN_2",
      total: 7,
    });
    const row = screen.getByTestId("bizobj-toolbar-row");
    // 一行容器：整行只有一层，不再是三段独立换行的 Space
    expect(row.children).toHaveLength(2);
    // 左区：域选择 + 搜索；右区：状态 + 视图 + 数量
    const [, rightGroup] = Array.from(row.children);
    expect(
      within(row as HTMLElement).getByTestId("bizobj-domain-select"),
    ).toBeInTheDocument();
    expect(
      within(row as HTMLElement).getByTestId("bizobj-search"),
    ).toBeInTheDocument();
    expect(rightGroup.textContent).toContain(
      zhDict.businessObject.filters.total.replace("{count}", "7"),
    );
    // 视图切换（列表 / 卡片）在右区
    expect(within(rightGroup as HTMLElement).getByText("卡片")).toBeInTheDocument();
  });

  it("搜索框不再固定 240px（宽搜索占剩余宽度）", () => {
    renderToolbar();
    const input = screen.getByTestId("bizobj-search");
    expect(input).toBeInTheDocument();
    // 运行期不得有固定宽度内联样式
    expect(input.getAttribute("style") ?? "").not.toContain("240");
    // 源级守卫：样式里搜索槽位必须是弹性宽度，且没有 240px 硬编码
    const css = readFileSync(
      resolve("src/pages/business-object/BusinessObjectToolbar.module.css"),
      "utf8",
    );
    expect(css).toMatch(/\.searchSlot\s*\{[^}]*flex:\s*1 1 auto/);
    expect(css).not.toMatch(/width:\s*240px/);
    // 视觉标准「搜索」行：输入框圆角 8px（沿用全局 --border-radius）
    expect(css).toMatch(/border-radius:\s*var\(--border-radius,\s*8px\)/);
    const source = readFileSync(
      resolve("src/pages/business-object/BusinessObjectToolbar.tsx"),
      "utf8",
    );
    expect(source).not.toMatch(/width:\s*240/);
  });

  it("20 个数据域不铺成一排按钮（下拉可搜索单选），行数不变", async () => {
    const domains = makeDomains(20);
    renderToolbar({ domains });
    const row = screen.getByTestId("bizobj-toolbar-row");
    // 域不再渲染成一排按钮
    expect(within(row).queryAllByRole("button")).toHaveLength(0);
    expect(within(row).getAllByTestId("bizobj-domain-select")).toHaveLength(1);
    // 域选择器是可搜索的（showSearch ⇒ 选择器内有搜索输入框）
    const holder = screen.getByTestId("bizobj-domain-select");
    expect(
      holder.querySelector(".ant-select-selection-search-input"),
    ).not.toBeNull();

    // 候选项：20 个域 + 「全部域」
    const options = buildDomainOptions(
      domains,
      zhDict.businessObject.filters.allDomains,
    );
    expect(options).toHaveLength(21);
    expect(options[0].label).toBe(zhDict.businessObject.filters.allDomains);
    expect(options[20]).toEqual({ value: "DOMAIN_20", label: "数据域20" });

    // 搜索：中文名与原始 code 都可搜
    expect(matchesDomain("数据域7", options[7])).toBe(true);
    expect(matchesDomain("domain_7", options[7])).toBe(true);
    expect(matchesDomain("采购", options[7])).toBe(false);
    expect(matchesDomain("", options[7])).toBe(true);
  });

  it("全部域可清空：清空后回落到全部域", async () => {
    const onDomainChange = vi.fn();
    renderToolbar({ domains: makeDomains(3), domain: "DOMAIN_2", onDomainChange });
    const holder = screen.getByTestId("bizobj-domain-select");
    // 当前选中「数据域2」
    expect(holder.textContent).toContain("数据域2");
    const clear = holder.querySelector(".ant-select-clear") as HTMLElement;
    fireEvent.mouseDown(clear);
    await waitFor(() => expect(onDomainChange).toHaveBeenCalledWith(""));
  });

  it("状态与视图切换仍可改，并回调页面语义", async () => {
    const onStatusChange = vi.fn();
    const onViewChange = vi.fn();
    renderToolbar({ onStatusChange, onViewChange });
    const status = screen.getByTestId("bizobj-status-select");
    fireEvent.mouseDown(status.querySelector(".ant-select-selector") as HTMLElement);
    const listbox = await waitFor(() => {
      const dropdown = document.querySelector(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden)",
      ) as HTMLElement | null;
      if (!dropdown) throw new Error("下拉未打开");
      return dropdown;
    });
    fireEvent.click(
      within(listbox).getByText(zhDict.businessObject.filters.bound),
    );
    expect(onStatusChange).toHaveBeenCalledWith("bound");

    fireEvent.click(screen.getByText("列表"));
    expect(onViewChange).toHaveBeenCalledWith("list");
  });

  it("搜索输入按代码与名称关键字透传（重置/分页语义由页面负责）", () => {
    const onSearchChange = vi.fn();
    renderToolbar({ onSearchChange });
    const input = screen.getByTestId("bizobj-search");
    fireEvent.change(input, { target: { value: "supplier" } });
    expect(onSearchChange).toHaveBeenCalledWith("supplier");
  });
});

describe("UI-V07 · 操作区（新建下拉与建模单独授权）", () => {
  beforeEach(() => {
    mockViewport("wide");
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it("仅新建（无建模权）：下拉里只有「新建业务对象」", async () => {
    renderActions({ canMaintain: true, canModel: false });
    const menu = await openNewMenu();
    expect(
      within(menu).getByRole("menuitem", { name: /新建业务对象/ }),
    ).toBeInTheDocument();
    expect(
      within(menu).queryByRole("menuitem", { name: /建模/ }),
    ).toBeNull();
  });

  it("仅建模（无维护权）：不出现「新建」，只留建模入口", () => {
    renderActions({ canMaintain: false, canModel: true });
    expect(screen.queryByTestId("bizobj-new-menu")).toBeNull();
    const modeling = screen.getByTestId("bizobj-modeling-button");
    expect(modeling).toHaveTextContent(zhDict.objectWorkbench.list.newModeling);
  });

  it("无写权限：既没有「新建」也没有建模入口", () => {
    renderActions({ canMaintain: false, canModel: false });
    expect(screen.queryByTestId("bizobj-new-menu")).toBeNull();
    expect(screen.queryByTestId("bizobj-modeling-button")).toBeNull();
  });

  it("i18n 缺键时按当前语言回落（界面不出现裸 key）", async () => {
    await i18n.changeLanguage("en-US");
    try {
      renderActions({ canMaintain: true, canModel: false });
      const trigger = screen.getByTestId("bizobj-new-menu");
      expect(trigger).toHaveTextContent("Create");
      expect(trigger.textContent).not.toContain("businessObject.newMenu");
    } finally {
      await i18n.changeLanguage("zh-CN");
    }
  });

  it("有维护权时：下拉里同时有新建业务对象与建模向导", async () => {
    const { onCreate, onOpenModeling } = renderActions({
      canMaintain: true,
      canModel: true,
    });
    const menu = await openNewMenu();
    fireEvent.click(
      within(menu).getByRole("menuitem", { name: /新建业务对象/ }),
    );
    expect(onCreate).toHaveBeenCalledTimes(1);

    const menu2 = await openNewMenu();
    fireEvent.click(
      within(menu2).getByRole("menuitem", { name: /建模/ }),
    );
    expect(onOpenModeling).toHaveBeenCalledTimes(1);
  });
});

describe("UI-V07 · 窄屏（390）收进筛选面板", () => {
  beforeEach(() => {
    mockViewport("mobile");
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it("窄屏只留搜索 + 筛选入口，筛选控件收进面板", async () => {
    renderToolbar({ domains: makeDomains(20), total: 3 });
    // 搜索仍在行内（不被压扁）
    expect(screen.getByTestId("bizobj-search")).toBeInTheDocument();
    const trigger = screen.getByTestId("bizobj-filter-trigger");
    expect(trigger).toHaveTextContent(/筛\s*选/);
    // 域 / 状态 / 视图 / 数量都不在行内（避免 390 下裁切）
    expect(screen.queryByTestId("bizobj-domain-select")).toBeNull();
    expect(screen.queryByTestId("bizobj-status-select")).toBeNull();
    expect(screen.queryByTestId("ont01-total")).toBeNull();

    fireEvent.click(trigger);
    const panel = await screen.findByRole("dialog");
    expect(
      within(panel).getByTestId("bizobj-domain-select"),
    ).toBeInTheDocument();
    expect(within(panel).getByTestId("bizobj-status-select")).toBeInTheDocument();
    expect(within(panel).getByText("卡片")).toBeInTheDocument();
    expect(within(panel).getByTestId("ont01-total")).toBeInTheDocument();
  });

  it("1024 档（overlay）同样收进面板：宽筛选行放不下时不硬撑", () => {
    mockViewport("overlay");
    renderToolbar({ domains: makeDomains(20), total: 3 });
    expect(screen.getByTestId("bizobj-filter-trigger")).toBeInTheDocument();
    expect(screen.queryByTestId("bizobj-domain-select")).toBeNull();
    expect(screen.queryByTestId("bizobj-status-select")).toBeNull();
  });
});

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

  it("无写权限：「新建」入口整个不出现（只读提示仍在），建模入口按现有口径保留", async () => {
    api.listBusinessObjects.mockResolvedValue([BO_ROW]);
    renderPage({ user: { ...ADMIN_USER, roles: ["user"] } });
    await screen.findByText("供应商");
    expect(screen.queryByTestId("bizobj-new-menu")).toBeNull();
    // 建模入口沿用改动前的口径（不按维护权隐藏）
    expect(screen.getByTestId("bizobj-modeling-button")).toBeInTheDocument();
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
    const listbox = await waitFor(() => {
      const dropdown = document.querySelector(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden)",
      ) as HTMLElement | null;
      if (!dropdown) throw new Error("下拉未打开");
      return dropdown;
    });
    fireEvent.click(within(listbox).getByText("采购域"));
    await waitFor(() =>
      expect(screen.getByTestId("ui07-location")).toHaveTextContent(
        "domain=PROCUREMENT_DOMAIN",
      ),
    );
    // 旧页码被重置（page=1 是默认值 ⇒ 不写进 URL）
    expect(screen.getByTestId("ui07-location")).not.toHaveTextContent("page=3");
  });
});
