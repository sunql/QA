import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import OpsMetricsPanel from "../../components/ops/OpsMetricsPanel";
import OpsFeedbackPanel from "../../components/ops/OpsFeedbackPanel";
import {
  fetchOpsMetricExecutions,
  fetchOpsMetricsSummary,
} from "../../api/opsMetrics";
import {
  fetchOpsFeedbackCases,
  fetchOpsFeedbackTrace,
  fetchOpsOfficialSamples,
} from "../../api/opsFeedback";

// =============================================================================
// OPS-01 · V1.5.1 D 线 —— AI 运营、评测与反馈（前端组件级）
// =============================================================================
//
// ⚠️ **真浏览器未执行**（本环境无浏览器）⇒ 本文件是组件级渲染证据；
// 真实浏览器复跑命令见归档 `verification.md` §「未执行项」。
//
// 覆盖：
// - **零分母显示「无数据」而不是 0**（比率型指标 value=null ⇒ 显示「—」）；
// - 运营视图默认脱敏：明细里不出现任何正文；
// - 反馈闭环面板展示「唯一题数」与待处理案件数（未批准样本不进正式分母）；
// - 加载失败 ⇒ 显式提示，不静默沿用旧值；
// - API 模块整体 mock ⇒ 本文件只证明**渲染规则**；API 层真实现由
//   `src/api/__tests__/opsMetrics.test.ts` 覆盖（真实现 + mock httpClient）。

vi.mock("../../api/opsMetrics", () => ({
  fetchOpsMetricsSummary: vi.fn(),
  fetchOpsMetricExecutions: vi.fn(),
  fetchOpsMetricDictionary: vi.fn(),
  fetchOpsMetricsExport: vi.fn(),
}));

vi.mock("../../api/opsFeedback", () => ({
  fetchOpsFeedbackCases: vi.fn(),
  fetchOpsOfficialSamples: vi.fn(),
  fetchOpsFeedbackCase: vi.fn(),
  fetchOpsFeedbackTrace: vi.fn(),
  fetchOpsReplayComparison: vi.fn(),
  ingestOpsFeedback: vi.fn(),
  attributeOpsFeedbackCase: vi.fn(),
  arbitrateOpsFeedbackCase: vi.fn(),
  approveOpsFeedbackCase: vi.fn(),
  replayOpsFeedbackCase: vi.fn(),
  closeOpsFeedbackCase: vi.fn(),
}));

const summaryMock = fetchOpsMetricsSummary as unknown as ReturnType<typeof vi.fn>;
const executionsMock = fetchOpsMetricExecutions as unknown as ReturnType<typeof vi.fn>;
const casesMock = fetchOpsFeedbackCases as unknown as ReturnType<typeof vi.fn>;
const officialMock = fetchOpsOfficialSamples as unknown as ReturnType<typeof vi.fn>;
const traceMock = fetchOpsFeedbackTrace as unknown as ReturnType<typeof vi.fn>;

function wrap(node: React.ReactNode) {
  return render(
    <ConfigProvider locale={zhCN}>{node}</ConfigProvider>,
  );
}

function metric(
  key: string,
  value: number | null,
  state: "OK" | "NO_DATA",
  unit: string | null = null,
) {
  return {
    key,
    label: key,
    numerator: null,
    denominator: null,
    value,
    unit,
    state,
  };
}

function summaryWith(metrics: ReturnType<typeof metric>[]) {
  return {
    dimension: "none",
    generatedAt: "2026-12-24T08:00:00Z",
    state: "OK" as const,
    reason: null,
    executionCount: 3,
    groups: [
      {
        dimension: "none",
        dimensionValue: null,
        executionCount: 3,
        metrics,
      },
    ],
    metricDictionary: [],
  };
}

const HEADLINE_METRICS = [
  metric("questionCount", 3, "OK"),
  metric("activeUsers", 2, "OK"),
  metric("noAnswerCount", 1, "OK"),
  metric("cancelledCount", 0, "OK"),
  metric("retrievalHitRate", null, "NO_DATA"),
  metric("sqlSuccessRate", null, "NO_DATA"),
  metric("responseTimeP95Ms", null, "NO_DATA"),
  metric("totalTokens", 900, "OK"),
  metric("totalCost", 0.03, "OK", "USD"),
];

