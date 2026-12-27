/** APP-02 · 已发布应用入口与智能问答贯通（V1.5.2 第二批 · R6–R9）。
 *
 * 覆盖：普通用户目录（首页卡片）、/chat 模式切换与深链、应用模式独立调度
 * （resolve → sessions → query，不伪造数据源 / 不同用通用 SSE）、双击只建一次会、
 * 查询结果不明按运行索引恢复不重复 POST、历史恢复只读不新增运行、版本失效显式
 * 新建、撤权/不可用提示与返回通用问答、开关关闭隐藏入口、账号切换清缓存、
 * 请求代次作废迟到回包、版本变化提示。
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";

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
vi.mock("../../api/aiApplications", () => appApi);

const chatApi = vi.hoisted(() => ({
  sendMessage: vi.fn(),
  sendMessageStream: vi.fn(),
  getSuggestions: vi.fn().mockResolvedValue([]),
  fetchHypotheses: vi.fn().mockResolvedValue([]),
  resumeMultiStepRun: vi.fn(),
}));
vi.mock("../../api/chat", () => chatApi);

const chatHistoryApi = vi.hoisted(() => ({
  exportSessionPdf: vi.fn(),
  listChatSessions: vi.fn().mockResolvedValue([]),
  loadSessionMessages: vi.fn().mockResolvedValue({ sessionId: "s", messages: [] }),
  deleteSessionHistory: vi.fn(),
}));
vi.mock("../../api/chatHistory", () => chatHistoryApi);

vi.mock("../../api/datasource", () => ({
  listDataSources: vi.fn().mockResolvedValue([]),
}));
vi.mock("../../api/modelConfig", () => ({ listModels: vi.fn().mockResolvedValue([]) }));
vi.mock("../../api/document", () => ({ searchDocumentsQa: vi.fn() }));
vi.mock("../../api/answerSamples", () => ({
  getAnswerSampleCapabilities: vi.fn().mockResolvedValue({ enabled: false, datasets: [] }),
  getProcurementAnswerSample: vi.fn(),
  getProductionAnswerSample: vi.fn(),
}));
vi.mock("../../utils/collectExportCharts", () => ({
  collectExportCharts: vi.fn().mockResolvedValue([]),
}));

import HomeMyApplicationsCard from "../../components/home/HomeMyApplicationsCard";
import ChatPage from "../ChatPage";
import { useAuthStore } from "../../stores/authStore";
import { useAiAppDirectoryStore } from "../../stores/aiAppDirectoryStore";
import { useAiAppChatStore } from "../../stores/aiAppChatStore";
import { useChatStore } from "../../stores/chatStore";
import { notifyUserSwitch } from "../../stores/userSwitch";

const USER_A = {
  id: 11,
  username: "p108-proc",
  displayName: "采购甲",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["P108_PROC_VIEWER"],
  organizations: ["A"],
  tenantId: "default",
  lastLoginAt: null,
};

const ITEM = {
  appKey: "procurement-readonly",
  appName: "采购只读问答",
  versionNo: 2,
  description: "采购只读说明",
};

const RESOLVE = {
  appKey: "procurement-readonly",
  appName: "采购只读问答",
  versionNo: 2,
  manifestDigest: "digest-2",
  hitType: "STABLE",
  status: "ACTIVE",
  effectiveRoles: ["P108_PROC_VIEWER"],
  authorizedOrganizations: ["A"],
  semanticReleaseVersion: "2026.12.1",
  toolNames: [],
  citationIds: ["c1"],
  evaluationReportId: "EVAL-1",
};

const SESSION = {
  sessionId: "s-1",
  appKey: "procurement-readonly",
  versionNo: 2,
  manifestDigest: "digest-2",
  hitType: "STABLE",
  principal: "p108-proc",
  roles: ["P108_PROC_VIEWER"],
  organizations: ["A"],
  status: "ACTIVE",
  createdTime: "2026-12-27T09:00:00+00:00",
};

function makeRun(overrides: Record<string, unknown> = {}) {
  return {
    runId: "r-1",
    executionId: "e-1",
    sessionId: "s-1",
    appKey: "procurement-readonly",
    versionNo: 2,
    manifestDigest: "digest-2",
    status: "SUCCEEDED",
    question: "哪些订单逾期？",
    result: {
      answer: { answerStatus: "OK", answer: "逾期共 2 行，详见条款证据。" },
      runContract: {
        contractVersion: "int04-run-contract-v1",
        unknown: false,
        degradation: { degraded: true, reasons: ["UNIFIED_QUERY_NOT_BOUND"], known: true },
      },
    },
    evidenceLocator: { runId: "r-1" },
    errorCode: null,
    errorMessage: null,
    createdTime: "2026-12-27T09:00:01+00:00",
    finishedTime: "2026-12-27T09:00:02+00:00",
    ...overrides,
  };
}

const EVIDENCE = {
  runId: "r-1",
  executionId: "e-1",
  appKey: "procurement-readonly",
  versionNo: 2,
  manifestDigest: "digest-2",
  evidenceLocator: { runId: "r-1" },
  citations: [
    {
      citationId: "c1",
      snapshotId: "snap-1",
      documentId: "policy.pdf",
      versionId: "v1",
      locator: "page:1",
      text: "逾期判定条款正文",
    },
  ],
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function LocationProbe(): JSX.Element {
  const location = useLocation();
  return <div data-testid="location-probe">{`${location.pathname}${location.search}`}</div>;
}

function wrap(ui: JSX.Element, initial = "/home") {
  return render(
    <ConfigProvider locale={zhCN}>
      <MemoryRouter initialEntries={[initial]}>
        <Routes>
          <Route path="/home" element={ui} />
          <Route path="/chat" element={<><ChatPage /><LocationProbe /></>} />
        </Routes>
      </MemoryRouter>
    </ConfigProvider>,
  );
}

function renderChat(initial = "/chat?appKey=procurement-readonly") {
  return wrap(<ChatPage />, initial);
}

function seedDirectory(items = [ITEM], total = items.length) {
  appApi.listMyAiApplications.mockResolvedValue({ items, total, limit: 100, offset: 0 });
}

function seedAppReady() {
  seedDirectory();
  appApi.resolveMyAiApplication.mockResolvedValue(RESOLVE);
  appApi.createMyAiApplicationSession.mockResolvedValue(SESSION);
  appApi.queryMyAiApplication.mockResolvedValue(makeRun());
  appApi.getMyAiApplicationRunEvidence.mockResolvedValue(EVIDENCE);
  appApi.listMyAiApplicationSessions.mockResolvedValue({
    items: [],
    total: 0,
    limit: 20,
    offset: 0,
  });
  appApi.listMyAiApplicationRuns.mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 });
}

describe("APP-02 已发布应用入口与智能问答贯通", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    useAuthStore.setState({ token: "token-a", user: USER_A as never, mustChangePassword: false });
    useAiAppDirectoryStore.getState().reset();
    useAiAppChatStore.getState().reset();
    useChatStore.setState({
      messages: [],
      sessionId: "s-general",
      loading: false,
      datasourceId: null,
      error: null,
      channel: "chat",
      sessions: [],
      sessionsError: null,
      historyPanelOpen: false,
    });
  });

  // -------------------------------------------------------------------------
  // R8 首页入口
  // -------------------------------------------------------------------------
  it("R8 首页展示获准应用卡片，点击与键盘均可进入深链", async () => {
    seedDirectory();
    const user = userEvent.setup();
    wrap(<HomeMyApplicationsCard />);

    const card = await screen.findByTestId("home-my-app-procurement-readonly");
    expect(card).toHaveTextContent("采购只读问答");
    expect(card).toHaveTextContent("采购只读说明");
    expect(card).toHaveTextContent("版本 v2");

    const enter = screen.getByRole("button", { name: /进入应用 采购只读问答/ });
    enter.focus();
    await user.keyboard("{Enter}");
    await waitFor(() =>
      expect(screen.getByTestId("location-probe").textContent).toBe(
        "/chat?appKey=procurement-readonly",
      ),
    );
  });

  it("R8 首页空态、失败重试与权限拒绝（403）均不泄露详情", async () => {
    appApi.listMyAiApplications.mockResolvedValueOnce({ items: [], total: 0, limit: 100, offset: 0 });
    const emptyView = wrap(<HomeMyApplicationsCard />);
    expect(await screen.findByText("暂无可用应用")).toBeInTheDocument();
    emptyView.unmount();
    useAiAppDirectoryStore.getState().reset();

    appApi.listMyAiApplications.mockRejectedValueOnce({ status: 500, message: "系统错误" });
    const retryView = wrap(<HomeMyApplicationsCard />);
    expect(await screen.findByText("应用加载失败，请重试")).toBeInTheDocument();
    seedDirectory();
    fireEvent.click(screen.getByRole("button", { name: /重\s*试/ }));
    expect(
      await screen.findByTestId("home-my-app-procurement-readonly"),
    ).toBeInTheDocument();
    expect(appApi.listMyAiApplications).toHaveBeenCalledTimes(3);
    retryView.unmount();
    useAiAppDirectoryStore.getState().reset();

    // 开关关闭（404）⇒ 隐藏入口
    appApi.listMyAiApplications.mockRejectedValueOnce({ status: 404, message: "未启用" });
    wrap(<HomeMyApplicationsCard />);
    await waitFor(() => expect(appApi.listMyAiApplications).toHaveBeenCalled());
    expect(screen.queryByTestId("home-my-apps-card")).not.toBeInTheDocument();
  });

  // -------------------------------------------------------------------------
  // R7 应用选择与问答调度
  // -------------------------------------------------------------------------
  it("R7 深链进入应用：显示名称/范围，隐藏数据源与模型；提交走 resolve→sessions→query", async () => {
    seedAppReady();
    const user = userEvent.setup();
    renderChat();

    await waitFor(() => expect(screen.getByTestId("ai-app-version")).toHaveTextContent("版本 v2"));
    expect(screen.getByText(/当前范围：A/)).toBeInTheDocument();
    expect(screen.queryByText("选择数据源")).not.toBeInTheDocument();
    expect(screen.queryByText("选择模型")).not.toBeInTheDocument();
    // 仅在用户实际发起会话时创建：进入页面不创建会话
    expect(appApi.createMyAiApplicationSession).not.toHaveBeenCalled();
    expect(appApi.queryMyAiApplication).not.toHaveBeenCalled();

    await user.type(screen.getByPlaceholderText("向当前应用提问…"), "哪些订单逾期？");
    await user.click(screen.getByTestId("ai-app-send"));

    expect(await screen.findByText("逾期共 2 行，详见条款证据。")).toBeInTheDocument();
    expect(screen.getByText("逾期判定条款正文")).toBeInTheDocument();
    expect(screen.getAllByText(/版本 v2/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/运行号 r-1/)).toBeInTheDocument();
    expect(screen.getByText(/降级：UNIFIED_QUERY_NOT_BOUND/)).toBeInTheDocument();
    expect(appApi.resolveMyAiApplication).toHaveBeenCalledWith(
      "procurement-readonly",
      expect.objectContaining({ signal: expect.anything() }),
    );
    expect(appApi.createMyAiApplicationSession).toHaveBeenCalledTimes(1);
    const queryCall = appApi.queryMyAiApplication.mock.calls[0];
    expect(queryCall[0]).toBe("procurement-readonly");
    expect(queryCall[1]).toEqual({
      sessionId: "s-1",
      question: "哪些订单逾期？",
      filters: {},
      parameters: {},
    });
    expect(queryCall[1]).not.toHaveProperty("modelId");
    expect(queryCall[1]).not.toHaveProperty("versionNo");
    // 不走通用问答端点
    expect(chatApi.sendMessageStream).not.toHaveBeenCalled();
    expect(chatApi.sendMessage).not.toHaveBeenCalled();
    // 不制造可点击下钻入口：本 RunRead 的运行契约缺 objectCode / metricKey
    // ⇒ 只给显式原因，不给可点入口（服务端给了契约才有可点入口，
    // 见 A4 · L1「真实 RunRead ⇒ 受权卡片」用例）。
    expect(screen.queryByRole("button", { name: "查看明细" })).not.toBeInTheDocument();
    expect(screen.getByTestId("chat-analysis-target-unavailable")).toHaveTextContent(
      "LEGACY_RUN_MISSING_CONTRACT",
    );
  });

  it("R7 双击/并发发送只建一次会话、只发一次查询", async () => {
    seedAppReady();
    await useAiAppChatStore.getState().selectApp("procurement-readonly");
    const first = useAiAppChatStore.getState().send("哪些订单逾期？");
    const second = useAiAppChatStore.getState().send("哪些订单逾期？");
    await Promise.all([first, second]);
    expect(appApi.createMyAiApplicationSession).toHaveBeenCalledTimes(1);
    expect(appApi.queryMyAiApplication).toHaveBeenCalledTimes(1);
    expect(useAiAppChatStore.getState().messages.filter((m) => m.role === "assistant")).toHaveLength(1);
  });

  it("R7 查询结果不明时按运行索引读取已知运行（不重复 POST）；失败不改走通用问答", async () => {
    seedAppReady();
    await useAiAppChatStore.getState().selectApp("procurement-readonly");
    appApi.queryMyAiApplication.mockRejectedValueOnce({ status: 0, message: "网络异常" });
    const lateRun = makeRun({ runId: "r-late", question: "哪些订单逾期？" });
    appApi.listMyAiApplicationRuns.mockResolvedValue({
      items: [
        {
          runId: "r-late",
          executionId: "e-late",
          versionNo: 2,
          status: "SUCCEEDED",
          question: "哪些订单逾期？",
          createdTime: "2026-12-27T09:00:01+00:00",
          finishedTime: null,
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    });
    appApi.getMyAiApplicationRun.mockResolvedValue(lateRun);

    await useAiAppChatStore.getState().send("哪些订单逾期？");
    expect(appApi.queryMyAiApplication).toHaveBeenCalledTimes(1);
    expect(appApi.getMyAiApplicationRun).toHaveBeenCalledWith(
      "procurement-readonly",
      "r-late",
      expect.objectContaining({ signal: expect.anything() }),
    );
    const assistants = useAiAppChatStore.getState().messages.filter((m) => m.role === "assistant");
    expect(assistants).toHaveLength(1);
    expect(assistants[0].content).toContain("逾期共 2 行");
    expect(assistants[0].isError).toBeFalsy();
    expect(chatApi.sendMessageStream).not.toHaveBeenCalled();

    // 无新运行时显式错误（不自动重发、不改走通用）
    appApi.queryMyAiApplication.mockRejectedValueOnce({ status: 0, message: "网络异常" });
    appApi.listMyAiApplicationRuns.mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
    await useAiAppChatStore.getState().send("再问一次");
    expect(appApi.queryMyAiApplication).toHaveBeenCalledTimes(2);
    const last = useAiAppChatStore.getState().messages.filter((m) => m.role === "assistant").pop();
    expect(last?.isError).toBe(true);
    expect(last?.content).toContain("网络异常");
    expect(chatApi.sendMessageStream).not.toHaveBeenCalled();
  });

  it("R7 应用版本在解析/建会间变化时以服务端实际结果为准并提示", async () => {
    seedDirectory([{ ...ITEM, versionNo: 1 }]);
    await useAiAppDirectoryStore.getState().ensureLoaded();
    appApi.resolveMyAiApplication.mockResolvedValue(RESOLVE);
    appApi.createMyAiApplicationSession.mockResolvedValue({
      ...SESSION,
      versionNo: 3,
      manifestDigest: "digest-3",
    });
    appApi.queryMyAiApplication.mockResolvedValue(
      makeRun({ versionNo: 3, manifestDigest: "digest-3" }),
    );
    appApi.getMyAiApplicationRunEvidence.mockResolvedValue({ ...EVIDENCE, versionNo: 3 });

    await useAiAppChatStore.getState().selectApp("procurement-readonly");
    expect(useAiAppChatStore.getState().notice).toContain("v1 → v2");
    await useAiAppChatStore.getState().send("哪些订单逾期？");
    const state = useAiAppChatStore.getState();
    expect(state.app?.versionNo).toBe(3);
    expect(state.notice).toContain("v2 → v3");
    expect(state.messages.find((m) => m.role === "assistant")?.versionNo).toBe(3);
  });

  // -------------------------------------------------------------------------
  // R9 历史恢复与并发隔离
  // -------------------------------------------------------------------------
  it("R9 从服务端索引恢复历史：只读、沿用原版本快照、不新增运行", async () => {
    seedAppReady();
    appApi.listMyAiApplicationSessions.mockResolvedValue({
      items: [
        {
          sessionId: "s-old",
          appKey: "procurement-readonly",
          versionNo: 1,
          hitType: "STABLE",
          status: "ACTIVE",
          createdTime: "2026-12-20T08:00:00+00:00",
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    });
    appApi.getMyAiApplicationSession.mockResolvedValue({
      ...SESSION,
      sessionId: "s-old",
      versionNo: 1,
      manifestDigest: "digest-1",
    });
    appApi.listMyAiApplicationRuns.mockResolvedValue({
      items: [
        {
          runId: "r-old",
          executionId: "e-old",
          versionNo: 1,
          status: "SUCCEEDED",
          question: "旧问题",
          createdTime: "2026-12-20T08:00:01+00:00",
          finishedTime: null,
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    });
    appApi.getMyAiApplicationRun.mockResolvedValue(
      makeRun({ runId: "r-old", executionId: "e-old", versionNo: 1, manifestDigest: "digest-1", question: "旧问题" }),
    );
    const user = userEvent.setup();
    renderChat();

    const restore = await screen.findByRole("button", { name: "恢复会话 s-old" });
    await user.click(restore);

    expect(await screen.findByText("旧问题")).toBeInTheDocument();
    expect(await screen.findByText("逾期共 2 行，详见条款证据。")).toBeInTheDocument();
    expect(screen.getByText("已恢复")).toBeInTheDocument();
    expect(await screen.findByTestId("ai-app-notice")).toHaveTextContent("原版本 v1 恢复");
    expect(appApi.createMyAiApplicationSession).not.toHaveBeenCalled();
    expect(appApi.queryMyAiApplication).not.toHaveBeenCalled();
    expect(appApi.listMyAiApplicationRuns).toHaveBeenCalledWith(
      "procurement-readonly",
      "s-old",
      { limit: 50, offset: 0 },
      expect.objectContaining({ signal: expect.anything() }),
    );
  });

  it("R9 原版本失效显式提示新建会话，不静默迁移；新建后才允许再次发送", async () => {
    seedAppReady();
    appApi.listMyAiApplicationSessions.mockResolvedValue({
      items: [
        {
          sessionId: "s-dead",
          appKey: "procurement-readonly",
          versionNo: 1,
          hitType: "STABLE",
          status: "ACTIVE",
          createdTime: "2026-12-20T08:00:00+00:00",
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    });
    appApi.getMyAiApplicationSession.mockRejectedValue({
      status: 409,
      details: { code: "VERSION_RETIRED" },
      message: "版本已退役",
    });
    const user = userEvent.setup();
    renderChat();

    await user.click(await screen.findByRole("button", { name: "恢复会话 s-dead" }));
    expect(await screen.findByText("原版本已失效，请新建会话")).toBeInTheDocument();
    expect(appApi.createMyAiApplicationSession).not.toHaveBeenCalled();

    await user.click(screen.getByTestId("ai-app-new-from-invalid"));
    expect(screen.queryByText("原版本已失效，请新建会话")).not.toBeInTheDocument();

    await user.type(screen.getByPlaceholderText("向当前应用提问…"), "新问题");
    await user.click(screen.getByTestId("ai-app-send"));
    expect(await screen.findByText("逾期共 2 行，详见条款证据。")).toBeInTheDocument();
    expect(appApi.createMyAiApplicationSession).toHaveBeenCalledTimes(1);
    expect(appApi.queryMyAiApplication).toHaveBeenCalledTimes(1);
  });

  it("R9 撤权（403/404）清空受限内容并提示不可用，返回通用问答可继续使用", async () => {
    seedAppReady();
    appApi.queryMyAiApplication.mockRejectedValue({
      status: 403,
      details: { code: "APPLICATION_NOT_AUTHORIZED" },
      message: "应用不存在或无权访问",
    });
    const user = userEvent.setup();
    renderChat();

    await screen.findByTestId("ai-app-version");
    await user.type(screen.getByPlaceholderText("向当前应用提问…"), "哪些订单逾期？");
    await user.click(screen.getByTestId("ai-app-send"));

    expect(await screen.findByTestId("ai-app-unavailable")).toHaveTextContent(
      "应用不可用或无权访问",
    );
    expect(screen.queryByText(/逾期共 2 行/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "返回通用问答" }));
    await waitFor(() =>
      expect(screen.getByTestId("location-probe").textContent).toBe("/chat"),
    );
    expect(screen.getByPlaceholderText(/输入自然语言问题/)).toBeInTheDocument();
  });

  it("R8/C09 开关关闭或无效 appKey：非泄露提示 + 手动返回通用问答，不自动发送", async () => {
    seedDirectory([]);
    appApi.resolveMyAiApplication.mockRejectedValue({ status: 404, message: "应用不存在" });
    const user = userEvent.setup();
    renderChat("/chat?appKey=missing-app");

    expect(await screen.findByTestId("ai-app-unavailable")).toHaveTextContent(
      "应用不可用或无权访问",
    );
    expect(screen.queryByText("missing-app")).not.toBeInTheDocument();
    expect(appApi.createMyAiApplicationSession).not.toHaveBeenCalled();
    expect(appApi.queryMyAiApplication).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "返回通用问答" }));
    await waitFor(() => expect(screen.getByPlaceholderText(/输入自然语言问题/)).toBeInTheDocument());
  });

  it("R7 解析系统错误显式提示并支持重试", async () => {
    seedDirectory();
    appApi.resolveMyAiApplication
      .mockRejectedValueOnce({ status: 500, message: "服务异常" })
      .mockResolvedValueOnce(RESOLVE);
    const user = userEvent.setup();
    renderChat();
    expect(await screen.findByTestId("ai-app-resolve-error")).toHaveTextContent(
      "应用加载失败，请重试",
    );
    await user.click(screen.getByRole("button", { name: /重\s*试/ }));
    expect(await screen.findByTestId("ai-app-version")).toHaveTextContent("版本 v2");
  });

  it("R9 切换应用/会话时作废迟到回包（请求代次）并清空旧内容", async () => {
    const deferredA = deferred<typeof RESOLVE>();
    const deferredB = deferred<typeof RESOLVE>();
    appApi.resolveMyAiApplication.mockImplementation((appKey: string) =>
      appKey === "app-a" ? deferredA.promise : deferredB.promise,
    );
    const store = useAiAppChatStore.getState();
    const selectingA = store.selectApp("app-a");
    const selectingB = store.selectApp("app-b");
    deferredB.resolve({ ...RESOLVE, appKey: "app-b", appName: "应用 B" });
    await selectingB;
    deferredA.resolve({ ...RESOLVE, appKey: "app-a", appName: "应用 A" });
    await selectingA;
    expect(useAiAppChatStore.getState().app?.appKey).toBe("app-b");
    expect(useAiAppChatStore.getState().app?.appName).toBe("应用 B");

    // 发送中切到新会话：迟到响应不得回填
    seedAppReady();
    await useAiAppChatStore.getState().selectApp("procurement-readonly");
    const deferredQuery = deferred<ReturnType<typeof makeRun>>();
    appApi.queryMyAiApplication.mockReturnValueOnce(deferredQuery.promise);
    const sending = useAiAppChatStore.getState().send("会被作废的问题");
    await waitFor(() => expect(useAiAppChatStore.getState().loading).toBe(true));
    useAiAppChatStore.getState().startNewSession();
    deferredQuery.resolve(makeRun());
    await sending;
    expect(useAiAppChatStore.getState().messages).toEqual([]);
    expect(useAiAppChatStore.getState().loading).toBe(false);
  });

  it("R6 换账号 / 登出清理目录与对话缓存（不依赖 localStorage）", async () => {
    seedAppReady();
    await useAiAppDirectoryStore.getState().ensureLoaded();
    await useAiAppChatStore.getState().selectApp("procurement-readonly");
    await useAiAppChatStore.getState().send("哪些订单逾期？");
    expect(useAiAppChatStore.getState().messages.length).toBeGreaterThan(0);
    expect(useAiAppDirectoryStore.getState().items).toHaveLength(1);

    notifyUserSwitch();
    expect(useAiAppDirectoryStore.getState().status).toBe("idle");
    expect(useAiAppDirectoryStore.getState().items).toEqual([]);
    expect(useAiAppChatStore.getState().messages).toEqual([]);
    expect(useAiAppChatStore.getState().app).toBeNull();

    // 换账号后重新加载：按新身份结果展示，旧卡片不再出现
    useAuthStore.setState({
      token: "token-b",
      user: { ...USER_A, id: 12, username: "p108-none", organizations: [] } as never,
    });
    seedDirectory([], 0);
    wrap(<HomeMyApplicationsCard />);
    expect(await screen.findByText("暂无可用应用")).toBeInTheDocument();
    expect(screen.queryByTestId("home-my-app-procurement-readonly")).not.toBeInTheDocument();
  });

  it("R9 无历史问题正文时明确展示可恢复范围，不伪造原问题", async () => {
    seedAppReady();
    appApi.listMyAiApplicationSessions.mockResolvedValue({
      items: [
        {
          sessionId: "s-noq",
          appKey: "procurement-readonly",
          versionNo: 2,
          hitType: "STABLE",
          status: "ACTIVE",
          createdTime: "2026-12-20T08:00:00+00:00",
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    });
    appApi.getMyAiApplicationSession.mockResolvedValue({ ...SESSION, sessionId: "s-noq" });
    appApi.listMyAiApplicationRuns.mockResolvedValue({
      items: [
        {
          runId: "r-noq",
          executionId: "e-noq",
          versionNo: 2,
          status: "SUCCEEDED",
          question: null,
          createdTime: "2026-12-20T08:00:01+00:00",
          finishedTime: null,
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    });
    appApi.getMyAiApplicationRun.mockResolvedValue(
      makeRun({ runId: "r-noq", executionId: "e-noq", question: null }),
    );
    const user = userEvent.setup();
    renderChat();
    await user.click(await screen.findByRole("button", { name: "恢复会话 s-noq" }));
    expect(await screen.findByText("（原问题未保存，仅恢复回答内容）")).toBeInTheDocument();
    expect(await screen.findByText("逾期共 2 行，详见条款证据。")).toBeInTheDocument();
  });

  it("R8 直达/浏览器前进后退均走同一解析逻辑", async () => {
    seedAppReady();
    function HistoryNav(): JSX.Element {
      const navigate = useNavigate();
      return (
        <div>
          <button type="button" onClick={() => navigate("/chat?appKey=procurement-readonly")}>
            open-app
          </button>
          <button type="button" onClick={() => navigate(-1)}>
            go-back
          </button>
          <button type="button" onClick={() => navigate(1)}>
            go-forward
          </button>
        </div>
      );
    }
    render(
      <ConfigProvider locale={zhCN}>
        <MemoryRouter initialEntries={["/chat"]}>
          <Routes>
            <Route
              path="/chat"
              element={<><ChatPage /><HistoryNav /><LocationProbe /></>}
            />
          </Routes>
        </MemoryRouter>
      </ConfigProvider>,
    );
    expect(await screen.findByPlaceholderText(/输入自然语言问题/)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByText("open-app"));
    await waitFor(() => expect(screen.getByTestId("ai-app-version")).toHaveTextContent("版本 v2"));
    expect(appApi.resolveMyAiApplication).toHaveBeenCalledTimes(1);

    await user.click(screen.getByText("go-back"));
    await waitFor(() =>
      expect(screen.getByTestId("location-probe").textContent).toBe("/chat"),
    );
    expect(await screen.findByPlaceholderText(/输入自然语言问题/)).toBeInTheDocument();

    await user.click(screen.getByText("go-forward"));
    await waitFor(() => expect(screen.getByTestId("ai-app-version")).toHaveTextContent("版本 v2"));
    expect(appApi.resolveMyAiApplication).toHaveBeenCalledTimes(2);
  });

  it("R8 首页加载态与超出首屏数量提示", async () => {
    const pending = deferred<{ items: typeof ITEM[]; total: number; limit: number; offset: number }>();
    appApi.listMyAiApplications.mockReturnValueOnce(pending.promise);
    wrap(<HomeMyApplicationsCard />);
    expect(await screen.findByText("正在加载应用…")).toBeInTheDocument();
    pending.resolve({ items: [ITEM], total: 3, limit: 100, offset: 0 });
    await screen.findByTestId("home-my-app-procurement-readonly");
    expect(screen.getByText("还有 2 个应用未显示")).toBeInTheDocument();
  });

  it("R7 应用解析中显示加载态，解析完成后展示版本", async () => {
    const pending = deferred<typeof RESOLVE>();
    seedDirectory();
    appApi.resolveMyAiApplication.mockReturnValueOnce(pending.promise);
    renderChat();
    expect(await screen.findByTestId("ai-app-resolving")).toHaveTextContent("正在加载应用…");
    pending.resolve(RESOLVE);
    await waitFor(() =>
      expect(screen.getByTestId("ai-app-version")).toHaveTextContent("版本 v2"),
    );
  });

  it("R7 服务端无回答正文 / 运行失败时给出明确状态（不造答案）", async () => {
    seedAppReady();
    appApi.queryMyAiApplication.mockResolvedValueOnce(
      makeRun({
        result: {
          answer: { answerStatus: "LLM_UNAVAILABLE", answer: null },
          runContract: {
            degradation: { degraded: true, reasons: ["ANSWER_LLM_UNAVAILABLE"], known: true },
          },
        },
      }),
    );
    const user = userEvent.setup();
    renderChat();
    await screen.findByTestId("ai-app-version");
    await user.type(screen.getByPlaceholderText("向当前应用提问…"), "问一");
    await user.click(screen.getByTestId("ai-app-send"));
    expect(await screen.findByText("回答状态：LLM_UNAVAILABLE")).toBeInTheDocument();
    expect(screen.getByTestId("ai-app-assistant-message").textContent).not.toMatch(/60|30/);

    appApi.queryMyAiApplication.mockResolvedValueOnce(
      makeRun({ status: "FAILED", result: {}, errorCode: "RUN_FAILED", errorMessage: "执行失败" }),
    );
    await user.type(screen.getByPlaceholderText("向当前应用提问…"), "问二");
    await user.click(screen.getByTestId("ai-app-send"));
    expect(await screen.findByText("运行未成功：执行失败")).toBeInTheDocument();
  });

  it("R9 历史列表支持分页加载更多（服务端索引）", async () => {
    seedAppReady();
    appApi.listMyAiApplicationSessions
      .mockResolvedValueOnce({
        items: [
          {
            sessionId: "s-a",
            appKey: "procurement-readonly",
            versionNo: 2,
            hitType: "STABLE",
            status: "ACTIVE",
            createdTime: "2026-12-20T08:00:00+00:00",
          },
        ],
        total: 2,
        limit: 20,
        offset: 0,
      })
      .mockResolvedValueOnce({
        items: [
          {
            sessionId: "s-b",
            appKey: "procurement-readonly",
            versionNo: 2,
            hitType: "STABLE",
            status: "ACTIVE",
            createdTime: "2026-12-19T08:00:00+00:00",
          },
        ],
        total: 2,
        limit: 20,
        offset: 1,
      });
    const user = userEvent.setup();
    renderChat();
    expect(await screen.findByTestId("ai-app-session-s-a")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "加载更多" }));
    expect(await screen.findByTestId("ai-app-session-s-b")).toBeInTheDocument();
    expect(appApi.listMyAiApplicationSessions).toHaveBeenLastCalledWith(
      "procurement-readonly",
      { limit: 20, offset: 1 },
    );
  });

  it("R6 同身份并发/重复加载只请求一次；换账号或切组织清缓存并重载", async () => {
    seedDirectory();
    const store = useAiAppDirectoryStore.getState();
    const [first, second] = await Promise.all([store.ensureLoaded(), store.ensureLoaded()]);
    await store.ensureLoaded();
    expect(first).toBeUndefined();
    expect(second).toBeUndefined();
    expect(appApi.listMyAiApplications).toHaveBeenCalledTimes(1);
    expect(useAiAppDirectoryStore.getState().items).toHaveLength(1);
    expect(useAiAppDirectoryStore.getState().total).toBe(1);

    // 切组织（同一账号、组织列表变化）⇒ identityKey 变化 ⇒ 重新加载
    useAuthStore.setState({
      token: "token-a",
      user: { ...USER_A, organizations: ["A", "B"] } as never,
    });
    await useAiAppDirectoryStore.getState().ensureLoaded();
    expect(appApi.listMyAiApplications).toHaveBeenCalledTimes(2);
  });

  it("R7 请求传参不携带自定授权范围/模型/版本/SQL；对非应用字段严格不透传", async () => {
    seedAppReady();
    await useAiAppChatStore.getState().selectApp("procurement-readonly");
    await useAiAppChatStore.getState().send("哪些订单逾期？");
    const payload = appApi.queryMyAiApplication.mock.calls[0][1];
    expect(Object.keys(payload).sort()).toEqual(["filters", "parameters", "question", "sessionId"]);
    expect(JSON.stringify(payload)).not.toMatch(/organizationScope|modelId|versionNo|sql/i);
  });
});
