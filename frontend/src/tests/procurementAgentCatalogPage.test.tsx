/** Q4-C04 · 采购智能体目录页模板对齐（V05）。
 *
 * 判据：页面标题走 PageHeader（唯一 h1）、卡片走共享 CardSurface、空态与失败提示保留。
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

import ProcurementAgentCatalogPage from "../pages/ProcurementAgentCatalogPage";

const api = vi.hoisted(() => ({ getAgentCatalog: vi.fn() }));
vi.mock("../api/procurementKnowledge", () => ({
  getAgentCatalog: api.getAgentCatalog,
}));

describe("ProcurementAgentCatalogPage（Q4-C04）", () => {
  it("标题唯一 h1 + 卡片走 CardSurface + 渲染可运行性与工具", async () => {
    api.getAgentCatalog.mockResolvedValue([
      {
        agentCode: "PROCUREMENT_SOURCING",
        agentName: "采购寻源 Agent",
        description: "按物料找供应商",
        status: "active",
        runnable: true,
        tool: { name: "pending_delivery_query", description: "欠交查询" },
      },
    ]);
    render(<ProcurementAgentCatalogPage />);
    await waitFor(() => expect(screen.getByText("采购寻源 Agent")).toBeTruthy());
    const headings = screen.getAllByRole("heading", { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent("采购 Agent 场景目录");
    expect(screen.getByTestId("procurement-agent-card-PROCUREMENT_SOURCING")).toHaveAttribute(
      "data-card-surface",
      "true",
    );
    expect(screen.getByText("可运行")).toBeTruthy();
    expect(screen.getByText("pending_delivery_query")).toBeTruthy();
  });

  it("空目录与加载失败给出显式状态（不冒充成功）", async () => {
    api.getAgentCatalog.mockResolvedValueOnce([]);
    const { unmount } = render(<ProcurementAgentCatalogPage />);
    await waitFor(() => expect(screen.getByText("目录为空（场景 Agent 未注册）")).toBeTruthy());
    unmount();
    api.getAgentCatalog.mockRejectedValueOnce(new Error("HTTP 500"));
    render(<ProcurementAgentCatalogPage />);
    await waitFor(() => expect(screen.getByText("HTTP 500")).toBeTruthy());
  });
});
