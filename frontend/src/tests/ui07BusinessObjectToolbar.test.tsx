/** UI-V07 · V31 业务对象页「样板搜索与操作栏」（组件级）。
 *
 * 验收口径（任务书 UI-V07 §5）：
 * - 1440 下标题与搜索共两行；20 个域不增加行数；
 * - 分别测：仅新建（无建模权）、仅建模、无写权限；
 * - 390 下无裁切（窄屏收进筛选面板）。
 *
 * 页面级（两行结构 / 零结果 / 检索与分页语义）见 ui07BusinessObjectPage.test.tsx。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { readFileSync } from "node:fs";
import { fileURLToPath, URL as NodeURL } from "node:url";

import { i18n, zhCN as zhDict } from "../i18n";
import { VIEWPORT_QUERIES } from "../hooks/useResponsiveLayout";
import type { DataDomain } from "../types/dataDomain";
import BusinessObjectToolbar, {
  buildDomainOptions,
  matchesDomain,
} from "../pages/business-object/BusinessObjectToolbar";
import BusinessObjectToolbarActions from "../pages/business-object/BusinessObjectToolbarActions";
// ⚠️ 读源码要与运行目录无关：CSS 用 node 的 URL 解析（本仓库 jsdom 环境的全局 URL
//    不支持 file: 基址），TS 源码用 ?raw（CSS 走 ?raw 会被 vitest 的 CSS 处理截走）。
import toolbarSource from "../pages/business-object/BusinessObjectToolbar.tsx?raw";

const toolbarCss = readFileSync(
  fileURLToPath(
    new NodeURL(
      "../pages/business-object/BusinessObjectToolbar.module.css",
      import.meta.url,
    ),
  ),
  "utf8",
);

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
  const result = render(
    withProviders(
      <BusinessObjectToolbar
        domains={options.domains ?? []}
        view={options.view ?? "card"}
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

function renderActions(options: { canMaintain: boolean; canModel?: boolean }) {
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

describe("UI-V07 · 搜索与筛选合并为一行（宽屏）", () => {
  beforeEach(() => {
    mockViewport("wide");
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it("一行容器：域选择 + 宽搜索在左，状态 / 视图 / 数量在右", () => {
    renderToolbar({ domains: makeDomains(3), domain: "DOMAIN_2", total: 7 });
    const row = screen.getByTestId("bizobj-toolbar-row");
    // 一行容器只有左右两区（不再是三段独立换行的 Space）
    expect(row.children).toHaveLength(2);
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

  it("搜索框不再固定 240px（宽搜索占剩余宽度），圆角沿用全局 8px", () => {
    renderToolbar();
    const input = screen.getByTestId("bizobj-search");
    expect(input).toBeInTheDocument();
    // 运行期不得有固定宽度内联样式
    expect(input.getAttribute("style") ?? "").not.toContain("240");
    // 源级守卫：搜索槽位必须弹性宽度；样式与组件源码都不得有 240px 硬编码
    const css = toolbarCss;
    const searchSlot = css.match(/\.searchSlot\s*\{[^}]*\}/)?.[0] ?? "";
    expect(searchSlot).toMatch(/flex:\s*1 1 auto/);
    expect(searchSlot).not.toMatch(/width:\s*240px/);
    expect(css).not.toMatch(/width:\s*240px/);
    // 视觉标准「搜索」行：输入框圆角 8px
    expect(css).toMatch(/border-radius:\s*var\(--border-radius,\s*8px\)/);
    expect(toolbarSource).not.toMatch(/width:\s*240/);
  });

  it("20 个数据域不铺成一排按钮（可搜索单选下拉），行数不变", () => {
    const domains = makeDomains(20);
    renderToolbar({ domains });
    const row = screen.getByTestId("bizobj-toolbar-row");
    // 域不再渲染成一排按钮
    expect(within(row).queryAllByRole("button")).toHaveLength(0);
    const holder = within(row).getByTestId("bizobj-domain-select");
    // 域选择器是可搜索单选（showSearch ⇒ 选择器内有搜索输入框）
    expect(holder.querySelector(".ant-select-selection-search-input")).not.toBeNull();

    // 候选项：20 个域 + 「全部域」
    const options = buildDomainOptions(domains, zhDict.businessObject.filters.allDomains);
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
    const listbox = await openDropdownWith(zhDict.businessObject.filters.bound);
    fireEvent.click(within(listbox).getByText(zhDict.businessObject.filters.bound));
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
    expect(within(menu).queryByRole("menuitem", { name: /建模/ })).toBeNull();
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

  it("有维护权时：下拉里同时有新建业务对象与建模向导", async () => {
    const { onCreate, onOpenModeling } = renderActions({
      canMaintain: true,
      canModel: true,
    });
    const menu = await openNewMenu();
    fireEvent.click(within(menu).getByRole("menuitem", { name: /新建业务对象/ }));
    expect(onCreate).toHaveBeenCalledTimes(1);

    const menu2 = await openNewMenu();
    fireEvent.click(within(menu2).getByRole("menuitem", { name: /建模/ }));
    expect(onOpenModeling).toHaveBeenCalledTimes(1);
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
});

describe("UI-V07 · 窄屏收进筛选面板（390 / 1024 档）", () => {
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it("窄屏只留搜索 + 条数 + 筛选入口，筛选控件收进面板", async () => {
    mockViewport("mobile");
    renderToolbar({ domains: makeDomains(20), total: 3 });
    // 搜索仍在行内（不被压扁）
    expect(screen.getByTestId("bizobj-search")).toBeInTheDocument();
    const trigger = screen.getByTestId("bizobj-filter-trigger");
    expect(trigger).toHaveTextContent(/筛\s*选/);
    // 条数留在行内（不藏进面板）
    expect(screen.getByTestId("ont01-total")).toBeInTheDocument();
    // 域 / 状态 / 视图都不在行内（避免 390 下裁切）
    expect(screen.queryByTestId("bizobj-domain-select")).toBeNull();
    expect(screen.queryByTestId("bizobj-status-select")).toBeNull();

    fireEvent.click(trigger);
    const panel = await screen.findByRole("dialog");
    expect(within(panel).getByTestId("bizobj-domain-select")).toBeInTheDocument();
    expect(within(panel).getByTestId("bizobj-status-select")).toBeInTheDocument();
    expect(within(panel).getByText("卡片")).toBeInTheDocument();
  });

  it("1024 档（overlay）同样收进面板：宽筛选行放不下时不硬撑", () => {
    mockViewport("overlay");
    renderToolbar({ domains: makeDomains(20), total: 3 });
    expect(screen.getByTestId("bizobj-filter-trigger")).toBeInTheDocument();
    expect(screen.queryByTestId("bizobj-domain-select")).toBeNull();
    expect(screen.queryByTestId("bizobj-status-select")).toBeNull();
  });
});
