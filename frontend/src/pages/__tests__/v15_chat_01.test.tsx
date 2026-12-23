/** CHAT-01 · 回答卡片、图表与证据展示 —— 组件测试（V1.5.1 A 线）。
 *
 * 逐条对应 CHAT-01 验收矩阵（可由前端证明的部分）：
 *
 * | 用例 | 场景 | 必须断言 |
 * |---|---|---|
 * | C01 | 旧纯文本 / 空结果 / 中断流 | 三种状态分开；中断不得显示为最终成功 |
 * | C02 | A+B 切回 A | 140 → 60；旧范围明细不再出现 |
 * | C03 | 时间序列 / 分类 / 混合单位 | 趋势、条形、表格分别命中，不能混加 |
 * | C04 | 换页后追问甲，再重置 | 总量不随页变；筛选 30 件；重置 60 件 |
 * | C05 | 引用失权后点击 / 反馈 | 失权不显示摘要；反馈关联原执行号 |
 * | C06 | 新问题先返回，旧流随后结束 | 旧结果不覆盖新卡片 |
 * | C07 | 权限不足 / 依赖不可用 | 拒绝或报告待验，不扩权 |
 * | C09 | 卡片不自行重算 | 翻到第 2 页，总量与指标仍是服务端给的值 |
 *
 * 数据源 = **真实后端响应快照**（`src/tests/fixtures/v15Chat01AnswerSamples.ts`，
 * 由 `app/services/answer_sample_service.py` 逐字导出）⇒ 本测试渲染的就是真服务端
 * 形状，不靠手写的近似 JSON。
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { i18n } from "../../i18n";
import { CHAT01_SAMPLE_RESPONSES } from "../../tests/fixtures/v15Chat01AnswerSamples";

const sampleApi = vi.hoisted(() => ({
  getAnswerSampleCapabilities: vi.fn(),
  getProcurementAnswerSample: vi.fn(),
  getProductionAnswerSample: vi.fn(),
}));
vi.mock("../../api/answerSamples", () => sampleApi);

const feedbackApi = vi.hoisted(() => ({ submitAnswerFeedback: vi.fn() }));
vi.mock("../../api/answerFeedback", () => feedbackApi);

const chatApi = vi.hoisted(() => ({
  sendMessage: vi.fn(),
  sendMessageStream: vi.fn(),
  resumeMultiStepRun: vi.fn(),
  fetchHypotheses: vi.fn(),
}));
vi.mock("../../api/chat", () => chatApi);

vi.mock("../../api/chatHistory", () => ({
  listChatSessions: vi.fn(),
  loadSessionMessages: vi.fn(),
  deleteSessionHistory: vi.fn(),
}));

/** 延迟拿到 SSE handler 的桩（用于制造「旧流后到」）。 */
interface DeferredHandlers {
  handlers: StreamEventHandlers | undefined;
}

function deferredHandlers(): DeferredHandlers {
  return { handlers: undefined };
}

vi.mock("echarts-for-react", () => ({
  __esModule: true,
  default: React.forwardRef(function EChartsMock(
    props: { option: unknown },
    ref: React.Ref<unknown>,
  ) {
    React.useImperativeHandle(ref, () => ({ getEchartsInstance: () => ({}) }));
    return <div data-testid="echarts-mock">{JSON.stringify(props.option)}</div>;
  }),
}));

import AnswerSamplePanel from "../../components/chat/answer/AnswerSamplePanel";
import AnswerCard from "../../components/chat/answer/AnswerCard";
import MessageItem from "../../components/chat/MessageItem";
import { normalizeAnswerCard } from "../../utils/answerCard";
import { useChatStore } from "../../stores/chatStore";
import type { StreamEventHandlers } from "../../api/chat";
import type { AnswerCardModel } from "../../types/answerCard";

