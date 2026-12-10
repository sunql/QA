/** 确定性功能入口的表级可用性门禁（spec §10/§13）。
 *
 * 判据：
 * 1. 不可用 ⇒ 待到货/催货页渲染「无权访问」占位，且**不拉数据**；
 * 2. 不可用 ⇒ Copilot 场景卡片墙不渲染对应卡片（而不是点进去 403）；
 * 3. 可用 ⇒ 页面正常加载；
 * 4. 可用性接口失败 ⇒ **fail-open 放行**（执行层 403 兜底）。
 */

import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import i18n from "../i18n/i18n";
import ProcurementPendingDeliveryPage from "../pages/ProcurementPendingDeliveryPage";
import ProcurementChasePage from "../pages/ProcurementChasePage";
import ProcurementCopilotPage from "../pages/ProcurementCopilotPage";

const api = vi.hoisted(() => ({
  getFeatureAccess: vi.fn(),
  listPendingDeliveryLines: vi.fn(),
  listPendingDeliverySites: vi.fn(),
  searchMappings: vi.fn(),
  listChaseDrafts: vi.fn(),
  getAgentCatalog: vi.fn(),
  listModels: vi.fn(),
  listCopilotScenarios: vi.fn(),
  listCopilotConversations: vi.fn(),
}));

vi.mock("../api/dataPermission", async () => {
  const actual = await vi.importActual<typeof import("../api/dataPermission")>(
    "../api/dataPermission",
  );
  return { ...actual, getFeatureAccess: api.getFeatureAccess };
});
vi.mock("../api/pendingDelivery", () => ({
  listPendingDeliveryLines: api.listPendingDeliveryLines,
}));
vi.mock("../api/procurementCopilot", () => ({
  listPendingDeliverySites: api.listPendingDeliverySites,
  listCopilotConversations: api.listCopilotConversations,
  streamCopilotMessage: vi.fn(),
  getCopilotConversation: vi.fn(),
  deleteCopilotConversation: vi.fn(),
  getPendingDeliverySummary: vi.fn(),
  getDeliveryTrackingOverview: vi.fn(),
  pinCopilotConversation: vi.fn(),
}));
vi.mock("../api/entityMapping", () => ({ searchMappings: api.searchMappings }));
vi.mock("../api/procurementChase", () => ({
  listChaseDrafts: api.listChaseDrafts,
  getChaseDraft: vi.fn(),
  validateChaseDraft: vi.fn(),
  decideChase: vi.fn(),
  sendChaseDraft: vi.fn(),
  downloadChaseDraft: vi.fn(),
}));
vi.mock("../api/procurementKnowledge", () => ({
  getAgentCatalog: api.getAgentCatalog,
}));
vi.mock("../api/modelConfig", () => ({ listModels: api.listModels }));
vi.mock("../api/copilotScenario", () => ({
  listCopilotScenarios: api.listCopilotScenarios,
}));
vi.mock("../api/agentOrchestrationApi", () => ({ getAgentRunSteps: vi.fn() }));

function renderWithProviders(node: ReactNode) {
  return render(
    <MemoryRouter>
      <I18nextProvider i18n={i18n}>
        <ConfigProvider locale={zhCN}>{node}</ConfigProvider>
      </I18nextProvider>
    </MemoryRouter>,
  );
}

function scenarioFixture(scenarioCode: string, name: string) {
  return {
    scenarioCode,
    name,
    description: `${name} 描述`,
    iconCode: "car",
    agentCode: "PROCUREMENT_SOURCING",
    slotSchema: [],
    chips: [],
    resultRenderer: "pending_delivery",
    requiredRole: null,
  };
}

beforeEach(() => {
  api.getFeatureAccess.mockReset();
  api.listPendingDeliveryLines.mockReset();
  api.listChaseDrafts.mockReset();
  api.listPendingDeliverySites.mockReset();
  api.searchMappings.mockReset();
  api.getAgentCatalog.mockResolvedValue([]);
  api.listModels.mockResolvedValue([]);
  api.listCopilotScenarios.mockResolvedValue([]);
  api.listCopilotConversations.mockResolvedValue([]);
  api.listPendingDeliverySites.mockResolvedValue([]);
  api.searchMappings.mockResolvedValue([]);
  api.listChaseDrafts.mockResolvedValue([]);
  api.listPendingDeliveryLines.mockResolvedValue({
    total: 1,
    offset: 0,
    limit: 20,
    rows: [],
  });
  localStorage.clear();
});

