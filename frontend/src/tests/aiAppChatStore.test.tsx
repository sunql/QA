/** APP-02 · 应用模式状态机与消息列表补充分支测试（store 级 + 组件级）。 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";

const appApi = vi.hoisted(() => ({
  listMyAiApplications: vi.fn(),
  resolveMyAiApplication: vi.fn(),
  createMyAiApplicationSession: vi.fn(),
  getMyAiApplicationSession: vi.fn(),
  queryMyAiApplication: vi.fn(),
  listMyAiApplicationSessions: vi.fn(),
  listMyAiApplicationRuns: vi.fn(),
  getMyAiApplicationRun: vi.fn(),
  getMyAiApplicationRunEvidence: vi.fn(),
}));
vi.mock("../api/aiApplications", () => appApi);

// L1：收藏 / 报告 / 下钻三个入口的**请求载荷**要能被核对（只替换被点的函数，
// 其余保持真实实现 ⇒ 不把整模块打成 0% 覆盖）。
const chatAnalysisApi = vi.hoisted(() => ({
  createChatFavorite: vi.fn(),
  createChatExport: vi.fn(),
  downloadChatExport: vi.fn(),
  drilldownChat: vi.fn(),
}));
vi.mock("../api/chatAnalysis", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/chatAnalysis")>();
  return { ...actual, ...chatAnalysisApi };
});

const answerFeedbackApi = vi.hoisted(() => ({ submitAnswerFeedback: vi.fn() }));
vi.mock("../api/answerFeedback", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/answerFeedback")>();
  return { ...actual, ...answerFeedbackApi };
});

import AiAppChatPanel from "../components/chat/AiAppChatPanel";
import AiAppHistoryPanel from "../components/chat/AiAppHistoryPanel";
import AiAppMessageList from "../components/chat/AiAppMessageList";
import { useAiAppChatStore } from "../stores/aiAppChatStore";
import { useAiAppDirectoryStore } from "../stores/aiAppDirectoryStore";
import { useAuthStore } from "../stores/authStore";
import { messagePatchFromRunRead } from "../utils/runReadMessage";
import { answerCardFromApplicationRun } from "../utils/answerRunCard";
import realRunRead from "./fixtures/aiAppRunRead.procurement.json";

const RESOLVE = {
  appKey: "proc",
  appName: "采购应用",
  versionNo: 2,
  manifestDigest: "digest-2",
  hitType: "STABLE",
  status: "ACTIVE",
  effectiveRoles: ["R1"],
  authorizedOrganizations: ["A"],
  semanticReleaseVersion: null,
  toolNames: [],
  citationIds: [],
  evaluationReportId: null,
};

const SESSION = {
  sessionId: "s-1",
  appKey: "proc",
  versionNo: 2,
  manifestDigest: "digest-2",
  hitType: "STABLE",
  principal: "u1",
  roles: ["R1"],
  organizations: ["A"],
  status: "ACTIVE",
  createdTime: "2026-12-27T00:00:00+00:00",
};

function run(overrides: Record<string, unknown> = {}) {
  return {
    runId: "r-1",
    executionId: "e-1",
    sessionId: "s-1",
    appKey: "proc",
    versionNo: 2,
    manifestDigest: "digest-2",
    status: "SUCCEEDED",
    question: "问题",
    result: {
      answer: { answerStatus: "OK", answer: "服务端答案" },
      runContract: { degradation: { degraded: false, reasons: [], known: true } },
    },
    evidenceLocator: null,
    errorCode: null,
    errorMessage: null,
    createdTime: "2026-12-27T00:00:01+00:00",
    finishedTime: null,
    ...overrides,
  };
}

function seedReady() {
  appApi.resolveMyAiApplication.mockResolvedValue(RESOLVE);
  appApi.createMyAiApplicationSession.mockResolvedValue(SESSION);
  appApi.queryMyAiApplication.mockResolvedValue(run());
  appApi.getMyAiApplicationRunEvidence.mockResolvedValue({
    runId: "r-1",
    executionId: "e-1",
    appKey: "proc",
    versionNo: 2,
    manifestDigest: "digest-2",
    evidenceLocator: {},
    citations: [],
  });
  appApi.listMyAiApplicationSessions.mockResolvedValue({
    items: [],
    total: 0,
    limit: 20,
    offset: 0,
  });
  appApi.listMyAiApplicationRuns.mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 });
}

describe("APP-02 aiAppChatStore 补充分支", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({
      token: "t",
      user: { id: 1, username: "u1", organizations: ["A"] } as never,
      mustChangePassword: false,
    });
    useAiAppDirectoryStore.getState().reset();
    useAiAppChatStore.getState().reset();
  });

  it("证据查询非权限失败不阻塞回答展示（不伪造引用）", async () => {
    seedReady();
    appApi.getMyAiApplicationRunEvidence.mockRejectedValueOnce({
      status: 500,
      message: "证据服务异常",
    });
    await useAiAppChatStore.getState().selectApp("proc");
    await useAiAppChatStore.getState().send("问题");
    const state = useAiAppChatStore.getState();
    const assistant = state.messages.find((m) => m.role === "assistant");
    expect(assistant?.content).toBe("服务端答案");
    expect(assistant?.citations).toBeUndefined();
    expect(state.loading).toBe(false);
  });

  it("查询返回版本与当前应用不一致时以服务端实际结果为准并提示", async () => {
    seedReady();
    appApi.queryMyAiApplication.mockResolvedValueOnce(
      run({ versionNo: 3, manifestDigest: "digest-3" }),
    );
    await useAiAppChatStore.getState().selectApp("proc");
    await useAiAppChatStore.getState().send("问题");
    const state = useAiAppChatStore.getState();
    expect(state.app?.versionNo).toBe(3);
    expect(state.notice).toContain("v2 → v3");
    expect(state.messages.find((m) => m.role === "assistant")?.versionNo).toBe(3);
  });

  it("恢复时遇到非权限系统错误给出错误态；遇到撤权清空并不可用", async () => {
    seedReady();
    await useAiAppChatStore.getState().selectApp("proc");
    appApi.getMyAiApplicationSession.mockRejectedValueOnce({
      status: 500,
      message: "恢复服务异常",
    });
    await useAiAppChatStore.getState().restoreSession("s-x");
    expect(useAiAppChatStore.getState().error).toBe("恢复服务异常");
    expect(useAiAppChatStore.getState().restoring).toBe(false);

    appApi.getMyAiApplicationSession.mockRejectedValueOnce({
      status: 403,
      details: { code: "APPLICATION_NOT_AUTHORIZED" },
      message: "无权",
    });
    await useAiAppChatStore.getState().restoreSession("s-y");
    expect(useAiAppChatStore.getState().status).toBe("unavailable");
    expect(useAiAppChatStore.getState().messages).toEqual([]);
  });

  it("恢复空运行会话保持空消息且不新增运行", async () => {
    seedReady();
    appApi.getMyAiApplicationSession.mockResolvedValueOnce({ ...SESSION, sessionId: "s-empty" });
    appApi.listMyAiApplicationRuns.mockResolvedValueOnce({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    });
    await useAiAppChatStore.getState().selectApp("proc");
    await useAiAppChatStore.getState().restoreSession("s-empty");
    expect(useAiAppChatStore.getState().messages).toEqual([]);
    expect(useAiAppChatStore.getState().restoring).toBe(false);
    expect(useAiAppChatStore.getState().sessionId).toBe("s-empty");
    expect(appApi.queryMyAiApplication).not.toHaveBeenCalled();
    expect(appApi.createMyAiApplicationSession).not.toHaveBeenCalled();
  });

  it("历史加载失败（系统错误 / 撤权）与显式重试", async () => {
    seedReady();
    await useAiAppChatStore.getState().selectApp("proc");
    appApi.listMyAiApplicationSessions.mockRejectedValueOnce({
      status: 500,
      message: "历史加载异常",
    });
    await useAiAppChatStore.getState().loadHistory();
    expect(useAiAppChatStore.getState().historyError).toBe("历史加载异常");
    expect(useAiAppChatStore.getState().historyLoading).toBe(false);

    appApi.listMyAiApplicationSessions.mockResolvedValueOnce({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });
    await useAiAppChatStore.getState().loadHistory();
    expect(useAiAppChatStore.getState().historyError).toBeNull();

    appApi.listMyAiApplicationSessions.mockRejectedValueOnce({
      status: 403,
      details: { code: "APPLICATION_NOT_AUTHORIZED" },
      message: "无权",
    });
    await useAiAppChatStore.getState().loadHistory();
    expect(useAiAppChatStore.getState().status).toBe("unavailable");
  });

  it("结果不明恢复也失败时落入显式错误（不重复 POST）", async () => {
    seedReady();
    await useAiAppChatStore.getState().selectApp("proc");
    appApi.queryMyAiApplication.mockRejectedValueOnce({ status: 0, message: "网络异常" });
    appApi.listMyAiApplicationRuns.mockRejectedValueOnce({ status: 500, message: "索引异常" });
    await useAiAppChatStore.getState().send("问题");
    expect(appApi.queryMyAiApplication).toHaveBeenCalledTimes(1);
    const last = useAiAppChatStore.getState().messages.filter((m) => m.role === "assistant").pop();
    expect(last?.isError).toBe(true);
    expect(useAiAppChatStore.getState().loading).toBe(false);
  });

  it("消息列表：无回答无状态显示明确兜底；恢复中/恢复错误/空消息错误态可渲染", () => {
    const { rerender } = render(
      <ConfigProvider locale={zhCN}>
        <AiAppMessageList
          messages={[
            {
              id: "a1",
              role: "assistant",
              content: "",
              answerStatus: null,
              errorCode: null,
              errorMessage: null,
            },
          ]}
          restoring={false}
          restoreErrorCode={null}
          error={null}
          onNewSession={vi.fn()}
        />
      </ConfigProvider>,
    );
    expect(screen.getByText("服务端未返回可展示的回答")).toBeInTheDocument();

    rerender(
      <ConfigProvider locale={zhCN}>
        <AiAppMessageList
          messages={[]}
          restoring
          restoreErrorCode={null}
          error={null}
          onNewSession={vi.fn()}
        />
      </ConfigProvider>,
    );
    expect(screen.getByText("正在加载应用…")).toBeInTheDocument();

    rerender(
      <ConfigProvider locale={zhCN}>
        <AiAppMessageList
          messages={[]}
          restoring={false}
          restoreErrorCode={null}
          error="恢复服务异常"
          onNewSession={vi.fn()}
        />
      </ConfigProvider>,
    );
    expect(screen.getByText("恢复失败，请重试")).toBeInTheDocument();
    expect(screen.getByText("恢复服务异常")).toBeInTheDocument();
  });

  it("应用输入面板：空问题/加载中不发送；Enter 提交且清空输入", async () => {
    const onSend = vi.fn();
    const { rerender } = render(
      <ConfigProvider locale={zhCN}>
        <AiAppChatPanel loading={false} onSend={onSend} />
      </ConfigProvider>,
    );
    fireEvent.click(screen.getByTestId("ai-app-send"));
    expect(onSend).not.toHaveBeenCalled();

    rerender(
      <ConfigProvider locale={zhCN}>
        <AiAppChatPanel loading onSend={onSend} />
      </ConfigProvider>,
    );
    const input = screen.getByPlaceholderText("向当前应用提问…");
    fireEvent.change(input, { target: { value: "问题" } });
    fireEvent.click(screen.getByTestId("ai-app-send"));
    expect(onSend).not.toHaveBeenCalled();

    rerender(
      <ConfigProvider locale={zhCN}>
        <AiAppChatPanel loading={false} onSend={onSend} />
      </ConfigProvider>,
    );
    const activeInput = screen.getByPlaceholderText("向当前应用提问…");
    fireEvent.change(activeInput, { target: { value: "回车问题" } });
    fireEvent.keyDown(activeInput, { key: "Enter", keyCode: 13, which: 13 });
    expect(onSend).toHaveBeenCalledWith("回车问题");
    expect((activeInput as HTMLTextAreaElement).value).toBe("");
  });

  it("历史面板渲染错误态与加载态", () => {
    const { rerender } = render(
      <ConfigProvider locale={zhCN}>
        <AiAppHistoryPanel
          sessions={[]}
          total={0}
          loading
          error={null}
          currentSessionId={null}
          onRestore={vi.fn()}
          onLoadMore={vi.fn()}
          onRetry={vi.fn()}
        />
      </ConfigProvider>,
    );
    expect(screen.getByText("正在加载应用…")).toBeInTheDocument();

    rerender(
      <ConfigProvider locale={zhCN}>
        <AiAppHistoryPanel
          sessions={[]}
          total={0}
          loading={false}
          error="历史加载异常"
          currentSessionId={null}
          onRestore={vi.fn()}
          onLoadMore={vi.fn()}
          onRetry={vi.fn()}
        />
      </ConfigProvider>,
    );
    expect(screen.getByText("历史会话加载失败")).toBeInTheDocument();
    expect(screen.getByText("历史加载异常")).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// L1 · A3 与 A6 串行接线：真实 RunRead ⇒ 受权卡片（应用视图与通用页面**分开**）
// ---------------------------------------------------------------------------

describe("L1 应用模式受权卡片接线（真实 RunRead 输入）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({
      token: "t",
      user: { id: 1, username: "u1", organizations: ["A"] } as never,
      mustChangePassword: false,
    });
    useAiAppDirectoryStore.getState().reset();
    useAiAppChatStore.getState().reset();
    chatAnalysisApi.createChatFavorite.mockResolvedValue({ id: 7, title: "t" });
    chatAnalysisApi.createChatExport.mockResolvedValue({ id: 8, title: "t" });
    chatAnalysisApi.downloadChatExport.mockResolvedValue(new Blob(["x"]));
    chatAnalysisApi.drilldownChat.mockResolvedValue({
      state: "READY",
      rows: [],
      total: 0,
      warnings: [],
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
    });
    answerFeedbackApi.submitAnswerFeedback.mockResolvedValue({ id: 1 });
  });

  it("messagePatchFromRunRead 能把真实 RunRead 送到受权卡片（不再零调用）", () => {
    const patch = messagePatchFromRunRead(realRunRead);
    expect(patch).not.toBeNull();
    expect(patch?.applicationRun).toBeTruthy();
    expect(patch?.executionId).toBe(realRunRead.executionId);
    // 目标来自服务端 runContract（不是从文本猜数字）
    expect(patch?.analysisTarget?.objectCode).toBe("PO");
    expect(patch?.analysisTarget?.metricCode).toBe("PROCUREMENT_OVERDUE_LINES");
    expect(patch?.analysisTarget?.runId).toBe(realRunRead.runId);
    expect(patch?.analysisTarget?.executionId).toBe(realRunRead.executionId);
    expect(patch?.analysisTarget?.question).toBe(realRunRead.question);

    // 受权卡片能从同一个 RunRead 派生（数字逐字来自服务端）
    const card = answerCardFromApplicationRun(patch?.applicationRun, patch?.executionId);
    expect(card?.state).toBe("READY");
    expect(card?.metrics.find((item) => item.key === "overdueLines")?.value).toBe(2);
    expect(card?.metrics.find((item) => item.key === "overdueQty")?.value).toBe(60);
    expect(card?.rows.map((row) => row.rowKey)).toEqual(["A:PO01:10", "A:PO04:10"]);
  });

  it("新答路径：助手消息带 RunRead、会话号与下钻目标", async () => {
    seedReady();
    appApi.queryMyAiApplication.mockResolvedValue(realRunRead);
    await useAiAppChatStore.getState().selectApp("proc");
    await useAiAppChatStore.getState().send("问题");
    const assistant = useAiAppChatStore
      .getState()
      .messages.find((m) => m.role === "assistant");
    expect(assistant?.applicationRun).toBeTruthy();
    expect(assistant?.analysisTarget?.runId).toBe(realRunRead.runId);
    expect(assistant?.analysisTarget?.executionId).toBe(realRunRead.executionId);
    expect(assistant?.sessionId).toBe("s-1");
  });

  it("历史路径：恢复出来的助手消息同样能到达受权卡片", async () => {
    seedReady();
    appApi.getMyAiApplicationSession.mockResolvedValueOnce({ ...SESSION, sessionId: "s-2" });
    appApi.listMyAiApplicationRuns.mockResolvedValueOnce({
      items: [{ runId: realRunRead.runId }],
      total: 1,
      limit: 50,
      offset: 0,
    });
    appApi.getMyAiApplicationRun.mockResolvedValueOnce(realRunRead);
    await useAiAppChatStore.getState().selectApp("proc");
    await useAiAppChatStore.getState().restoreSession("s-2");
    const assistant = useAiAppChatStore
      .getState()
      .messages.find((m) => m.role === "assistant");
    expect(assistant?.applicationRun).toBeTruthy();
    expect(assistant?.analysisTarget?.runId).toBe(realRunRead.runId);
    expect(assistant?.sessionId).toBe("s-2");
  });

  it("应用视图渲染受权卡片：下钻 / 收藏 / 报告 / 反馈取同一运行关联", async () => {
    seedReady();
    appApi.queryMyAiApplication.mockResolvedValue(realRunRead);
    await useAiAppChatStore.getState().selectApp("proc");
    await useAiAppChatStore.getState().send("问题");
    const assistant = useAiAppChatStore
      .getState()
      .messages.find((m) => m.role === "assistant");
    expect(assistant).toBeTruthy();

    render(
      <ConfigProvider locale={zhCN}>
        <AiAppMessageList
          messages={[assistant!]}
          restoring={false}
          restoreErrorCode={null}
          error={null}
          onNewSession={vi.fn()}
        />
      </ConfigProvider>,
    );

    // 受权卡片确实渲染了（应用视图自带，**不靠**通用 MessageList 通过）
    expect(screen.getByTestId("answer-card")).toBeInTheDocument();
    // 下钻 + 收藏 + 报告三入口在同一张卡里
    expect(screen.getByTestId("chat-analysis-panel")).toBeInTheDocument();

    // 收藏：带**同一个运行号**
    fireEvent.click(screen.getByText("收藏本次筛选"));
    await waitFor(() =>
      expect(chatAnalysisApi.createChatFavorite).toHaveBeenCalledTimes(1),
    );
    const favoriteArg = chatAnalysisApi.createChatFavorite.mock.calls[0][0];
    expect(favoriteArg.runId).toBe(realRunRead.runId);
    expect(favoriteArg.objectCode).toBe("PO");
    expect(favoriteArg.question).toBe(realRunRead.question);

    // 报告：带**同一个运行号**（等上一次的忙碌态结束再点）
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "导出分析报告" })).toBeEnabled(),
    );
    fireEvent.click(screen.getByText("导出分析报告"));
    await waitFor(() =>
      expect(chatAnalysisApi.createChatExport).toHaveBeenCalledTimes(1),
    );
    const exportArg = chatAnalysisApi.createChatExport.mock.calls[0][0];
    expect(exportArg.runId).toBe(realRunRead.runId);
    expect(exportArg.format).toBe("report");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "导出分析报告" })).toBeEnabled(),
    );

    // 下钻：带**同一个运行号 / 执行号 / 目标**（由服务端运行契约给出）
    fireEvent.click(screen.getByText("查看明细"));
    await waitFor(() =>
      expect(chatAnalysisApi.drilldownChat).toHaveBeenCalledTimes(1),
    );
    const drillArg = chatAnalysisApi.drilldownChat.mock.calls[0][0];
    expect(drillArg.runId).toBe(realRunRead.runId);
    expect(drillArg.executionId).toBe(realRunRead.executionId);
    expect(drillArg.objectCode).toBe("PO");
    expect(drillArg.metricCode).toBe("PROCUREMENT_OVERDUE_LINES");
    expect(drillArg.question).toBe(realRunRead.question);

    // 反馈：带**同一个执行号**
    expect(screen.getByTestId("answer-feedback")).toBeInTheDocument();
    expect(screen.getByTestId("answer-feedback-execution")).toHaveTextContent(
      realRunRead.executionId,
    );
    fireEvent.click(screen.getByTestId("answer-feedback-up"));
    const feedbackSubmit = await screen.findByTestId("answer-feedback-submit");
    fireEvent.click(feedbackSubmit);
    await waitFor(() =>
      expect(answerFeedbackApi.submitAnswerFeedback).toHaveBeenCalledTimes(1),
    );
    const feedbackArg = answerFeedbackApi.submitAnswerFeedback.mock.calls[0][0];
    expect(feedbackArg.executionId).toBe(realRunRead.executionId);
    expect(feedbackArg.sessionId).toBe("s-1");
  });

  it("缺目标时给显式原因，不猜默认对象 / 不从文本猜数字", () => {
    // 服务端 RunRead 有回答文本与运行号，但缺运行契约（无 objectCode/metricKey）
    const noContractRun = {
      ...realRunRead,
      result: {
        answer: { answerStatus: "OK", answer: "逾期共 2 行（文本里的数字不可点）" },
        organizationCodes: ["A"],
      },
    };
    render(
      <ConfigProvider locale={zhCN}>
        <AiAppMessageList
          messages={[
            {
              id: "a-nocontract",
              role: "assistant",
              content: "逾期共 2 行（文本里的数字不可点）",
              question: "A 组织当前逾期未交行",
              applicationRun: noContractRun,
              analysisTarget: messagePatchFromRunRead(noContractRun)?.analysisTarget ?? null,
              executionId: noContractRun.executionId,
            },
          ]}
          restoring={false}
          restoreErrorCode={null}
          error={null}
          onNewSession={vi.fn()}
        />
      </ConfigProvider>,
    );
    // 不给可点下钻按钮，只给显式原因（不猜默认对象）
    expect(screen.getByTestId("answer-card")).toBeInTheDocument();
    expect(screen.queryByTestId("chat-analysis-panel")).not.toBeInTheDocument();
    expect(screen.getByTestId("chat-analysis-target-unavailable")).toHaveTextContent(
      "LEGACY_RUN_MISSING_CONTRACT",
    );
  });

  it("没有 RunRead 时不套空卡（纯文本消息保持可读）", () => {
    render(
      <ConfigProvider locale={zhCN}>
        <AiAppMessageList
          messages={[{ id: "a1", role: "assistant", content: "服务端答案" }]}
          restoring={false}
          restoreErrorCode={null}
          error={null}
          onNewSession={vi.fn()}
        />
      </ConfigProvider>,
    );
    expect(screen.queryByTestId("answer-card")).not.toBeInTheDocument();
    expect(screen.getByText("服务端答案")).toBeInTheDocument();
  });
});