/** 按查询参数挑快照（模拟服务端按范围/分页返回不同负载）。 */
function fakeProcurement(query: {
  orgs?: string[];
  suppliers?: string[];
  groupBy?: string;
  offset?: number;
  limit?: number;
  includeOtherUnits?: boolean;
}): AnswerCardModel | null {
  if (query.includeOtherUnits) {
    return normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES.procurementMixed);
  }
  const orgs = query.orgs ?? ["A"];
  const suppliers = query.suppliers ?? [];
  const offset = query.offset ?? 0;
  const key = orgs.includes("B")
    ? suppliers.length > 0
      ? "procurementAB"
      : offset > 0
        ? "procurementABPage2"
        : "procurementAB"
    : suppliers.length > 0
      ? "procurementAJa"
      : "procurementA";
  const base = normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES[key]);
  if (!base) return null;
  if (query.groupBy === "promiseDate") {
    return normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES.procurementTrend);
  }
  return base;
}

function renderWithProviders(node: React.ReactElement) {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <MemoryRouter>{node}</MemoryRouter>
      </ConfigProvider>
    </I18nextProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  sampleApi.getAnswerSampleCapabilities.mockResolvedValue({
    enabled: true,
    datasets: ["procurement", "production"],
  });
  sampleApi.getProcurementAnswerSample.mockImplementation(async (query: never) =>
    fakeProcurement(query),
  );
  sampleApi.getProductionAnswerSample.mockResolvedValue(
    normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES.production),
  );
  feedbackApi.submitAnswerFeedback.mockResolvedValue({
    id: 1,
    executionId: "exec-1",
    rating: "down",
    reasonCode: null,
    createdAt: "2026-12-23T00:00:00Z",
  });
  useChatStore.setState({ messages: [], loading: false });
});

// ===== C01：三种状态分开 =====

describe("C01 旧纯文本 / 空结果 / 中断流", () => {
  it("旧纯文本消息保持可读，且不套空卡", async () => {
    renderWithProviders(
      <MessageItem
        message={{
          id: "m1",
          role: "assistant",
          content: "这是一条旧版纯文本回答。",
          timestamp: 0,
        }}
      />,
    );
    expect(screen.getByText("这是一条旧版纯文本回答。")).toBeTruthy();
    expect(screen.queryByTestId("answer-card")).toBeNull();
  });

  it("空结果显示「没有数据」而不是零值", async () => {
    const card = normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES.productionZero);
    renderWithProviders(<AnswerCard card={card as AnswerCardModel} />);
    expect(screen.getByTestId("answer-status-empty")).toBeTruthy();
    expect(screen.getByText("当前范围内没有数据")).toBeTruthy();
    // 「没有数据」不得被渲染成「达成率 0」：空值显示「—」且**不挂单位**。
    const rate = screen.getByTestId("answer-metric-completionRate");
    expect(rate.textContent).toContain("—");
    expect(rate.textContent).not.toContain("%");
    expect(rate.textContent).not.toContain("0");
  });

  it("中断流不显示最终成功", async () => {
    renderWithProviders(
      <MessageItem
        message={{
          id: "m2",
          role: "assistant",
          content: "半截回答",
          timestamp: 0,
          interrupted: true,
        }}
      />,
    );
    // 中断的既有横幅必须出现，且**不得**出现「完成 / 成功」类终态措辞。
    expect(screen.getByText(/中断/)).toBeTruthy();
    expect(screen.queryByText(/已完成/)).toBeNull();
  });
});

// ===== C02 / C04：结论卡（范围切换、追问、重置、翻页）=====