describe("ProcurementPendingDeliveryPage 门禁", () => {
  it("功能不可用 ⇒ 渲染无权访问占位，且不拉数据", async () => {
    api.getFeatureAccess.mockResolvedValue({
      features: [
        {
          code: "pending_delivery",
          allowed: false,
          missingTables: ["DWD_GOODS_RECEIPT_DTL"],
        },
      ],
    });
    renderWithProviders(<ProcurementPendingDeliveryPage />);

    await waitFor(() =>
      expect(screen.getByText("无权访问该功能")).toBeTruthy(),
    );
    expect(screen.getByTestId("feature-access-denied")).toBeTruthy();
    expect(api.listPendingDeliveryLines).not.toHaveBeenCalled();
    expect(api.listPendingDeliverySites).not.toHaveBeenCalled();
  });

  it("功能可用 ⇒ 页面正常加载数据", async () => {
    api.getFeatureAccess.mockResolvedValue({
      features: [{ code: "pending_delivery", allowed: true, missingTables: [] }],
    });
    renderWithProviders(<ProcurementPendingDeliveryPage />);

    await waitFor(() => expect(api.listPendingDeliveryLines).toHaveBeenCalled());
    expect(screen.queryByTestId("feature-access-denied")).toBeNull();
  });

  it("可用性接口失败 ⇒ fail-open 放行（执行层 403 兜底）", async () => {
    api.getFeatureAccess.mockRejectedValue(new Error("network down"));
    renderWithProviders(<ProcurementPendingDeliveryPage />);

    await waitFor(() => expect(api.listPendingDeliveryLines).toHaveBeenCalled());
    expect(screen.queryByText("无权访问该功能")).toBeNull();
  });
});

describe("ProcurementChasePage 门禁", () => {
  it("功能不可用 ⇒ 渲染无权访问占位，且不拉催货单", async () => {
    api.getFeatureAccess.mockResolvedValue({
      features: [
        {
          code: "procurement_chase",
          allowed: false,
          missingTables: ["DWD_PURCHASE_ORDER_DTL"],
        },
      ],
    });
    renderWithProviders(<ProcurementChasePage />);

    await waitFor(() =>
      expect(screen.getByText("无权访问该功能")).toBeTruthy(),
    );
    expect(screen.getByTestId("feature-access-denied")).toBeTruthy();
    expect(api.listChaseDrafts).not.toHaveBeenCalled();
  });

  it("功能可用 ⇒ 正常拉取催货单列表", async () => {
    api.getFeatureAccess.mockResolvedValue({
      features: [{ code: "procurement_chase", allowed: true, missingTables: [] }],
    });
    renderWithProviders(<ProcurementChasePage />);

    await waitFor(() => expect(api.listChaseDrafts).toHaveBeenCalled());
    expect(screen.queryByTestId("feature-access-denied")).toBeNull();
  });
});

describe("ProcurementCopilotPage 场景卡片门禁", () => {
  it("不可用功能的场景卡片不渲染；动态场景不受影响", async () => {
    api.getFeatureAccess.mockResolvedValue({
      features: [
        { code: "delivery_tracking", allowed: false, missingTables: ["X"] },
        { code: "pending_delivery", allowed: false, missingTables: ["X"] },
      ],
    });
    api.listCopilotScenarios.mockResolvedValue([
      scenarioFixture("delivery_tracking", "到货跟踪卡片"),
      scenarioFixture("pending_delivery", "待到货卡片"),
      scenarioFixture("supplier_risk", "供应商风险卡片"),
    ]);
    renderWithProviders(<ProcurementCopilotPage />);

    await waitFor(() =>
      expect(screen.getByText("供应商风险卡片")).toBeTruthy(),
    );
    expect(screen.queryByText("待到货卡片")).toBeNull();
    expect(screen.queryByText("到货跟踪卡片")).toBeNull();
  });
});
