import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Space, Typography, message } from "antd";
import { FilePdfOutlined } from "@ant-design/icons";
import ChatPanel from "../components/chat/ChatPanel";
import MessageList from "../components/chat/MessageList";
import AnswerSamplePanel from "../components/chat/answer/AnswerSamplePanel";
import TermDictionaryManager from "../components/chat/TermDictionaryManager";
import ChatHistoryPanel from "../components/chat/ChatHistoryPanel";
import HistoryToggleButton from "../components/chat/HistoryToggleButton";
import { useChatStore } from "../stores/chatStore";
import { exportSessionPdf } from "../api/chatHistory";
import { collectExportCharts } from "../utils/collectExportCharts";
import { downloadBlob } from "../utils/download";
import type { ChartType } from "../types/chat";
import { useTranslation } from "../i18n";

const { Title } = Typography;

function errorMessageOf(error: unknown): string {
  return error instanceof Error ? error.message : "";
}

export default function ChatPage() {
  const { t } = useTranslation();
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

  // 挂载即声明「本页是 chat 渠道」，并按该渠道的恢复指针回放上次的会话（刷新恢复）。
  // ref 守卫：StrictMode 下 effect 会跑两次，而回放是一次网络请求，不该发两遍。
  // **store 侧拦不住这一路**：enterChannel 的幂等条件要「同渠道且已有消息」，
  // 而首次回放时 messages 恰好是空的 —— 只靠它就会真发两次请求。
  const enteredChannelRef = useRef(false);
  useEffect(() => {
    if (enteredChannelRef.current) return;
    enteredChannelRef.current = true;
    void enterChannel("chat");
  }, [enterChannel]);

  // 面板首次展开时拉一次列表；面板收起时不重复请求
  useEffect(() => {
    if (historyPanelOpen && sessions.length === 0 && !sessionsLoading && !sessionsError) {
      void loadSessions();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [historyPanelOpen]);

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

  // 新对话：清空当前 messages 并切到全新 sessionId
  const handleNewChat = useCallback(() => {
    resetSession();
  }, [resetSession]);

  // ChatPanel 挂载时会自动切到默认数据源（listDataSources 回来后发现 datasourceId 仍为 null
  // 就会调 onDatasourceChange(defaultId)）。这一步不该被当成「用户显式切数据源」——
  // chatStore.setDatasourceId 在 hasConversation=true 时会做切数据源 = 全新会话（清 messages
  // + 重置 sessionId），把单测注入的「已回填 dbMessageId 的消息」一并抹掉，导致单条 PDF 导出
  // 按钮虽然渲染了，但点击时 handleExportSession 看到的是空数组，提前返回。
  // 故首次自动加载只就地改 datasourceId；后续用户主动改 datasource（必然 datasourceId 已
  // 非 null 且新 id 不同）才走 chatStore 的「全新会话」语义。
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
        // 0105：导出前把该会话的图表截图一并发过去 —— 图要进最终报告，而不只在
        // 屏幕上。截图是**尽力而为**：collectExportCharts 内部任何失败都只少几张图，
        // 缺图由后端回落占位框，不会让导出失败。
        const charts = await collectExportCharts(currentSessionId, dbMessageId);
        // 文件名由后端下发（年月日-4 位流水，每天从 0001 起，2026-12-10）；
        // 头解析不到时兜底按日期命名，绝不用会话 ID。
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
          <Space>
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
          onNewChat={handleNewChat}
          onCollapse={toggleHistoryPanel}
        />
      ) : (
        <HistoryToggleButton onClick={toggleHistoryPanel} />
      )}
    </div>
  );
}