describe("C02/C04 结论卡 · 范围切换与分页", () => {
  it("A 共 2 行 60 件：指标与服务端一致", async () => {
    renderWithProviders(<AnswerSamplePanel enabled />);
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());
    expect(screen.getByTestId("answer-metric-overdueLines").textContent).toContain("2");
    expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("60");
    expect(screen.getByTestId("answer-conclusion").textContent).toContain("共 2 行逾期未交");
  });

  it("追问甲 → 1 行 30 件；重置 → 回到 2 行 60 件", async () => {
    renderWithProviders(<AnswerSamplePanel enabled />);
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());

    fireEvent.click(screen.getByTestId("answer-sample-follow-up"));
    await waitFor(() =>
      expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("30"),
    );
    expect(screen.getByTestId("answer-metric-overdueLines").textContent).toContain("1");

    fireEvent.click(screen.getByTestId("answer-sample-reset"));
    await waitFor(() =>
      expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("60"),
    );
    expect(screen.getByTestId("answer-metric-overdueLines").textContent).toContain("2");
  });

  it("扩大到 A+B → 3 行 140 件，且旧范围明细不再出现", async () => {
    renderWithProviders(<AnswerSamplePanel enabled />);
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());

    fireEvent.click(screen.getByTestId("answer-sample-expand"));
    await waitFor(() =>
      expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("140"),
    );
    expect(screen.getByTestId("answer-metric-overdueLines").textContent).toContain("3");
    expect(screen.getByTestId("answer-total").textContent).toContain("3");
  });

  it("翻页不改变总量（服务端 total 逐字呈现）", async () => {
    const card = normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES.procurementABPage2);
    renderWithProviders(<AnswerCard card={card as AnswerCardModel} />);
    // 第 2 页只有 1 行，但总量仍是 3（不由当前页行数推算）。
    expect(screen.getByTestId("answer-total").textContent).toContain("3");
    expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("140");
  });
});

// ===== C03：按维度选图 =====

describe("C03 按维度选图", () => {
  it("分类比较 → 条形图", async () => {
    renderWithProviders(<AnswerSamplePanel enabled />);
    await waitFor(() => expect(screen.getByTestId("answer-chart")).toBeTruthy());
    expect(screen.getByTestId("echarts-mock").textContent).toContain("未交量");
  });

  it("时间序列 → 趋势图（line）", async () => {
    const card = normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES.procurementTrend);
    renderWithProviders(<AnswerCard card={card as AnswerCardModel} />);
    expect(screen.getByTestId("answer-chart")).toBeTruthy();
    expect(screen.getByTestId("echarts-mock").textContent).toContain("\"type\":\"line\"");
  });

  it("单位混合 → 回退表格，并提示不可直接相加", async () => {
    const card = normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES.procurementMixed);
    renderWithProviders(<AnswerCard card={card as AnswerCardModel} />);
    expect(screen.getByTestId("answer-mixed-units")).toBeTruthy();
    expect(screen.queryByTestId("answer-chart")).toBeNull();
    expect(screen.getByTestId("answer-table")).toBeTruthy();
  });

  it("图与表可切换（表格切换入口存在）", async () => {
    renderWithProviders(<AnswerSamplePanel enabled />);
    await waitFor(() => expect(screen.getByTestId("answer-view-toggle")).toBeTruthy());
    fireEvent.click(screen.getByText("表格"));
    await waitFor(() => expect(screen.getByTestId("answer-table")).toBeTruthy());
  });
});

// ===== C05：证据失权与反馈 =====

