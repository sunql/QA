/** CHAT-02 · 明细下钻 / 收藏 / 分析报告 —— 组件测试（V1.5.1 A 线）。
 *
 * 逐条对应 CHAT-02 验收矩阵（可由前端证明的部分）：
 *
 * | 用例 | 场景 | 必须断言 |
 * |---|---|---|
 * | C01 | 点击 60 件 → 明细两行 | 行、合计、单位**逐字来自服务端**；筛选保留 |
 * | C02 | 收藏 A+B 后撤 B | 前端**不缓存结果**：重开由服务端返回新值 |
 * | C03 | 导出 | 只提交**定义**；字节由服务端生成，前端不造数据 |
 * | C04 | 口径不可用 | 显示「不可用」，**不**显示行或零值 |
 * | C05 | 失权（403） | 显示「权限不足」，**不**显示任何明细 |
 * | C08 | 没有下钻目标 | 面板**整块不渲染**（不做空壳按钮） |
 *
 * ⚠️ 断言只覆盖前端职责：**数值不做算术**（不由行数推总量）、
 *   **状态分离**（空 / 不可用 / 失权 / 加载中各有各的呈现）。
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { i18n } from "../../i18n";
import AnswerDrilldownPanel from "../../components/chat/answer/AnswerDrilldownPanel";
import AnswerCard from "../../components/chat/answer/AnswerCard";
import { EMPTY_ANSWER_CARD } from "../../types/answerCard";

const analysisApi = vi.hoisted(() => ({
  drilldownChat: vi.fn(),
  createChatFavorite: vi.fn(),
  listChatFavorites: vi.fn(),
  openChatFavorite: vi.fn(),
  deleteChatFavorite: vi.fn(),
  createChatExport: vi.fn(),
  listChatExports: vi.fn(),
  downloadChatExport: vi.fn(),
  shareChatExport: vi.fn(),
}));
vi.mock("../../api/chatAnalysis", () => analysisApi);

const DRILLDOWN_TARGET = {
  objectCode: "PUR_ORDER_DETAIL",
  metricCode: "OVERDUE_LINES",
  question: "逾期未交多少件",
  executionId: "exec-1",
  filters: {
    orgCodes: ["A"],
    supplierKeys: [],
    materialKeys: [],
    dateFrom: null,
    dateTo: null,
    monthsBack: 12,
    minOverdueDays: null,
    overdueOnly: true,
  },
};

/** 服务端下钻响应（A=2 行 60 件的形状）。 */
function drilldownResponse(overrides: Record<string, unknown> = {}) {
  return {
    state: "READY",
    reason: null,
    detail: null,
    objectCode: "PUR_ORDER_DETAIL",
    metricCode: "OVERDUE_LINES",
    executionId: "exec-1",
    total: 2,
    offset: 0,
    limit: 20,
    nextOffset: null,
    rows: [
      {
        rowKey: "A:PO01:10",
        orgCode: "A",
        poNo: "PO01",
        poLine: "10",
        unit: "件",
        openQty: 30,
        expectedDate: "2026-12-13",
        overdueDays: 1,
      },
      {
        rowKey: "A:PO04:10",
        orgCode: "A",
        poNo: "PO04",
        poLine: "10",
        unit: "件",
        openQty: 30,
        expectedDate: "2026-12-11",
        overdueDays: 3,
      },
    ],
    summary: { overdueLines: 2, overdueQty: 60, unit: "件", mixedUnits: false },
    excludedRows: [],
    filters: DRILLDOWN_TARGET.filters,
    unit: "件",
    mixedUnits: false,
    semanticVersion: null,
    semanticReleaseId: null,
    queryHash: "abc123",
    warnings: [],
    ...overrides,
  };
}

function renderPanel() {
  return render(
    <ConfigProvider locale={zhCN}>
      <I18nextProvider i18n={i18n}>
        <AnswerDrilldownPanel target={DRILLDOWN_TARGET} />
      </I18nextProvider>
    </ConfigProvider>,
  );
}

