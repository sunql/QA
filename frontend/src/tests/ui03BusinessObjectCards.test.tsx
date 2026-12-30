/** UI-03 · 业务对象卡片（V31）视觉与交互验收。
 *
 * 覆盖任务书 §3 / §5：
 * - 原型顺序：统一线性对象图标 → 名称 → 业务域 → 真实状态 → 责任信息（一行/待维护）；
 * - 责任有值展示真值、缺失显示待维护；`enabled` 不得被解释为已发布；
 * - 长名称/长编码/长描述/完整关联域可经 tooltip（可聚焦）查看，CSS 防撑宽；
 * - 去装饰色条与悬浮位移；白底、1px #DFE6EF 边框、8–10px 圆角、12–16px 间隔；
 * - 保留键盘焦点与触屏操作；操作按钮（点击与键盘）不触发卡片跳转；
 * - URL 显式 view 优先、个人偏好（按身份 + 视角隔离）、业务首次卡片、技术默认列表；
 * - 列表视图与已有筛选不取消。
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import { enUS, i18n, zhCN } from "../i18n";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import type { BusinessObject } from "../types/businessObject";
import { DataPerspectiveProvider } from "../pages/data-perspective/DataPerspectiveContext";
import {
  PENDING_MAINTENANCE_OBJECT_SAMPLE,
  PUBLISHED_OBJECT_SAMPLE,
} from "./fixtures/ui02BusinessObjectSamples";

const api = vi.hoisted(() => ({
  listBusinessObjects: vi.fn(),
  getBusinessObject: vi.fn(),
  createBusinessObject: vi.fn(),
  updateBusinessObject: vi.fn(),
  deleteBusinessObject: vi.fn(),
}));
vi.mock("../api/businessObject", () => api);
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
    {
      code: "LOGISTICS",
      name: "物流域",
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
  return { ...actual, listClasses: vi.fn().mockResolvedValue([]) };
});

import BusinessObjectPage from "../pages/BusinessObjectPage";
import { readBusinessObjectCardMeta } from "../pages/business-object/businessObjectCardMeta";
import {
  BUSINESS_OBJECT_VIEW_STORAGE_KEY,
  readBusinessObjectViewPreference,
  saveBusinessObjectViewPreference,
} from "../pages/business-object/businessObjectViewPreference";

const ADMIN_USER: AuthMeRead = {
  id: 31,
  username: "ui03-admin",
  displayName: "UI03 admin",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["user", "admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

function renderPage(options: {
  entry?: string;
  perspectives?: ("business" | "technical")[];
} = {}) {
  const entry = options.entry ?? "/business-objects";
  const perspectives = options.perspectives ?? ["business"];
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <ConfigProvider locale={zhCNLocale}>
        <I18nextProvider i18n={i18n}>
          <DataPerspectiveProvider perspectives={perspectives}>
            <BusinessObjectPage />
          </DataPerspectiveProvider>
        </I18nextProvider>
      </ConfigProvider>
    </MemoryRouter>,
  );
}

function expectBefore(first: HTMLElement, second: HTMLElement): void {
  expect(
    first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
}

function readSource(relativePath: string): string {
  return readFileSync(resolve(__dirname, "..", relativePath), "utf8");
}

const RICH_ROW: BusinessObject = {
  ...PUBLISHED_OBJECT_SAMPLE,
  code: "SUPPLIER",
  name: "供应商",
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: ["FINANCE", "LOGISTICS"],
  responsibleDepartmentName: "采购部",
  responsibleUserName: "采购员张三",
  publishStatus: "PUBLISHED",
} as BusinessObject;

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  useAuthStore.setState({ token: "test-jwt", user: ADMIN_USER });
  api.listBusinessObjects.mockReset();
  api.listBusinessObjects.mockResolvedValue([RICH_ROW]);
  api.getBusinessObject.mockReset();
  api.getBusinessObject.mockResolvedValue(RICH_ROW);
  api.deleteBusinessObject.mockReset();
});

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe("UI-03 · 业务对象卡片（原型顺序与信息层级）", () => {
  it("顺序：统一线性对象图标 → 名称 → 业务域 → 真实状态 → 责任信息（有值一行）", async () => {
    renderPage();
    const card = await screen.findByTestId("ont01-card-item-SUPPLIER");
    const icon = within(card).getByTestId("ont01-card-icon-SUPPLIER");
    const link = within(card).getByTestId("ont01-link-SUPPLIER");
    const domain = within(card).getByTestId("ont01-card-domain-SUPPLIER");
    const status = within(card).getByTestId("ont01-card-status-SUPPLIER");
    const responsibility = within(card).getByTestId(
      "ont01-card-responsibility-SUPPLIER",
    );

    expect(icon.querySelector(".anticon")).not.toBeNull();
    expect(icon).toHaveAttribute("aria-hidden", "true");
    expect(link).toHaveTextContent("供应商");
    // C01：业务视角卡片不展示对象码 / 域码（放详情技术区）；技术视角保留（见 c01 测试）
    expect(link).not.toHaveTextContent("SUPPLIER");

    expectBefore(icon, link);
    expectBefore(link, domain);
    expectBefore(domain, status);
    expectBefore(status, responsibility);

    expect(domain).toHaveTextContent("采购域");
    expect(domain).not.toHaveTextContent("PROCUREMENT");
    expect(status).toHaveTextContent("已发布");
    expect(status).not.toHaveTextContent("PUBLISHED");
    expect(responsibility).toHaveTextContent("采购部");
    expect(responsibility).toHaveTextContent("采购员张三");
    expect(responsibility).toHaveTextContent(zhCN.nav05.objectCard.responsibility);
    expect(responsibility).toHaveTextContent(
      zhCN.nav05.objectCard.responsibleDepartment,
    );
  });

  it("责任/状态缺失显示待维护；enabled=true 不得解释为已发布", async () => {
    const enabledOnly = {
      ...PENDING_MAINTENANCE_OBJECT_SAMPLE,
      code: "ENABLED_ONLY",
      name: "仅有启用标记",
      enabled: true,
    } as unknown as BusinessObject;
    api.listBusinessObjects.mockResolvedValue([enabledOnly]);
    renderPage();

    const card = await screen.findByTestId("ont01-card-item-ENABLED_ONLY");
    const status = within(card).getByTestId("ont01-card-status-ENABLED_ONLY");
    const responsibility = within(card).getByTestId(
      "ont01-card-responsibility-ENABLED_ONLY",
    );
    expect(status).toHaveTextContent(zhCN.nav05.objectCard.pending);
    expect(status).not.toHaveTextContent("已发布");
    expect(responsibility).toHaveTextContent(zhCN.nav05.objectCard.pending);
    expect(readBusinessObjectCardMeta(enabledOnly)).toEqual({
      department: null,
      user: null,
      status: null,
      releaseVersion: null,
    });
  });

  it("未知状态值回退原文（不显示 undefined）", async () => {
    api.listBusinessObjects.mockResolvedValue([
      { ...RICH_ROW, publishStatus: "CUSTOM_STATE" } as BusinessObject,
    ]);
    renderPage();
    const status = await screen.findByTestId("ont01-card-status-SUPPLIER");
    expect(status).toHaveTextContent("CUSTOM_STATE");
    expect(status).not.toHaveTextContent("undefined");
  });

  it("超长名称/编码/描述/关联域：完整值可通过 tooltip（可聚焦）查看", async () => {
    const longName = "超长业务对象名称".repeat(12);
    const longCode = `VERY_LONG_CODE_${"X".repeat(80)}`;
    const longDescription = "超长描述内容".repeat(30);
    api.listBusinessObjects.mockResolvedValue([
      {
        ...RICH_ROW,
        code: longCode,
        name: longName,
        description: longDescription,
      } as BusinessObject,
    ]);
    renderPage();
    const card = await screen.findByTestId(`ont01-card-item-${longCode}`);
    const link = within(card).getByTestId(`ont01-link-${longCode}`);
    expect(link).toHaveAttribute("title");
    expect(link.getAttribute("title")).toContain(longName);
    // 业务视角不展示对象码（长编码不越界；完整值仍由技术视角/详情承担）
    expect(link).not.toHaveTextContent(longCode);

    fireEvent.mouseEnter(link);
    const tooltip = await screen.findByRole("tooltip");
    expect(tooltip).toHaveTextContent(longName);

    const description = within(card).getByTestId(
      `ont01-card-description-${longCode}`,
    );
    expect(description).toHaveTextContent(longDescription);
    expect(description).toHaveAttribute("tabindex", "0");

    const domains = within(card).getByTestId(`ont01-card-attached-${longCode}`);
    expect(domains).toHaveAttribute("tabindex", "0");
    expect(domains).toHaveTextContent("财务域");
    expect(domains).toHaveTextContent("物流域");
  });

  it("操作按钮（点击与键盘 Enter）不触发卡片跳转", async () => {
    const user = userEvent.setup();
    renderPage();
    const edit = await screen.findByTestId("ont01-card-edit-SUPPLIER");
    await user.click(edit);
    expect(await screen.findByText("编辑业务对象")).toBeInTheDocument();
    expect(sessionStorage.getItem("ont01:focusCode")).toBeNull();
  });

  it("操作按钮键盘 Enter 同样不触发卡片跳转", async () => {
    const user = userEvent.setup();
    renderPage();
    const edit = await screen.findByTestId("ont01-card-edit-SUPPLIER");
    edit.focus();
    await user.keyboard("{Enter}");
    await waitFor(() =>
      expect(document.querySelector(".ant-modal-content")).not.toBeNull(),
    );
    expect(sessionStorage.getItem("ont01:focusCode")).toBeNull();
  });

  it("卡片可键盘聚焦，Enter 进入详情；角色与焦点态保留", async () => {
    renderPage();
    const card = await screen.findByTestId("ont01-card-item-SUPPLIER");
    expect(card).toHaveAttribute("role", "link");
    expect(card).toHaveAttribute("tabindex", "0");
    card.focus();
    expect(card).toHaveFocus();
    fireEvent.keyDown(card, { key: "Enter" });
    await waitFor(() =>
      expect(sessionStorage.getItem("ont01:focusCode")).toBe("SUPPLIER"),
    );
  });
});

describe("UI-03 · 卡片样式守卫（无装饰色条/无悬浮位移/统一外观）", () => {
  const gridCss = readSource(
    "pages/business-object/BusinessObjectCardGrid.module.css",
  );
  const surfaceCss = readSource("components/common/CardSurface.module.css");

  it("去装饰色条与明显悬浮位移（无 domainBar、无 transform/translateY）", () => {
    expect(gridCss).not.toContain("domainBar");
    expect(gridCss).not.toMatch(/translateY/);
    expect(gridCss).not.toMatch(/transform\s*:/);
  });

  it("共享卡片外观：白底、1px #DFE6EF 边框、8–10px 圆角", () => {
    expect(surfaceCss).toMatch(/background:\s*var\(--color-bg-container/);
    expect(surfaceCss).toMatch(/1px solid var\(--nav-divider,\s*#DFE6EF\)/i);
    expect(surfaceCss).toMatch(/border-radius:\s*(8|9|10)px/);
  });

  it("自适应网格：12–16px 间隔、minmax 自适应列、卡片与子项防撑宽", () => {
    expect(gridCss).toMatch(/grid-template-columns:\s*repeat\(auto-(fill|fit),\s*minmax\(/);
    expect(gridCss).toMatch(/gap:\s*1[2-6]px/);
    expect(gridCss).toMatch(/min-width:\s*0/);
    expect(gridCss).toMatch(/overflow:\s*hidden/);
    expect(gridCss).toMatch(/text-overflow:\s*ellipsis/);
  });

  it("卡片正文 14px / 辅助 13px 走样板作用域变量（全局默认保持原值）", () => {
    // 正文：业务域中文名
    expect(gridCss).toMatch(
      /\.domain\s*\{[^}]*font-size:\s*var\(--card-body-font-size,\s*13px\)/,
    );
    // 辅助：对象编码 / 域码 / 责任人 / 描述 / 提示
    for (const selector of [
      "\\.code",
      "\\.domainCode",
      "\\.responsibility",
      "\\.description",
      "\\.tagHint",
    ]) {
      expect(gridCss).toMatch(
        new RegExp(
          `${selector}\\s*\\{[^}]*font-size:\\s*var\\(--card-aux-font-size,\\s*12px\\)`,
        ),
      );
    }
  });

  it("保留键盘焦点样式与触屏操作区常显", () => {
    expect(gridCss).toMatch(/:focus-visible/);
    expect(gridCss).toMatch(/@media\s*\(hover:\s*none\)/);
  });
});

describe("UI-03 · view 展示：URL 显式 > 个人偏好 > 视角默认", () => {
  it("业务首次进入无偏好默认卡片；技术视角默认列表（不受业务默认影响）", async () => {
    const first = renderPage({ perspectives: ["business"] });
    expect(await screen.findByTestId("ont01-card-item-SUPPLIER")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
    first.unmount();

    renderPage({ perspectives: ["technical"] });
    expect(await screen.findByRole("table")).toBeInTheDocument();
    expect(screen.queryByTestId("ont01-card-item-SUPPLIER")).toBeNull();
  });

  it("HTTP 显式 view 优先于个人偏好；切换保存个人偏好并继续保留筛选", async () => {
    const first = renderPage({
      entry: "/business-objects",
      perspectives: ["business"],
    });
    await screen.findByTestId("ont01-card-item-SUPPLIER");
    // 已有筛选入口不被取消
    expect(
      screen.getByPlaceholderText(zhCN.businessObject.filters.searchPlaceholder),
    ).toBeInTheDocument();

    // 点击「列表」切换并保存个人偏好
    fireEvent.click(screen.getByText(zhCN.businessObject.view.list));
    expect(await screen.findByRole("table")).toBeInTheDocument();
    expect(
      readBusinessObjectViewPreference(ADMIN_USER.id, "business"),
    ).toBe("list");
    const raw = localStorage.getItem(BUSINESS_OBJECT_VIEW_STORAGE_KEY);
    expect(raw).toContain("list");
    expect(
      screen.getByPlaceholderText(zhCN.businessObject.filters.searchPlaceholder),
    ).toBeInTheDocument();
    first.unmount();

    // 再次进入业务视角（URL 无 view）⇒ 采用个人偏好列表
    const second = renderPage({
      entry: "/business-objects",
      perspectives: ["business"],
    });
    expect(await screen.findByRole("table")).toBeInTheDocument();
    second.unmount();

    // URL 显式 view=card 覆盖偏好 list
    renderPage({
      entry: "/business-objects?view=card",
      perspectives: ["business"],
    });
    expect(await screen.findByTestId("ont01-card-item-SUPPLIER")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("个人偏好按身份与视角隔离：技术视角不被业务偏好影响", async () => {
    saveBusinessObjectViewPreference(ADMIN_USER.id, "business", "card");
    saveBusinessObjectViewPreference(ADMIN_USER.id, "technical", "list");
    expect(readBusinessObjectViewPreference(ADMIN_USER.id, "business")).toBe("card");
    expect(readBusinessObjectViewPreference(ADMIN_USER.id, "technical")).toBe("list");

    // 另一个用户没有偏好
    expect(readBusinessObjectViewPreference(999, "business")).toBeNull();

    const business = renderPage({
      entry: "/business-objects",
      perspectives: ["business"],
    });
    expect(await screen.findByTestId("ont01-card-item-SUPPLIER")).toBeInTheDocument();
    business.unmount();

    renderPage({ entry: "/business-objects", perspectives: ["technical"] });
    expect(await screen.findByRole("table")).toBeInTheDocument();
  });

  it("偏好模块：损坏 JSON 与写入失败不抛错（返回 null/忽略）", () => {
    localStorage.setItem(BUSINESS_OBJECT_VIEW_STORAGE_KEY, "{bad json");
    expect(readBusinessObjectViewPreference(ADMIN_USER.id, "business")).toBeNull();
    expect(readBusinessObjectViewPreference(null, "business")).toBeNull();

    const setItem = vi
      .spyOn(Storage.prototype, "setItem")
      .mockImplementation(() => {
        throw new Error("quota exceeded");
      });
    expect(() =>
      saveBusinessObjectViewPreference(ADMIN_USER.id, "business", "card"),
    ).not.toThrow();
    setItem.mockRestore();
  });
});

describe("UI-03 · 双语键集", () => {
  function leafKeys(value: unknown, prefix = ""): string[] {
    if (typeof value !== "object" || value === null) return [prefix];
    return Object.entries(value as Record<string, unknown>).flatMap(([key, child]) =>
      leafKeys(child, prefix ? `${prefix}.${key}` : key),
    );
  }

  it("ui03 命名空间在 zh-CN 与 en-US 键集一致", () => {
    const zh = leafKeys((zhCN as unknown as Record<string, unknown>).ui03).sort();
    const en = leafKeys((enUS as unknown as Record<string, unknown>).ui03).sort();
    expect(zh.length).toBeGreaterThan(0);
    expect(zh).toEqual(en);
  });
});
