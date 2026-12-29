import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Button, Select, Space, Spin, Typography, message } from "antd";
import { FilePdfOutlined, PlusOutlined } from "@ant-design/icons";
import ChatPanel from "../components/chat/ChatPanel";
import AiAppModeView from "../components/chat/AiAppModeView";
import MessageList from "../components/chat/MessageList";
import AnswerSamplePanel from "../components/chat/answer/AnswerSamplePanel";
import TermDictionaryManager from "../components/chat/TermDictionaryManager";
import ChatHistoryPanel from "../components/chat/ChatHistoryPanel";
import HistoryToggleButton from "../components/chat/HistoryToggleButton";
import { useChatStore } from "../stores/chatStore";
import { useAiAppChatStore } from "../stores/aiAppChatStore";
import { useAuthStore } from "../stores/authStore";
import { appIdentityKeyOf } from "../stores/aiAppDirectoryStore";
import { useAiAppDirectory } from "../hooks/useAiAppDirectory";
import { exportSessionPdf } from "../api/chatHistory";
import { collectExportCharts } from "../utils/collectExportCharts";
import { downloadBlob } from "../utils/download";
import type { ChartType } from "../types/chat";
import { useTranslation } from "../i18n";

const { Title, Text } = Typography;
const GENERAL_MODE = "__general__";

function errorMessageOf(error: unknown): string {
  return error instanceof Error ? error.message : "";
}

interface ModeBarProps {
  visible: boolean;
  currentAppKey: string | null;
  options: { label: string; value: string }[];
  directoryStatus: string;
  directoryEmpty: boolean;
  onRetry: () => void;
  onSelect: (value: string) => void;
}

function ChatModeBar({
  visible,
  currentAppKey,
  options,
  directoryStatus,
  directoryEmpty,
  onRetry,
  onSelect,
}: ModeBarProps): JSX.Element | null {
  const { t } = useTranslation();
  if (!visible) return null;
  return (
    <div
      data-testid="ai-app-mode-bar"
      style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12, flexWrap: "wrap" }}
    >
      <Text type="secondary">{t("aiApp.modeLabel")}</Text>
      <Select
        value={currentAppKey ?? GENERAL_MODE}
        options={options}
        onChange={onSelect}
        style={{ minWidth: 200 }}
        aria-label={t("aiApp.modeLabel")}
      />
      {directoryStatus === "loading" ? <Spin size="small" /> : null}
      {directoryStatus === "error" ? (
        <Space>
          <Text type="danger">{t("aiApp.directoryError")}</Text>
          <Button size="small" onClick={onRetry}>
            {t("aiApp.retry")}
          </Button>
        </Space>
      ) : null}
      {directoryStatus === "ready" && directoryEmpty && !currentAppKey ? (
        <Text type="secondary">{t("aiApp.directoryEmpty")}</Text>
      ) : null}
    </div>
  );
}

