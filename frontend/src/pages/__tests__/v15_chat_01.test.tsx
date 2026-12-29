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

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { i18n } from "../../i18n";
import { CHAT01_SAMPLE_RESPONSES } from "../../tests/fixtures/v15Chat01AnswerSamples";
import {
  V152_CANONICAL_CARD,
  V152_RUN_CARDS,
} from "../../tests/fixtures/v152Chat01RunCards";

const sampleApi = vi.hoisted(() => ({
  getAnswerSampleCapabilities: vi.fn(),
  getProcurementAnswerSample: vi.fn(),
  getProductionAnswerSample: vi.fn(),
}));
vi.mock("../../api/answerSamples", () => sampleApi);

const feedbackApi = vi.hoisted(() => ({ submitAnswerFeedback: vi.fn() }));
vi.mock("../../api/answerFeedback", () => feedbackApi);

const documentApi = vi.hoisted(() => ({ fetchDocumentSource: vi.fn() }));
vi.mock("../../api/document", () => documentApi);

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
import { useAuthStore } from "../../stores/authStore";
import { messagePatchFromRunRead } from "../../utils/runReadMessage";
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

/** 设置当前登录用户的授权组织（样本面板据此构造请求组织范围）。 */
function setUserOrganizations(organizations: string[]): void {
  useAuthStore.setState({
    user: {
      id: 1,
      username: "chat01-ab",
      displayName: "Chat01 AB",
      email: null,
      enabled: true,
      mustChangePassword: false,
      roles: ["analyst"],
      organizations,
      tenantId: "default",
      lastLoginAt: null,
    },
  });
}

/** 渲染样本面板并打开抽屉（样本仅在抽屉打开时按需加载）。 */
function renderOpenSamplePanel(): void {
  renderWithProviders(<AnswerSamplePanel enabled />);
  fireEvent.click(screen.getByTestId("answer-sample-open"));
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
  documentApi.fetchDocumentSource.mockResolvedValue({
    url: "blob:source",
    filename: "source",
    revoke: vi.fn(),
  });
  useChatStore.setState({ messages: [], loading: false });
  setUserOrganizations(["A", "B"]);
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
    renderOpenSamplePanel();
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());
    expect(screen.getByTestId("answer-metric-overdueLines").textContent).toContain("2");
    expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("60");
    expect(screen.getByTestId("answer-conclusion").textContent).toContain("共 2 行逾期未交");
  });

  it("追问甲 → 1 行 30 件；重置 → 回到 2 行 60 件", async () => {
    renderOpenSamplePanel();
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
    renderOpenSamplePanel();
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());

    fireEvent.click(screen.getByTestId("answer-sample-expand"));
    await waitFor(() =>
      expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("140"),
    );
    expect(screen.getByTestId("answer-metric-overdueLines").textContent).toContain("3");
    expect(screen.getByTestId("answer-total").textContent).toContain("3");
  });

  it("A+B 切回 A：140 → 60，旧范围的 B 明细不再出现", async () => {
    renderOpenSamplePanel();
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());

    fireEvent.click(screen.getByTestId("answer-sample-expand"));
    await waitFor(() =>
      expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("140"),
    );
    expect(
      within(screen.getByTestId("answer-card")).getByText(/组织：A、B/),
    ).toBeTruthy();

    fireEvent.click(screen.getByTestId("answer-sample-reset"));
    await waitFor(() =>
      expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("60"),
    );
    const card = within(screen.getByTestId("answer-card"));
    expect(screen.getByTestId("answer-metric-overdueLines").textContent).toContain("2");
    expect(screen.getByTestId("answer-total").textContent).toContain("2");
    // 旧范围标签不得残留。
    expect(card.getByText(/组织：A$/)).toBeTruthy();
    expect(card.queryByText(/A、B/)).toBeNull();
    const calls = sampleApi.getProcurementAnswerSample.mock.calls;
    const lastCall = calls[calls.length - 1]?.[0];
    expect(lastCall?.orgs).toEqual(["A"]);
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
    renderOpenSamplePanel();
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
    renderOpenSamplePanel();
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

  it("引用失权后点击：保留已获准的正文，且不显示任何摘要", async () => {
    documentApi.fetchDocumentSource.mockRejectedValue({ status: 403 });
    renderWithProviders(
      <MessageItem
        message={{
          id: "m-ev",
          role: "assistant",
          content: "这是已获准展示的回答正文",
          timestamp: 0,
          executionId: "exec-proc-a-001",
          applicationRun: V152_RUN_CARDS.procurementA,
        }}
      />,
    );
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());
    expect(screen.getByText("这是已获准展示的回答正文")).toBeTruthy();
    expect(screen.getByTestId("answer-evidence-item-policy")).toBeTruthy();
    expect(screen.queryByTestId("answer-evidence-content")).toBeNull();

    fireEvent.click(screen.getByText("打开"));
    await waitFor(() =>
      expect(screen.getByTestId("answer-evidence-forbidden")).toBeTruthy(),
    );
    // 附件不可用：获准文本仍在；已撤权内容不出现。
    expect(screen.getByText("这是已获准展示的回答正文")).toBeTruthy();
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
    renderOpenSamplePanel();
    await waitFor(() => expect(screen.getByTestId("answer-status-timeout")).toBeTruthy());
    expect(screen.queryByTestId("answer-card")).toBeNull();
  });

  it("样本未启用：面板完全不渲染", async () => {
    renderWithProviders(<AnswerSamplePanel enabled={false} />);
    expect(screen.queryByTestId("answer-sample-panel")).toBeNull();
  });

  it("样本请求 403（越权/失权）：显示失权横幅且不渲染卡片", async () => {
    sampleApi.getProcurementAnswerSample.mockRejectedValue({ status: 403 });
    renderOpenSamplePanel();
    await waitFor(() => expect(screen.getByTestId("answer-status-forbidden")).toBeTruthy());
    expect(screen.queryByTestId("answer-card")).toBeNull();
  });

  it("保留 #305 抽屉交互：默认收起且不自动取数，点入口才展开", async () => {
    renderWithProviders(<AnswerSamplePanel />);
    await waitFor(() => expect(screen.getByTestId("answer-sample-open")).toBeTruthy());
    // 抽屉内容常驻 DOM（forceRender）但默认未打开；样本按需加载 ⇒ 进入对话页不自动请求/不弹 403。
    expect(document.querySelector(".ant-drawer-open")).toBeNull();
    expect(sampleApi.getProcurementAnswerSample).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("answer-sample-open"));
    await waitFor(() =>
      expect(document.querySelector(".ant-drawer-open")).not.toBeNull(),
    );
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());
  });

  it("授权组织不含样本组织（如仅 procurement）：不请求 A/B，由服务端按授权范围返回", async () => {
    setUserOrganizations(["procurement"]);
    renderOpenSamplePanel();
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());
    const calls = sampleApi.getProcurementAnswerSample.mock.calls;
    const lastCall = calls[calls.length - 1]?.[0];
    expect(lastCall?.orgs).toEqual([]);
    expect(screen.queryByTestId("answer-sample-expand")).toBeNull();
    expect(screen.queryByTestId("answer-status-forbidden")).toBeNull();
  });

  it("仅授权 A：初始仅请求 A，不提供扩大到 A+B（避免越权）", async () => {
    setUserOrganizations(["A"]);
    renderOpenSamplePanel();
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());
    const calls = sampleApi.getProcurementAnswerSample.mock.calls;
    const lastCall = calls[calls.length - 1]?.[0];
    expect(lastCall?.orgs).toEqual(["A"]);
    expect(screen.queryByTestId("answer-sample-expand")).toBeNull();
  });
});

