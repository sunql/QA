/** 默认首页页面级测试（批 6 T8）。
 *
 * 覆盖：7 块内容渲染、收藏空态、待办不可用降级、Copilot scope=NONE 引导、
 * Copilot 数据源不可用降级、收藏 ⭐ 切换、overview 失败 + 重试、本体资产空态，
 * 以及到货率「百分数不得再 ×100」回归（防 8250%）。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { App, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";

import type { HomeCopilotCard, HomeOverview } from "../types/home";
import type { MenuSection } from "../types/menuConfig";
import { useHomeFavoritesStore } from "../stores/homeFavoritesStore";

const homeApiMock = vi.hoisted(() => ({
  fetchHomeOverview: vi.fn(),
  fetchHomeCopilotCards: vi.fn(),
  fetchHomeFavorites: vi.fn(),
  saveHomeFavorites: vi.fn(),
}));
vi.mock("../api/home", () => homeApiMock);

const menuHookMock = vi.hoisted(() => ({ useMenuConfig: vi.fn() }));
vi.mock("../hooks/useMenuConfig", () => menuHookMock);

import HomeDashboardPage from "../pages/HomeDashboardPage";

const SECTIONS: MenuSection[] = [
  {
    code: "section.aiAgent",
    labelKey: "menu.section.aiAgent",
    iconCode: null,
    sortOrder: 100,
    permissionCode: null,
    roles: [],
    path: null,
    children: [
      {
        code: "item.chat",
        labelKey: "menu.item.chat",
        iconCode: null,
        sortOrder: 110,
        permissionCode: null,
        roles: [],
        path: "/chat",
      },
      {
        code: "item.documents",
        labelKey: "menu.item.documents",
        iconCode: null,
        sortOrder: 120,
        permissionCode: null,
        roles: [],
        path: "/documents",
      },
    ],
  },
];

const NOW_ISO = new Date().toISOString();
const FUTURE_ISO = new Date(Date.now() + 3 * 86_400_000).toISOString();

function makeOverview(overrides: Partial<HomeOverview> = {}): HomeOverview {
  return {
    greeting: {
      displayName: "孙工",
      roleCodes: ["admin"],
      date: "2026-12-07",
    },
    metrics: {
      documentCount: 1204,
      pendingApprovalCount: 3,
      qualityIssueCount: 12,
      dqViolationCount: 4,
      workbookIssueCount: 8,
      ontologyAssetTotal: 64,
      datasourceCount: 2,
    },
    approvals: {
      available: true,
      total: 5,
      items: [
        {
          id: 12,
          title: "合同审批 A-102",
          dueAt: FUTURE_ISO,
          linkUrl: "/workflow/approvals",
          type: "APPROVAL",
        },
      ],
    },
    recentQuestions: [
      {
        source: "CHAT",
        question: "E281 制动踏板作业指导书",
        askedAt: NOW_ISO,
        conversationId: "c1",
        linkUrl: "/chat",
      },
      {
        source: "COPILOT",
        question: "某供应商逾期交货怎样扣款？",
        askedAt: NOW_ISO,
        conversationId: "c2",
        linkUrl: "/procurement/copilot",
      },
    ],
    ontologyAssets: {
      datasourceCount: 2,
      rows: [
        {
          datasourceId: 1,
          datasourceName: "THBI Oracle",
          classCount: 40,
          propertyCount: 2600,
          metricCount: 9,
          kpiCount: 6,
          joinCount: 55,
          relationCount: 8,
          attribution: "SCHEMA_MATCH",
        },
        {
          datasourceId: 2,
          datasourceName: "SRM-TH-01",
          classCount: 20,
          propertyCount: 1300,
          metricCount: 2,
          kpiCount: 1,
          joinCount: 20,
          relationCount: 1,
          attribution: "SCHEMA_MATCH",
        },
      ],
      unbound: {
        classCount: 4,
        propertyCount: 26,
        metricCount: 1,
        kpiCount: 5,
        joinCount: 5,
        relationCount: 2,
      },
      totals: {
        classCount: 64,
        propertyCount: 4213,
        metricCount: 12,
        kpiCount: 12,
        joinCount: 90,
        relationCount: 10,
      },
    },
    favorites: ["item.chat", "item.documents"],
    ...overrides,
  };
}

function makeCopilotCard(
  overrides: Partial<HomeCopilotCard> = {},
): HomeCopilotCard {
  return {
    type: "DELIVERY_TRACKING",
    title: "到货跟踪",
    scope: "MY_ORDERS",
    scopeLabel: "我的采购订单范围",
    summary: [
      {
        supplierCode: "S001",
        supplierName: "某供应商",
        arrivalRate: 82.5,
        overdueCount: 3,
      },
    ],
    total: { overdueCount: 3, arrivalRate: 82.5 },
    asOf: "2026-12-07",
    error: null,
    ...overrides,
  };
}

function renderPage(): void {
  render(
    <MemoryRouter>
      <ConfigProvider locale={zhCN}>
        <App>
          <HomeDashboardPage />
        </App>
      </ConfigProvider>
    </MemoryRouter>,
  );
}

async function waitForDashboard(): Promise<void> {
  await waitFor(() => {
    expect(screen.getByTestId("home-metrics-row")).toBeInTheDocument();
  });
}

describe("HomeDashboardPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // 收藏 store 是模块级共享状态：每个用例从干净状态开始，避免串用例。
    useHomeFavoritesStore.getState().reset();
    menuHookMock.useMenuConfig.mockReturnValue({
      config: null,
      sections: SECTIONS,
      loading: false,
      error: null,
      reload: vi.fn(),
    });
    homeApiMock.fetchHomeOverview.mockResolvedValue(makeOverview());
    homeApiMock.fetchHomeCopilotCards.mockResolvedValue({
      cards: [makeCopilotCard()],
    });
    homeApiMock.saveHomeFavorites.mockResolvedValue(["item.documents"]);
  });

  it("渲染 7 块内容与关键数据", async () => {
    renderPage();
    await waitForDashboard();

    // 问候条
    expect(screen.getByTestId("home-greeting-bar")).toHaveTextContent("孙工");
    expect(screen.getByTestId("home-greeting-bar")).toHaveTextContent(
      "今天是 2026-12-07",
    );

    // 常用功能：收藏码 → 菜单 labelKey 解析
    expect(screen.getByTestId("home-favorites-card")).toHaveTextContent(
      "AIChatService",
    );
    // 常用功能：**菜单项文字可点击导航**（批 6 用户反馈「无法导航，就是几个字」修复）
    const chatLink = screen.getByTestId("home-favorite-link-item.chat");
    expect(chatLink.tagName).toBe("BUTTON");
    expect(chatLink).toHaveTextContent("AIChatService");
    expect(screen.getByTestId("home-favorites-card")).toHaveTextContent(
      "文档中心",
    );

    // 流程待办
    expect(screen.getByText("合同审批 A-102")).toBeInTheDocument();
    expect(screen.getByTestId("home-approvals-card")).toHaveTextContent(
      "共 5 条",
    );

    // 近期提问：来源标签
    expect(screen.getByText("某供应商逾期交货怎样扣款？")).toBeInTheDocument();
    expect(screen.getByText("问答")).toBeInTheDocument();
    expect(screen.getByText("采购 Copilot")).toBeInTheDocument();

    // 常用智能体：到货率必须是 82.5%，不得 ×100 成 8250%
    await waitFor(() => {
      expect(screen.getByTestId("home-copilot-cards")).toHaveTextContent(
        "到货跟踪",
      );
    });
    expect(screen.getByTestId("home-copilot-cards")).toHaveTextContent(
      "我的采购订单范围",
    );
    expect(screen.getByTestId("home-copilot-cards")).toHaveTextContent(
      "82.5%",
    );
    expect(screen.queryByText(/8250%/)).not.toBeInTheDocument();

    // 本体资产：数据源行 + 未归属 + 全库合计
    expect(screen.getByTestId("home-ontology-assets-card")).toHaveTextContent(
      "THBI Oracle",
    );
    expect(screen.getByTestId("home-ontology-assets-card")).toHaveTextContent(
      "未归属（不绑定任何数据源）",
    );
    expect(screen.getByTestId("home-ontology-assets-card")).toHaveTextContent(
      "全库合计",
    );
    // 口径锁（批 6 T3 复审定稿）：合计行取 assets.totals（全库口径），**不是**各行相加
    // —— fixture 中 Σrows.propertyCount = 2600+1300 = 3900 ≠ totals.propertyCount = 4213；
    // 若实现误改成「各行相加」，下面第二条断言立刻红。
    expect(screen.getByTestId("home-ontology-assets-card")).toHaveTextContent(
      "4,213",
    );
    expect(
      screen.queryByText("3,900"),
    ).not.toBeInTheDocument();
  });

  it("收藏为空 ⇒ 空态文案（不是错误）", async () => {
    homeApiMock.fetchHomeOverview.mockResolvedValue(
      makeOverview({ favorites: [] }),
    );
    renderPage();
    await waitForDashboard();
    expect(screen.getByTestId("home-favorites-card")).toHaveTextContent(
      "还没有收藏常用功能",
    );
  });

  it("待办不可用 ⇒ 降级文案，不展示明细", async () => {
    homeApiMock.fetchHomeOverview.mockResolvedValue(
      makeOverview({ approvals: { available: false, total: 0, items: [] } }),
    );
    renderPage();
    await waitForDashboard();
    const card = screen.getByTestId("home-approvals-card");
    expect(card).toHaveTextContent("需使用正式账号查看");
    expect(card).not.toHaveTextContent("暂无待办");
    // 指标卡与待办块联动降级：待办数显示「—」，不用 0 冒充（终审 MINOR-4）。
    expect(screen.getByTestId("home-metrics-row")).toHaveTextContent("—");
  });

  it("Copilot scope=ALL ⇒ 显示「全部数据」范围标签（终审 MINOR-3）", async () => {
    homeApiMock.fetchHomeCopilotCards.mockResolvedValue({
      cards: [makeCopilotCard({ scope: "ALL", scopeLabel: "全部数据" })],
    });
    renderPage();
    await waitForDashboard();
    await waitFor(() => {
      expect(screen.getByTestId("home-copilot-cards")).toHaveTextContent(
        "全部数据",
      );
    });
  });

  it("Copilot scope=NONE ⇒ 引导文案，不渲染空表", async () => {
    homeApiMock.fetchHomeCopilotCards.mockResolvedValue({
      cards: [makeCopilotCard({ scope: "NONE", summary: [] })],
    });
    renderPage();
    await waitForDashboard();
    await waitFor(() => {
      expect(screen.getByTestId("home-copilot-guidance")).toHaveTextContent(
        "你还没有采购订单数据",
      );
    });
    expect(
      screen.queryByText("我的采购订单范围"),
    ).not.toBeInTheDocument();
  });

  it("Copilot 数据源不可用 ⇒ 该卡降级", async () => {
    homeApiMock.fetchHomeCopilotCards.mockRejectedValue(
      new Error("oracle down"),
    );
    renderPage();
    await waitForDashboard();
    await waitFor(() => {
      expect(screen.getByTestId("home-copilot-cards")).toHaveTextContent(
        "数据源不可用",
      );
    });
  });

  it("点击 ⭐ 取消收藏 ⇒ 以全量数组保存并更新卡片", async () => {
    renderPage();
    await waitForDashboard();
    // ⚠️ **必须等两件收藏都渲染完再点「取消收藏」**：`waitForDashboard()` 只等
    // 指标行出现，收藏 store 可能**只装了一半**（CI 负载下偶发）⇒ 取消后保存的是
    // 残缺列表（实测保存 `[]`）⇒ 断言 `["item.documents"]` 失败。
    // 断言本身不变（只等就绪，不放宽期望）。
    await screen.findByTestId("home-favorite-link-item.documents");
    screen.getByRole("button", { name: "取消收藏 AIChatService" }).click();

    await waitFor(() => {
      expect(homeApiMock.saveHomeFavorites).toHaveBeenCalledWith([
        "item.documents",
      ]);
    });
    await waitFor(() => {
      expect(
        screen.queryByText("AIChatService"),
      ).not.toBeInTheDocument();
    });
  });

  it("overview 失败 ⇒ 整页错误态 + 重试", async () => {
    homeApiMock.fetchHomeOverview.mockRejectedValueOnce(new Error("boom"));
    homeApiMock.fetchHomeOverview.mockResolvedValue(makeOverview());
    renderPage();

    await waitFor(() => {
      expect(screen.getByTestId("home-load-error")).toBeInTheDocument();
    });
    // antd 会给两字中文按钮插空格（「重 试」）—— 用正则匹配。
    screen.getByRole("button", { name: /重\s*试/ }).click();
    await waitForDashboard();
  });

  it("UI-V13：常用功能默认展示 8 项并可展开 / 收起", async () => {
    const codes = Array.from({ length: 12 }, (_, i) => `item.fav${i}`);
    homeApiMock.fetchHomeOverview.mockResolvedValue(
      makeOverview({ favorites: codes }),
    );
    renderPage();
    await waitForDashboard();

    const card = screen.getByTestId("home-favorites-card");
    expect(card).toHaveTextContent("item.fav7");
    expect(card).not.toHaveTextContent("item.fav8");
    const toggle = screen.getByTestId("home-favorites-toggle");
    expect(toggle).toHaveTextContent("显示全部 12 项");
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(toggle);
    expect(card).toHaveTextContent("item.fav11");
    expect(toggle).toHaveTextContent("只看前 8 项");
    expect(toggle).toHaveAttribute("aria-expanded", "true");

    fireEvent.click(toggle);
    expect(card).not.toHaveTextContent("item.fav8");
  });

  it("UI-V13：首页提供可用问答入口（/chat）", async () => {
    render(
      <MemoryRouter initialEntries={["/home"]}>
        <ConfigProvider locale={zhCN}>
          <App>
            <Routes>
              <Route path="/home" element={<HomeDashboardPage />} />
              <Route
                path="/chat"
                element={<div data-testid="chat-landing">chat</div>}
              />
            </Routes>
          </App>
        </ConfigProvider>
      </MemoryRouter>,
    );
    await waitForDashboard();
    fireEvent.click(screen.getByTestId("home-qa-entry"));
    expect(await screen.findByTestId("chat-landing")).toBeInTheDocument();
  });

  it("本体资产无可访问数据源 ⇒ 空态文案", async () => {
    homeApiMock.fetchHomeOverview.mockResolvedValue(
      makeOverview({
        ontologyAssets: {
          datasourceCount: 0,
          rows: [],
          unbound: {
            classCount: 0,
            propertyCount: 0,
            metricCount: 0,
            kpiCount: 0,
            joinCount: 0,
            relationCount: 0,
          },
          totals: {
            classCount: 0,
            propertyCount: 0,
            metricCount: 0,
            kpiCount: 0,
            joinCount: 0,
            relationCount: 0,
          },
        },
      }),
    );
    renderPage();
    await waitForDashboard();
    expect(
      screen.getByTestId("home-ontology-assets-card"),
    ).toHaveTextContent("暂无可访问的数据源");
  });
});