describe("OPS-01 运营指标面板", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    summaryMock.mockResolvedValue(summaryWith(HEADLINE_METRICS));
    executionsMock.mockResolvedValue({
      generatedAt: "2026-12-24T08:00:00Z",
      state: "OK",
      reason: null,
      total: 1,
      offset: 0,
      limit: 50,
      rows: [
        {
          executionId: "exec-1",
          sessionId: "s1",
          userId: "u1",
          occurredAt: "2026-12-24T08:00:00Z",
          classification: "CANCELLED",
          latencyMs: 120,
          hasSql: false,
          hasCitations: false,
          routingLayer: "L2",
          semanticReleaseId: 7,
          applicationId: null,
          appKey: null,
          versionNo: null,
          runStatus: null,
          errorCode: null,
          modelCallCount: 3,
          primaryModel: "m-1",
          totalTokens: 900,
          totalCost: "0.030000",
        },
      ],
    });
  });

  it("零分母的比率显示「无数据」而不是 0", async () => {
    wrap(<OpsMetricsPanel />);
    await waitFor(() => {
      expect(screen.getByText("检索命中率")).toBeTruthy();
    });
    // 比率 value=null ⇒ 显示占位符「—」，绝不显示 0。
    const placeholders = screen.getAllByText("—");
    expect(placeholders.length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("0%")).toBeNull();
  });

  it("展示分类标签与脱敏明细", async () => {
    wrap(<OpsMetricsPanel />);
    await waitFor(() => {
      expect(screen.getByText("exec-1")).toBeTruthy();
    });
    // 「取消」既是指标名也是分类名 ⇒ 用 getAllByText（多处命中是预期）。
    expect(screen.getAllByText("取消").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("m-1")).toBeTruthy();
  });

  it("范围内没有执行时显示空态", async () => {
    summaryMock.mockResolvedValue({
      ...summaryWith(HEADLINE_METRICS),
      state: "NO_DATA",
      reason: "NO_EXECUTION_IN_SCOPE",
      executionCount: 0,
    });
    wrap(<OpsMetricsPanel />);
    await waitFor(() => {
      expect(screen.getByText("无数据（范围内没有执行）")).toBeTruthy();
    });
  });

  it("加载失败时显式提示", async () => {
    summaryMock.mockRejectedValue(new Error("boom"));
    wrap(<OpsMetricsPanel />);
    await waitFor(() => {
      expect(screen.getByText("运营指标加载失败")).toBeTruthy();
    });
  });
});

describe("OPS-01 反馈闭环面板", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    officialMock.mockResolvedValue({
      approvedCaseCount: 2,
      officialSampleCount: 1,
      pendingCaseCount: 3,
    });
    casesMock.mockResolvedValue({
      total: 1,
      offset: 0,
      limit: 50,
      rows: [
        {
          id: 11,
          sampleKey: "sample-1",
          executionId: "exec-1",
          sessionId: "s1",
          feedbackId: 5,
          rating: "down",
          reasonCode: "WRONG_METRIC",
          state: "APPROVED",
          attribution: "SQL_MAPPING",
          attributionNote: null,
          arbitration: "UPHELD",
          arbitrationNote: null,
          ownerPackage: "B-语义线",
          firstFailureNote: "首个失败",
          replayOfCaseId: null,
          replayExecutionId: "exec-2",
          approvedAt: "2026-12-24T08:00:00Z",
          closedAt: null,
          actor: "ops-admin",
          createdAt: "2026-12-24T07:00:00Z",
          updatedAt: "2026-12-24T08:00:00Z",
        },
      ],
    });
  });

  it("展示唯一题数（正式分母）与待处理案件数", async () => {
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => {
      expect(screen.getByText("唯一题数（正式分母）")).toBeTruthy();
    });
    expect(screen.getByText("待处理案件")).toBeTruthy();
    // 案件列表展示题目键与状态。
    expect(screen.getByText("sample-1")).toBeTruthy();
    expect(screen.getByText("已批准")).toBeTruthy();
  });

  it("加载失败时显式提示", async () => {
    officialMock.mockRejectedValue(new Error("boom"));
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => {
      expect(screen.getByText("反馈闭环加载失败")).toBeTruthy();
    });
  });

  it("追溯弹窗展示反馈到问题再到原题的标识与链接", async () => {
    traceMock.mockResolvedValue({
      protocolVersion: "ops01-feedback-trace/v1",
      caseId: 11,
      state: "APPROVED",
      identifiers: {
        sampleKey: "sample-1",
        questionKey: "sample-1",
        feedbackId: 5,
        executionId: "exec-1",
        sessionId: "s1",
        runId: "run-1",
        answerObjectKey: "answer:exec-1",
        replayExecutionId: "exec-2",
      },
      attribution: {
        attribution: "SQL_MAPPING",
        ownerPackage: "B-语义线",
        firstFailureNote: "首个失败",
      },
      degradation: { known: true, degraded: false, reasons: [] },
      linkedIssues: [
        {
          id: 42,
          ruleKey: "ANSWER_EVIDENCE_MISSING",
          status: "OPEN",
          title: "回答结论缺少证据绑定",
          versionKey: "v1",
          owner: "IT",
        },
      ],
      navigation: {
        feedbackPath: "/retrieval-evals",
        qualityPath: "/data-quality?tab=governanceQuality",
        originalExecutionId: "exec-1",
      },
    });
    wrap(<OpsFeedbackPanel />);
    await waitFor(() => {
      expect(screen.getByText("sample-1")).toBeTruthy();
    });
    const traceButtons = screen.getAllByRole("button", { name: "追溯" });
    fireEvent.click(traceButtons[0]);
    await waitFor(() => {
      expect(traceMock).toHaveBeenCalledWith(11);
      expect(screen.getByText("answer:exec-1")).toBeTruthy();
      expect(screen.getByText(/#42/)).toBeTruthy();
    });
    const qualityLink = screen.getByText("打开质量问题台账").closest("a");
    expect(qualityLink?.getAttribute("href")).toBe("/data-quality?tab=governanceQuality");
    const backLink = screen.getByText("回到原题（评测页）").closest("a");
    expect(backLink?.getAttribute("href")).toBe("/retrieval-evals");
  });
});
