/**
 * A5 检索评估只读页（列表 / 详情抽屉 / 两次运行对比）。
 *
 * 覆盖 5 个用例：
 * 1) 列表渲染五项指标百分比 + 通过/未达标标签（null 指标显示「—」）
 * 2) 详情抽屉高亮未达标指标（实际值 vs 门槛）并列出失败用例 id
 * 3) 勾选两行 → 「对比运行」显示 delta 且符号/颜色语义正确（b − a）
 * 4) 空态
 * 5) 加载失败提示
 *
 * 与 `ResearchHistoryPage.test.tsx` 同款：整模块 mock API 层，
 * 断言页面调用参数与渲染结果（不发真实 HTTP）。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";

const apiMock = vi.hoisted(() => ({
  listRetrievalEvals: vi.fn(),
  getRetrievalEval: vi.fn(),
  compareRetrievalEvals: vi.fn(),
}));

vi.mock("../api/retrievalEval", () => apiMock);

import RetrievalEvalPage from "../pages/RetrievalEvalPage";

// ---------------------------------------------------------------------------
// fixtures
// ---------------------------------------------------------------------------

const METRICS_PASS = {
  hitAt3: 0.9,
  hitAt5: 0.95,
  mrr: 0.8,
  pageHitRate: 0.75,
  negativeRejectRate: null,
  sampleCount: 40,
};

const METRICS_FAIL = {
  hitAt3: 0.5,
  hitAt5: 0.6,
  mrr: 0.4,
  pageHitRate: null,
  negativeRejectRate: 0.5,
  sampleCount: 40,
};

const RUN_PASS = {
  id: 2,
  runAt: "2026-11-29T10:00:00+00:00",
  goldenVersion: "gv-2026-11-29",
  gitSha: "abc2222",
  caseCount: 50,
  corpusDocCount: 12,
  metrics: METRICS_PASS,
  passed: true,
  durationMs: 12345,
};

const RUN_FAIL = {
  id: 1,
  runAt: "2026-11-28T10:00:00+00:00",
  goldenVersion: "gv-2026-11-28",
  gitSha: "abc1111",
  caseCount: 50,
  corpusDocCount: 12,
  metrics: METRICS_FAIL,
  passed: false,
  durationMs: 13500,
};

const FAIL_DETAIL = {
  ...RUN_FAIL,
  failures: {
    metrics: { hitAt3: { value: 0.5, threshold: 0.8 } },
    cases: [
      {
        id: "CASE-01",
        type: "single",
        question: "供应商 A 的资质如何",
        negative: false,
        expectedDocuments: ["DOC-EVAL-001"],
        returnedDocuments: ["DOC-EVAL-009"],
      },
    ],
  },
};

function renderPage() {
  render(
    <ConfigProvider locale={zhCN}>
      <RetrievalEvalPage />
    </ConfigProvider>,
  );
}

beforeEach(() => {
  apiMock.listRetrievalEvals.mockReset();
  apiMock.getRetrievalEval.mockReset();
  apiMock.compareRetrievalEvals.mockReset();
});

// ---------------------------------------------------------------------------
// 1) 列表
// ---------------------------------------------------------------------------

describe("检索评估页", () => {
  it("列表渲染指标百分比与通过/未达标标签（null 指标显示「—」）", async () => {
    apiMock.listRetrievalEvals.mockResolvedValue([RUN_PASS, RUN_FAIL]);
    renderPage();

    await waitFor(() => expect(screen.getByText("90.00%")).toBeTruthy());
    expect(screen.getByText("通过")).toBeTruthy();
    expect(screen.getByText("未达标")).toBeTruthy();
    // negativeRejectRate = null ⇒ 「—」；pageHitRate = null 同理
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(2);
    expect(apiMock.listRetrievalEvals).toHaveBeenCalledTimes(1);
  });

  // -------------------------------------------------------------------------
  // 2) 详情抽屉
  // -------------------------------------------------------------------------

  it("详情抽屉高亮未达标指标（实际 vs 门槛）并列出失败用例", async () => {
    apiMock.listRetrievalEvals.mockResolvedValue([RUN_FAIL]);
    apiMock.getRetrievalEval.mockResolvedValue(FAIL_DETAIL);
    renderPage();

    await waitFor(() => expect(screen.getAllByText("50.00%").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByRole("button", { name: "查看详情" }));

    const dialog = await screen.findByRole("dialog");
    await waitFor(() => expect(within(dialog).getByText("CASE-01")).toBeTruthy());
    expect(apiMock.getRetrievalEval).toHaveBeenCalledWith(1);
    // 未达标指标：实际 50.00% vs 门槛 80.00%
    expect(within(dialog).getByText("80.00%")).toBeTruthy();
    expect(within(dialog).getAllByText("未达标").length).toBeGreaterThan(0);
  });

  // -------------------------------------------------------------------------
  // 3) 两次运行对比
  // -------------------------------------------------------------------------

  it("勾选两行后对比显示 delta（b − a），正绿负红零中性", async () => {
    apiMock.listRetrievalEvals.mockResolvedValue([RUN_PASS, RUN_FAIL]);
    apiMock.compareRetrievalEvals.mockResolvedValue({
      a: RUN_FAIL,
      b: RUN_PASS,
      deltas: [
        { metric: "hitAt3", a: 0.5, b: 0.6, delta: 0.1 },
        { metric: "hitAt5", a: 0.6, b: 0.6, delta: 0 },
        { metric: "mrr", a: 0.7, b: 0.6, delta: -0.1 },
        { metric: "pageHitRate", a: null, b: null, delta: null },
      ],
    });
    renderPage();

    await waitFor(() => expect(screen.getByText("通过")).toBeTruthy());

    // rowSelection 复选框：第 0 个是表头全选，1/2 为数据行（新→旧）
    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[1]);
    fireEvent.click(checkboxes[2]);
    fireEvent.click(screen.getByRole("button", { name: "对比运行" }));

    await waitFor(() => expect(screen.getByText("+10.00%")).toBeTruthy());
    expect(apiMock.compareRetrievalEvals).toHaveBeenCalledWith(2, 1);
    expect(screen.getByText("+10.00%").getAttribute("data-sign")).toBe("up");
    expect(screen.getByText("-10.00%").getAttribute("data-sign")).toBe("down");
    expect(screen.getByText("0.00%").getAttribute("data-sign")).toBe("flat");
  });

  // -------------------------------------------------------------------------
  // 4) 空态
  // -------------------------------------------------------------------------

  it("无运行时显示空态", async () => {
    apiMock.listRetrievalEvals.mockResolvedValue([]);
    renderPage();

    await waitFor(() => expect(screen.getByText("暂无评估运行")).toBeTruthy());
  });

  // -------------------------------------------------------------------------
  // 5) 加载失败
  // -------------------------------------------------------------------------

  it("加载失败时展示后端错误文案", async () => {
    apiMock.listRetrievalEvals.mockRejectedValueOnce(new Error("后端不可用"));
    renderPage();

    await waitFor(() => expect(screen.getByText(/后端不可用/)).toBeTruthy());
  });
});