describe("C05 证据失权与反馈关联", () => {
  it("引用失权后点击：显示已失权且不显示任何摘要", async () => {
    const card = normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES.procurementA);
    if (!card) throw new Error("样本缺失");
    const withEvidence: AnswerCardModel = {
      ...card,
      evidenceState: "PRESENT",
      evidence: [
        {
          kind: "policy",
          id: "citation-1",
          title: "采购管理制度.pdf",
          versionId: 3,
          locator: "12 · 付款条件",
          handle: "doc-1",
        },
      ],
    };
    const onOpen = vi.fn().mockRejectedValue({ status: 403 });
    renderWithProviders(<AnswerCard card={withEvidence} onOpenEvidence={onOpen} />);

    // 证据只展示标识，正文不在卡片里内联。
    expect(screen.getByTestId("answer-evidence-item-policy")).toBeTruthy();
    expect(screen.queryByTestId("answer-evidence-content")).toBeNull();

    fireEvent.click(screen.getByText("打开"));
    await waitFor(() => expect(screen.getByTestId("answer-evidence-forbidden")).toBeTruthy());
    expect(screen.queryByTestId("answer-evidence-content")).toBeNull();
  });

  it("反馈入口关联执行号（无执行号时不显示入口）", async () => {
    const card = normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES.procurementA);
    renderWithProviders(<AnswerCard card={card as AnswerCardModel} />);
    expect(screen.getByTestId("answer-feedback-absent")).toBeTruthy();

    const withExecution: AnswerCardModel = {
      ...(card as AnswerCardModel),
      executionId: "exec-chat-01-001",
    };
    renderWithProviders(<AnswerCard card={withExecution} />);
    expect(screen.getByTestId("answer-feedback-execution").textContent).toContain(
      "exec-chat-01-001",
    );

    fireEvent.click(screen.getByTestId("answer-feedback-down"));
    fireEvent.click(screen.getByTestId("answer-feedback-submit"));
    await waitFor(() => expect(feedbackApi.submitAnswerFeedback).toHaveBeenCalled());
    expect(feedbackApi.submitAnswerFeedback.mock.calls[0][0].executionId).toBe(
      "exec-chat-01-001",
    );
  });
});

// ===== C07：权限不足 / 依赖不可用 =====

describe("C07 权限不足与依赖不可用", () => {
  it("口径不可用：报「不可用」而不是「没有数据」", async () => {
    const card = normalizeAnswerCard(CHAT01_SAMPLE_RESPONSES.procurementA);
    const unavailable: AnswerCardModel = {
      ...(card as AnswerCardModel),
      state: "UNAVAILABLE",
      reason: "NO_BINDING",
      detail: "采购对象未绑定数据源",
    };
    renderWithProviders(<AnswerCard card={unavailable} />);
    expect(screen.getByTestId("answer-status-unavailable")).toBeTruthy();
    expect(screen.queryByTestId("answer-status-empty")).toBeNull();
  });

  it("样本请求失败：显示失败提示且不伪造卡片", async () => {
    sampleApi.getProcurementAnswerSample.mockRejectedValue(new Error("boom"));
    renderWithProviders(<AnswerSamplePanel enabled />);
    await waitFor(() => expect(screen.getByTestId("answer-status-timeout")).toBeTruthy());
    expect(screen.queryByTestId("answer-card")).toBeNull();
  });

  it("样本未启用：面板完全不渲染", async () => {
    renderWithProviders(<AnswerSamplePanel enabled={false} />);
    expect(screen.queryByTestId("answer-sample-panel")).toBeNull();
  });
});

// ===== C06：新问题先返回，旧流随后结束 =====

describe("C06 跨模块联验", () => {
  it("旧流后到的结果不覆盖新卡片", async () => {
    // 在途流被新请求取代后，迟到的帧必须被丢弃（store 的代次锁 streamGen）。
    const slow = deferredHandlers();
    chatApi.sendMessageStream.mockImplementation(
      async (_payload: unknown, handlers: StreamEventHandlers) => {
        slow.handlers = handlers;
      },
    );

    useChatStore.getState().setDatasourceId(1);
    void useChatStore.getState().sendMessage("第一个问题", true);
    await waitFor(() => expect(slow.handlers).toBeTruthy());

    // 切数据源 = 新会话（= 用户已经转到别的问题上）：在途流就此失权。
    useChatStore.getState().setDatasourceId(2);

    // 旧流随后才到：token / done 都不得写进任何卡片。
    slow.handlers?.onToken?.("旧问题的答案");
    slow.handlers?.onDone?.({ tokensUsed: 1, cost: 0, modelName: "m", executionId: "exec-old" });

    const messages = useChatStore.getState().messages;
    expect(messages.some((message) => message.content.includes("旧问题的答案"))).toBe(false);
    expect(
      messages.some((message) => message.executionId === "exec-old"),
    ).toBe(false);
  });
});