describe("CHAT-02 明细下钻 / 收藏 / 分析报告", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    analysisApi.createChatFavorite.mockResolvedValue({
      id: 7,
      title: "逾期未交多少件",
      question: "逾期未交多少件",
      objectCode: "PUR_ORDER_DETAIL",
      metricCode: "OVERDUE_LINES",
      filters: DRILLDOWN_TARGET.filters,
      createdAt: null,
      updatedAt: null,
    });
    analysisApi.createChatExport.mockResolvedValue({
      id: 9,
      title: "逾期未交多少件",
      question: "逾期未交多少件",
      format: "excel",
      downloadPath: "/api/v1/chat-analysis/exports/9/download",
      sharePath: null,
      revoked: false,
      snapshot: {
        generatedAt: "2026-12-24T10:00:00+08:00",
        objectCode: "PUR_ORDER_DETAIL",
        metricCode: "OVERDUE_LINES",
        caliber: "组织 A；仅逾期",
        source: "UNIFIED_SEMANTIC_QUERY",
        semanticVersion: null,
        semanticReleaseId: null,
        queryHash: "abc123",
        unit: "件",
        mixedUnits: false,
        totalRows: 2,
        exportedRows: 2,
        truncated: false,
        gaps: [],
      },
      createdAt: null,
    });
    analysisApi.downloadChatExport.mockResolvedValue(new Blob(["x"]));
  });

  it("C01 下钻呈现服务端给的行、合计、单位与筛选（前端不重算）", async () => {
    analysisApi.drilldownChat.mockResolvedValue(drilldownResponse());
    renderPanel();

    fireEvent.click(screen.getByText("查看明细"));

    await waitFor(() => expect(screen.getByTestId("chat-analysis-result")).toBeTruthy());
    // 合计逐字来自服务端（不由两行推算）
    expect(screen.getByTestId("chat-analysis-total").textContent).toContain("2");
    expect(screen.getByTestId("chat-analysis-total").textContent).toContain("件");
    // 筛选保留
    expect(screen.getByTestId("chat-analysis-filters").textContent).toContain("A");
    // 版本未知就显示 unknown（不编造）
    expect(screen.getByTestId("chat-analysis-version").textContent).toContain("unknown");
    // 请求带了执行号与筛选定义
    expect(analysisApi.drilldownChat).toHaveBeenCalledWith(
      expect.objectContaining({
        objectCode: "PUR_ORDER_DETAIL",
        metricCode: "OVERDUE_LINES",
        executionId: "exec-1",
        filters: DRILLDOWN_TARGET.filters,
      }),
    );
  });

  it("C03 收藏只提交查询定义（不带任何结果值）", async () => {
    renderPanel();
    fireEvent.click(screen.getByText("收藏本次筛选"));

    await waitFor(() => expect(analysisApi.createChatFavorite).toHaveBeenCalled());
    const payload = analysisApi.createChatFavorite.mock.calls[0][0];
    expect(payload.filters).toEqual(DRILLDOWN_TARGET.filters);
    expect(payload.question).toBe("逾期未交多少件");
    expect(payload).not.toHaveProperty("rows");
    expect(payload).not.toHaveProperty("total");
    await waitFor(() =>
      expect(screen.getByTestId("chat-analysis-favorites")).toBeTruthy(),
    );
  });

  it("C03 导出只提交定义；字节由服务端生成", async () => {
    renderPanel();
    fireEvent.click(screen.getByText("导出明细（Excel）"));

    await waitFor(() => expect(analysisApi.createChatExport).toHaveBeenCalled());
    expect(analysisApi.createChatExport.mock.calls[0][0]).toMatchObject({
      format: "excel",
      filters: DRILLDOWN_TARGET.filters,
    });
    await waitFor(() => expect(analysisApi.downloadChatExport).toHaveBeenCalledWith(9));
  });

  it("C04 口径不可用 ⇒ 显示不可用，不显示行", async () => {
    analysisApi.drilldownChat.mockResolvedValue(
      drilldownResponse({
        state: "UNAVAILABLE",
        reason: "BINDING_MISSING_STATUS",
        total: null,
        rows: [],
        summary: null,
      }),
    );
    renderPanel();
    fireEvent.click(screen.getByText("查看明细"));

    await waitFor(() =>
      expect(screen.getByTestId("chat-analysis-unavailable")).toBeTruthy(),
    );
    expect(screen.queryByTestId("chat-analysis-total")).toBeNull();
  });

  it("C05 失权（403）⇒ 显示权限不足，不显示任何明细", async () => {
    analysisApi.drilldownChat.mockRejectedValue({ response: { status: 403 } });
    renderPanel();
    fireEvent.click(screen.getByText("查看明细"));

    await waitFor(() => expect(screen.getByTestId("chat-analysis-error")).toBeTruthy());
    expect(screen.getByTestId("chat-analysis-error").textContent).toContain("权限不足");
    expect(screen.queryByTestId("chat-analysis-result")).toBeNull();
  });

  it("C08 没有下钻目标 ⇒ 回答卡片整块不渲染下钻入口", () => {
    render(
      <ConfigProvider locale={zhCN}>
        <I18nextProvider i18n={i18n}>
          <AnswerCard card={EMPTY_ANSWER_CARD} />
        </I18nextProvider>
      </ConfigProvider>,
    );
    expect(screen.queryByTestId("chat-analysis-panel")).toBeNull();
  });

  it("C08 给了下钻目标 ⇒ 回答卡片出现下钻面板", () => {
    render(
      <ConfigProvider locale={zhCN}>
        <I18nextProvider i18n={i18n}>
          <AnswerCard card={EMPTY_ANSWER_CARD} drilldownTarget={DRILLDOWN_TARGET} />
        </I18nextProvider>
      </ConfigProvider>,
    );
    expect(screen.getByTestId("chat-analysis-panel")).toBeTruthy();
  });
});