// ===== V1.5.2：真实消息卡片（样本关闭仍可展示）+ 显式降级标记 =====

describe("V1.5.2 真实回答卡片与样本隔离", () => {
  it("样本面板关闭时，真实消息仍展示回答卡片", async () => {
    renderWithProviders(
      <div>
        <AnswerSamplePanel enabled={false} />
        <MessageItem
          message={{
            id: "m-real",
            role: "assistant",
            content: "共 2 行逾期未交，合计 60 件",
            timestamp: 0,
            executionId: "exec-proc-a-001",
            applicationRun: V152_RUN_CARDS.procurementA,
          }}
        />
      </div>,
    );
    expect(screen.queryByTestId("answer-sample-panel")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());
    expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("60");
    expect(screen.getByTestId("answer-metric-overdueLines").textContent).toContain("2");
    expect(screen.queryByTestId("answer-degraded")).toBeNull();
  });

  it("真实运行降级（源过期 + 模型不可用）显示显式降级标记", async () => {
    renderWithProviders(
      <MessageItem
        message={{
          id: "m-degraded",
          role: "assistant",
          content: "共 1 行逾期未交",
          timestamp: 0,
          executionId: "exec-proc-degraded-001",
          applicationRun: V152_RUN_CARDS.procurementDegradedLlm,
        }}
      />,
    );
    await waitFor(() => expect(screen.getByTestId("answer-degraded")).toBeTruthy());
    const banner = screen.getByTestId("answer-degraded").textContent ?? "";
    expect(banner).toContain("SOURCE_STALE");
    expect(banner).toContain("LLM_UNAVAILABLE");
  });

  it("真实运行越界范围（SCOPE_VIOLATION）不渲染行/合计/引用", async () => {
    renderWithProviders(
      <MessageItem
        message={{
          id: "m-violation",
          role: "assistant",
          content: "回答正文",
          timestamp: 0,
          executionId: "exec-proc-violation-001",
          applicationRun: V152_RUN_CARDS.procurementScopeViolation,
        }}
      />,
    );
    await waitFor(() => expect(screen.getByTestId("answer-card")).toBeTruthy());
    expect(screen.getByTestId("answer-status-unavailable")).toBeTruthy();
    expect(screen.queryByTestId("answer-table")).toBeNull();
    expect(screen.queryByTestId("answer-metric-overdueQty")).toBeNull();
    expect(screen.queryByTestId("answer-evidence-item-policy")).toBeNull();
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

  it("错误后重试一次：只出现一张卡片，旧流迟到不覆盖，不重复用户问题", async () => {
    const old = deferredHandlers();
    chatApi.sendMessageStream.mockImplementationOnce(
      async (_payload: unknown, handlers: StreamEventHandlers) => {
        old.handlers = handlers;
        handlers.onError?.("模型服务暂时不可用");
      },
    );
    useChatStore.setState({
      datasourceId: 1,
      messages: [],
      loading: false,
      sessionId: "s-retry",
      error: null,
    });
    await useChatStore.getState().sendMessage("截至 12 月 14 日逾期未交多少件", true);
    const failed = useChatStore.getState().messages.find((m) => m.role === "assistant");
    expect(failed?.isError).toBe(true);

    chatApi.sendMessageStream.mockImplementationOnce(
      async (_payload: unknown, handlers: StreamEventHandlers) => {
        handlers.onToken?.("共 2 行逾期未交，合计 60 件");
        handlers.onDone?.({
          tokensUsed: 1,
          cost: 0,
          modelName: "m",
          executionId: "exec-proc-a-001",
          answerCard: V152_CANONICAL_CARD,
        });
      },
    );
    await useChatStore.getState().retryMessage(failed!.id);
    // 旧失败轮的迟到帧不得写进重试后的卡片。
    old.handlers?.onToken?.("旧流残留");
    old.handlers?.onDone?.({
      tokensUsed: 1,
      cost: 0,
      modelName: "m",
      executionId: "exec-old",
    });

    const messages = useChatStore.getState().messages;
    expect(messages).toHaveLength(2);
    const assistants = messages.filter((m) => m.role === "assistant");
    expect(assistants).toHaveLength(1);
    expect(assistants[0].isError).toBeFalsy();
    expect(assistants[0].executionId).toBe("exec-proc-a-001");
    expect(assistants[0].content).not.toContain("旧流残留");

    renderWithProviders(<MessageItem message={assistants[0]} />);
    expect(screen.getAllByTestId("answer-card")).toHaveLength(1);
    expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("60");
  });

  it("失败消息提供重试入口（点击回调一次）", () => {
    const onRetry = vi.fn();
    renderWithProviders(
      <MessageItem
        message={{
          id: "m-err",
          role: "assistant",
          content: "模型服务暂时不可用",
          timestamp: 0,
          isError: true,
        }}
        onRetry={onRetry}
      />,
    );
    fireEvent.click(screen.getByTestId("message-retry"));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});

// ===== CHAT-02 V1.5.2（A3）：真实回答的下钻入口（analysisTarget） =====

describe("CHAT-02 下钻入口 · MessageItem 接线", () => {
  it("服务端 analysisTarget ⇒ 回答卡片渲染下钻面板（真实答案可下钻）", () => {
    renderWithProviders(
      <MessageItem
        message={{
          id: "m-chat02-target",
          role: "assistant",
          content: "共 2 行逾期未交，合计 60 件",
          timestamp: 0,
          executionId: "exec-proc-a-001",
          answerCard: V152_CANONICAL_CARD,
          analysisTarget: {
            protocolVersion: "chat02-target/v1",
            source: "CHAT_KPI",
            objectCode: "PUR_ORDER_DETAIL",
            metricCode: "OVERDUE_LINES",
            executionId: "exec-proc-a-001",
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
          },
        }}
      />,
    );
    expect(screen.getByTestId("chat-analysis-panel")).toBeTruthy();
  });

  it("applicationRun（A1 runContract）⇒ 消费端契约派生目标并渲染面板", () => {
    renderWithProviders(
      <MessageItem
        message={{
          id: "m-chat02-run",
          role: "assistant",
          content: "共 2 行逾期未交，合计 60 件",
          timestamp: 0,
          executionId: "exec-proc-a-001",
          answerCard: V152_CANONICAL_CARD,
          applicationRun: {
            runId: "run-proc-a-001",
            executionId: "exec-proc-a-001",
            status: "SUCCEEDED",
            result: {
              ...V152_RUN_CARDS.procurementA.result,
              runContract: {
                objectCode: "PUR_ORDER_DETAIL",
                metricKey: "OVERDUE_LINES",
                semanticReleaseVersion: "2026.12.1",
              },
            },
          },
        }}
      />,
    );
    expect(screen.getByTestId("chat-analysis-panel")).toBeTruthy();
  });

  it("缺目标带 unavailableReason ⇒ 显示原因，不渲染空壳面板", () => {
    renderWithProviders(
      <MessageItem
        message={{
          id: "m-chat02-missing",
          role: "assistant",
          content: "共 2 行逾期未交，合计 60 件",
          timestamp: 0,
          answerCard: V152_CANONICAL_CARD,
          analysisTarget: {
            protocolVersion: "chat02-target/v1",
            objectCode: null,
            metricCode: null,
            unavailableReason: "LEGACY_MESSAGE_NO_EXECUTION",
          },
        }}
      />,
    );
    expect(screen.queryByTestId("chat-analysis-panel")).toBeNull();
    expect(
      screen.getByTestId("chat-analysis-target-unavailable").textContent,
    ).toContain("LEGACY_MESSAGE_NO_EXECUTION");
  });
});

describe("R2 真实运行消息 · A+B 140 切回 A 后不残留 B 行", () => {
  const contract = {
    objectCode: "PUR_ORDER_DETAIL",
    metricKey: "OVERDUE_LINES",
    semanticReleaseVersion: "2026.12.1",
  };
  function withContract(fixture: Record<string, unknown>) {
    const result = fixture.result as Record<string, unknown>;
    return { ...fixture, result: { ...result, runContract: contract } };
  }
  function renderMessage(message: Record<string, unknown>) {
    return render(
      <I18nextProvider i18n={i18n}>
        <ConfigProvider locale={zhCN}>
          <MemoryRouter>
            <MessageItem message={message as never} />
          </MemoryRouter>
        </ConfigProvider>
      </I18nextProvider>,
    );
  }

  it("A+B（140）→ A（60）：旧范围 B 行/140 不残留，证据保留", () => {
    const patchAb = messagePatchFromRunRead(
      withContract(V152_RUN_CARDS.procurementAB as unknown as Record<string, unknown>),
    );
    const patchA = messagePatchFromRunRead(
      withContract(V152_RUN_CARDS.procurementA as unknown as Record<string, unknown>),
    );
    const { rerender } = renderMessage({
      id: "m-r2-run",
      role: "assistant",
      content: "逾期未交明细",
      timestamp: 0,
      ...patchAb,
    });
    expect(screen.getByTestId("answer-metric-overdueLines").textContent).toContain("3");
    expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("140");
    expect(screen.getByText("2026-12-12")).toBeTruthy(); // B 行承诺日（D5）
    expect(screen.getAllByText("ont06_policy_v1.pdf").length).toBeGreaterThan(0);
    expect(screen.getByTestId("chat-analysis-panel")).toBeTruthy();

    rerender(
      <I18nextProvider i18n={i18n}>
        <ConfigProvider locale={zhCN}>
          <MemoryRouter>
            <MessageItem
              message={
                {
                  id: "m-r2-run",
                  role: "assistant",
                  content: "逾期未交明细",
                  timestamp: 0,
                  ...patchA,
                } as never
              }
            />
          </MemoryRouter>
        </ConfigProvider>
      </I18nextProvider>,
    );
    expect(screen.getByTestId("answer-metric-overdueLines").textContent).toContain("2");
    expect(screen.getByTestId("answer-metric-overdueQty").textContent).toContain("60");
    // 旧 B 行（D5 承诺日 2026-12-12）与 140 均不得残留
    expect(screen.queryByText("2026-12-12")).toBeNull();
    expect(screen.queryByText(/140/)).toBeNull();
  });

  it("遗留运行缺契约 ⇒ 卡片可读且显式说明缺目标原因（不渲染空壳面板）", () => {
    const legacy = V152_RUN_CARDS.procurementA as unknown as Record<string, unknown>;
    const patch = messagePatchFromRunRead(legacy);
    renderMessage({
      id: "m-r2-legacy",
      role: "assistant",
      content: "逾期未交明细",
      timestamp: 0,
      ...patch,
    });
    expect(screen.getByTestId("answer-card")).toBeTruthy();
    expect(screen.queryByTestId("chat-analysis-panel")).toBeNull();
    expect(
      screen.getByTestId("chat-analysis-target-unavailable").textContent,
    ).toContain("LEGACY_RUN_MISSING_CONTRACT");
  });
});
