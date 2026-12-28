/** UI-02 · V31 业务对象页：长篇说明收起与帮助入口。
 *
 * 验收口径（任务书 UI-02 §3/§5）：
 * - 帮助默认关闭：首屏无长篇教程占位，直接出现搜索与至少一条业务对象卡片；
 * - 标题右侧「使用帮助」按需打开 Drawer，沿用原文与四步顺序；
 * - 打开 / 关闭帮助不重置筛选、不触发重复请求；
 * - 请求失败 / 权限不足提示仍留在操作附近，不依赖打开帮助才看到；
 * - 无数据时显示真实空态；
 * - 复用与 UI-03 共享的有数据 / 待维护两组隔离样本。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import { i18n, zhCN as zhDict } from "../i18n";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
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
  ]),
}));
vi.mock("../api/ontology", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/ontology")>();
  return { ...actual, listClasses: vi.fn().mockResolvedValue([]) };
});

import BusinessObjectPage from "../pages/BusinessObjectPage";

const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "ui02-admin",
  displayName: "UI02 admin",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["user", "admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

function renderPage(
  options: { businessPerspective?: boolean; user?: AuthMeRead } = {},
) {
  const user = options.user ?? ADMIN_USER;
  useAuthStore.setState({ token: "test-jwt", user });
  const page = <BusinessObjectPage />;
  return render(
    <MemoryRouter initialEntries={["/business-objects"]}>
      <ConfigProvider locale={zhCN}>
        <I18nextProvider i18n={i18n}>
          {options.businessPerspective ? (
            <DataPerspectiveProvider perspectives={["business"]}>
              {page}
            </DataPerspectiveProvider>
          ) : (
            page
          )}
        </I18nextProvider>
      </ConfigProvider>
    </MemoryRouter>,
  );
}

describe("UI-02 · V31 业务对象页（长篇说明收起与帮助入口）", () => {
  beforeEach(() => {
    api.listBusinessObjects.mockReset();
    api.listBusinessObjects.mockResolvedValue([PUBLISHED_OBJECT_SAMPLE]);
    api.getBusinessObject.mockReset();
    api.deleteBusinessObject.mockReset();
  });

  it("首屏：帮助默认收起，直接出现搜索与至少一条业务对象卡片", async () => {
    renderPage({ businessPerspective: true });
    // 卡片与搜索直接出现
    const card = await screen.findByTestId(
      `ont01-card-item-${PUBLISHED_OBJECT_SAMPLE.code}`,
    );
    expect(card).toHaveTextContent(PUBLISHED_OBJECT_SAMPLE.name);
    const search = screen.getByPlaceholderText(
      zhDict.businessObject.filters.searchPlaceholder,
    );
    expect(search).toBeVisible();
    // 帮助默认关闭：长篇说明不在首屏
    expect(screen.queryByText(zhDict.businessObject.intro.title)).toBeNull();
    expect(screen.queryByText(/工作流一共四步/)).toBeNull();
    expect(document.querySelector(".ant-drawer.ant-drawer-open")).toBeNull();
    // 标题右侧有帮助入口
    const trigger = screen.getByTestId("ui02-business-object-help-trigger");
    expect(trigger).toHaveTextContent(zhDict.ui02.help.open);
    expect(trigger).toHaveAccessibleName(/使用帮助/);
  });

  it("点击「使用帮助」展开原文与四步顺序；不重置筛选、不重复请求", async () => {
    const user = userEvent.setup();
    renderPage({ businessPerspective: true });
    await screen.findByTestId(`ont01-card-item-${PUBLISHED_OBJECT_SAMPLE.code}`);
    expect(api.listBusinessObjects).toHaveBeenCalledTimes(1);

    const search = screen.getByPlaceholderText(
      zhDict.businessObject.filters.searchPlaceholder,
    );
    fireEvent.change(search, { target: { value: "采购" } });
    await waitFor(() => expect(search).toHaveValue("采购"));

    await user.click(screen.getByTestId("ui02-business-object-help-trigger"));
    const content = await screen.findByTestId("ui02-business-object-help-content");
    expect(
      within(content).getByText(zhDict.businessObject.intro.title),
    ).toBeInTheDocument();
    expect(within(content).getByText(/工作流一共四步/)).toBeInTheDocument();
    expect(within(content).getByText(/副作用边界/)).toBeInTheDocument();
    expect(within(content).getByText(/不会改任何业务数据表/)).toBeInTheDocument();
    // 四步顺序沿用原文
    const text = content.textContent ?? "";
    const positions = [
      zhDict.businessObject.intro.step1,
      zhDict.businessObject.intro.step2,
      zhDict.businessObject.intro.step3,
      zhDict.businessObject.intro.step4,
    ].map((step) => text.indexOf(step));
    expect(positions.every((pos) => pos >= 0)).toBe(true);
    expect([...positions].sort((a, b) => a - b)).toEqual(positions);

    // Esc 关闭：焦点返回触发按钮，筛选输入保留，未触发重复请求
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(document.querySelector(".ant-drawer.ant-drawer-open")).toBeNull(),
    );
    expect(screen.getByTestId("ui02-business-object-help-trigger")).toHaveFocus();
    expect(search).toHaveValue("采购");
    expect(api.listBusinessObjects).toHaveBeenCalledTimes(1);
  });

  it("请求失败时错误提示仍可见（不依赖打开帮助），开关帮助不丢错误", async () => {
    const user = userEvent.setup();
    api.listBusinessObjects.mockRejectedValue(new Error("boom"));
    renderPage({ businessPerspective: true });
    expect(
      await screen.findByText(zhDict.businessObject.messages.loadFailed),
    ).toBeVisible();
    const retry = screen.getByRole("button", { name: /重\s*试/ });
    expect(retry).toBeVisible();

    await user.click(screen.getByTestId("ui02-business-object-help-trigger"));
    expect(
      await screen.findByTestId("ui02-business-object-help-content"),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(document.querySelector(".ant-drawer.ant-drawer-open")).toBeNull(),
    );
    expect(
      screen.getByText(zhDict.businessObject.messages.loadFailed),
    ).toBeVisible();
  });

  it("无数据时显示真实空态（不是占位或假零）", async () => {
    api.listBusinessObjects.mockResolvedValue([]);
    renderPage({ businessPerspective: true });
    expect(
      await screen.findByText(zhDict.businessObject.filters.empty),
    ).toBeVisible();
    expect(screen.queryByTestId(/^ont01-card-item-/)).toBeNull();
  });

  it("权限不足：只读提示留在操作附近，默认可见", async () => {
    renderPage({
      businessPerspective: true,
      user: { ...ADMIN_USER, roles: ["user"] },
    });
    const notice = await screen.findByTestId("nav05-business-object-readonly");
    expect(notice).toBeVisible();
    expect(notice).toHaveTextContent(zhDict.nav05.businessObject.readOnlyTitle);
    // 帮助仍然默认关闭
    expect(document.querySelector(".ant-drawer.ant-drawer-open")).toBeNull();
  });

  it("待维护样本：卡片显示待维护（与 UI-03 共享隔离样本）", async () => {
    api.listBusinessObjects.mockResolvedValue([
      PENDING_MAINTENANCE_OBJECT_SAMPLE,
    ]);
    renderPage({ businessPerspective: true });
    const card = await screen.findByTestId(
      `ont01-card-item-${PENDING_MAINTENANCE_OBJECT_SAMPLE.code}`,
    );
    expect(card).toHaveTextContent(zhDict.nav05.objectCard.pending);
    expect(card).toHaveTextContent(
      zhDict.businessObject.card.pendingBinding,
    );
  });
});