export default function ChatPage() {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const appKeyParam = searchParams.get("appKey");
  const directory = useAiAppDirectory();
  const authToken = useAuthStore((s) => s.token);
  const authUser = useAuthStore((s) => s.user);
  const identityKey = appIdentityKeyOf(authUser, authToken);
  const appStatus = useAiAppChatStore((s) => s.status);

  const messages = useChatStore((s) => s.messages);
  const loading = useChatStore((s) => s.loading);
  const datasourceId = useChatStore((s) => s.datasourceId);
  const selectedModelId = useChatStore((s) => s.selectedModelId);
  const setDatasourceId = useChatStore((s) => s.setDatasourceId);
  const setSelectedModelId = useChatStore((s) => s.setSelectedModelId);
  const send = useChatStore((s) => s.sendMessage);
  const retryMessage = useChatStore((s) => s.retryMessage);

  // 历史面板：sessions + 折叠态 + 5 个 action
  const sessions = useChatStore((s) => s.sessions);
  const sessionsLoading = useChatStore((s) => s.sessionsLoading);
  const sessionsError = useChatStore((s) => s.sessionsError);
  const historyPanelOpen = useChatStore((s) => s.historyPanelOpen);
  const currentSessionId = useChatStore((s) => s.sessionId);
  const loadSessions = useChatStore((s) => s.loadSessions);
  const loadSessionMessages = useChatStore((s) => s.loadSessionMessages);
  const deleteSession = useChatStore((s) => s.deleteSession);
  const toggleHistoryPanel = useChatStore((s) => s.toggleHistoryPanel);
  const resetSession = useChatStore((s) => s.resetSession);
  const enterChannel = useChatStore((s) => s.enterChannel);

  // PDF 导出进行中（按钮 Spin）；单按钮与全局按钮共用同一 loading（节流）
  const [exporting, setExporting] = useState(false);

  // 深链 / 浏览器前进后退 / 刷新都走同一解析逻辑；换人（身份键变化）重解析并清旧内容。
  // 无 appKey 参数时保持原通用模式（并清掉上一个应用的内存状态）。
  useEffect(() => {
    const store = useAiAppChatStore.getState();
    if (appKeyParam) {
      void store.selectApp(appKeyParam);
    } else {
      store.clearToGeneral();
    }
  }, [appKeyParam, identityKey]);

  // 应用就绪后从服务端索引拉本人历史会话（重新登录可找回，不依赖 localStorage）。
  useEffect(() => {
    if (appKeyParam && appStatus === "ready") {
      void useAiAppChatStore.getState().loadHistory();
    }
  }, [appKeyParam, appStatus]);

  // 挂载即声明「本页是 chat 渠道」，并按该渠道的恢复指针回放上次的会话（刷新恢复）。
  // 应用模式不继承通用历史：带 appKey 时不声明/不回放。
  // ref 守卫：StrictMode 下 effect 会跑两次，而回放是一次网络请求，不该发两遍。
  const enteredChannelRef = useRef(false);
  useEffect(() => {
    if (appKeyParam) return;
    if (enteredChannelRef.current) return;
    enteredChannelRef.current = true;
    void enterChannel("chat");
  }, [appKeyParam, enterChannel]);

  // 面板首次展开时拉一次列表；面板收起时不重复请求
  useEffect(() => {
    if (
      !appKeyParam &&
      historyPanelOpen &&
      sessions.length === 0 &&
      !sessionsLoading &&
      !sessionsError
    ) {
      void loadSessions();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [historyPanelOpen, appKeyParam]);

  const handleSend = useCallback(
    (question: string, chartType: ChartType | null) => {
      // 5.6：默认走 SSE 流式端点（token 逐块渲染），非流式端点作为回退保留
      void send(question, true, chartType);
    },
    [send]
  );

  // 点击历史项 → 加载并替换当前聊天视图
  const handleSelectSession = useCallback(
    (sessionId: string) => {
      void loadSessionMessages(sessionId);
    },
    [loadSessionMessages]
  );

  // 新对话（主界面头部入口）：清空当前 messages 并切到全新 sessionId
  const handleNewChat = useCallback(() => {
    resetSession();
  }, [resetSession]);

  const handlePanelDatasourceChange = useCallback(
    (id: number | null) => {
      if (id !== null && datasourceId === null) {
        useChatStore.setState({ datasourceId: id });
        return;
      }
      setDatasourceId(id);
    },
    [datasourceId, setDatasourceId]
  );

  // 导出当前会话为 PDF（全局入口）；单条问答导出同一函数，传入 dbMessageId
  const handleExportSession = useCallback(
    async (dbMessageId?: number) => {
      if (messages.length === 0) {
        void message.warning(t("chat.exportPdf.emptySession"));
        return;
      }
      if (exporting) return;
      setExporting(true);
      const hide = message.loading(t("chat.exportPdf.downloading"), 0);
      try {
        const charts = await collectExportCharts(currentSessionId, dbMessageId);
        const { blob, filename } = await exportSessionPdf(currentSessionId, {
          messageId: dbMessageId,
          charts,
        });
        const fallback = `qa-export-${new Date()
          .toISOString()
          .slice(0, 10)
          .replace(/-/g, "")}.pdf`;
        downloadBlob(blob, filename ?? fallback);
      } catch (error) {
        const text = errorMessageOf(error) || t("errors.unknownError");
        void message.error(t("chat.exportPdf.failed", { message: text }));
      } finally {
        hide();
        setExporting(false);
      }
    },
    [currentSessionId, exporting, messages.length, t]
  );

  const handleSelectMode = useCallback(
    (value: string) => {
      const next = new URLSearchParams(searchParams);
      if (value === GENERAL_MODE) next.delete("appKey");
      else next.set("appKey", value);
      setSearchParams(next);
    },
    [searchParams, setSearchParams]
  );

  const modeOptions = useMemo(() => {
    const options = [
      { label: t("aiApp.generalMode"), value: GENERAL_MODE },
      ...directory.items.map((item) => ({ label: item.appName, value: item.appKey })),
    ];
    if (appKeyParam && !directory.items.some((item) => item.appKey === appKeyParam)) {
      // 不把不可用/无权的 appKey 原样回显（非泄露提示）
      options.push({ label: t("aiApp.unavailable"), value: appKeyParam });
    }
    return options;
  }, [directory.items, appKeyParam, t]);

  const showModeBar =
    Boolean(appKeyParam) ||
    directory.status === "loading" ||
    directory.status === "error" ||
    (directory.status === "ready" && directory.items.length > 0);

  const modeBar = (
    <ChatModeBar
      visible={showModeBar}
      currentAppKey={appKeyParam}
      options={modeOptions}
      directoryStatus={directory.status}
      directoryEmpty={directory.items.length === 0}
      onRetry={() => void directory.retry()}
      onSelect={handleSelectMode}
    />
  );

  // -------------------------------------------------------------------------
  // 应用模式（/chat?appKey=…）：独立调度，不继承通用历史，不伪造数据源
  // -------------------------------------------------------------------------
  if (appKeyParam) {
    return (
      <AiAppModeView
        appKeyParam={appKeyParam}
        modeBar={modeBar}
        onBackToGeneral={() => handleSelectMode(GENERAL_MODE)}
      />
    );
  }

  // -------------------------------------------------------------------------
  // 通用模式（原有行为保持不变）
  // -------------------------------------------------------------------------
  return (
    <div
      style={{
        display: "flex",
        flexDirection: "row",
        height: "calc(100vh - 160px)",
        minHeight: 360,
        position: "relative",
      }}
    >
      <div
        style={{
          flex: 1,
          display: "flex",
          flexDirection: "column",
          minWidth: 0,
          overflow: "hidden",
        }}
      >
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            marginBottom: 12,
          }}
        >
          <Title level={4} style={{ margin: 0 }}>
            {t("pages.chat")}
          </Title>
          <Space wrap>
            {/* 「新对话」放在主界面：发起新会话不必先展开右侧历史问答面板。
                流式回答进行中禁用：中途丢弃在途回答会让「答案凭空消失」，
                而 SSE 连接不会真的取消（后端仍会把答案写进旧会话）。 */}
            <Button
              icon={<PlusOutlined />}
              onClick={handleNewChat}
              disabled={loading}
              aria-label={t("chat.newChat")}
            >
              {t("chat.newChat")}
            </Button>
            <Button
              icon={<FilePdfOutlined />}
              loading={exporting}
              onClick={() => void handleExportSession()}
              aria-label={t("chat.exportPdf.fullAriaLabel")}
            >
              {t("chat.exportPdf.fullButton")}
            </Button>
            <TermDictionaryManager />
          </Space>
        </div>
        {modeBar}
        {/* 标准响应样本面板（CHAT-01）：开关 `ENABLE_ANSWER_SAMPLES` 默认关 ⇒
            未开启时本面板不渲染（生产环境看不到）。INT-04 真实联调后由真实运行替换。 */}
        <AnswerSamplePanel />
        <MessageList
          messages={messages}
          loading={loading}
          exporting={exporting}
          onExportSingleTurn={(dbMessageId) => void handleExportSession(dbMessageId)}
          onVerifyHypothesis={(sql) => handleSend(sql, null)}
          onRetry={(messageId) => void retryMessage(messageId)}
        />
        <ChatPanel
          datasourceId={datasourceId}
          selectedModelId={selectedModelId}
          onDatasourceChange={handlePanelDatasourceChange}
          onModelChange={setSelectedModelId}
          onSend={handleSend}
          loading={loading}
        />
      </div>

      {historyPanelOpen ? (
        <ChatHistoryPanel
          sessions={sessions}
          currentSessionId={currentSessionId}
          loading={sessionsLoading}
          error={sessionsError}
          onSelect={handleSelectSession}
          onDelete={(sessionId) => deleteSession(sessionId)}
          onCollapse={toggleHistoryPanel}
        />
      ) : (
        <HistoryToggleButton onClick={toggleHistoryPanel} />
      )}
    </div>
  );
}
