/** APP-02 · 应用模式视图（/chat?appKey=…）。
 *
 * 只负责呈现：应用名称 / 版本 / 当前范围、加载/不可用/系统错误、消息列表、
 * 输入面板与服务端历史会话。所有调度在 `aiAppChatStore`；不显示通用数据源
 * 与模型覆盖项，不制造可点击下钻数字。
 */

import type { ReactNode } from "react";
import { Alert, Button, Space, Spin, Tag, Typography } from "antd";

import { useTranslation } from "../../i18n";
import { useAiAppChatStore } from "../../stores/aiAppChatStore";
import AiAppChatPanel from "./AiAppChatPanel";
import AiAppHistoryPanel from "./AiAppHistoryPanel";
import AiAppMessageList from "./AiAppMessageList";

const { Title, Text } = Typography;

interface AiAppModeViewProps {
  appKeyParam: string;
  modeBar: ReactNode;
  onBackToGeneral: () => void;
}

export default function AiAppModeView({
  appKeyParam,
  modeBar,
  onBackToGeneral,
}: AiAppModeViewProps): JSX.Element {
  const { t } = useTranslation();
  const appChat = useAiAppChatStore();
  const scopeText = appChat.app
    ? t("aiApp.scope", {
        orgs:
          appChat.app.authorizedOrganizations.length > 0
            ? appChat.app.authorizedOrganizations.join("、")
            : t("aiApp.organizationNone"),
        roles: appChat.app.effectiveRoles.join("、"),
      })
    : "";

  return (
    <div
      data-testid="ai-app-mode"
      style={{
        display: "flex",
        flexDirection: "column",
        height: "100%",
        minHeight: 360,
        boxSizing: "border-box",
        padding: 24,
      }}
    >
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: 12,
          flexWrap: "wrap",
          gap: 8,
        }}
      >
        <Title level={4} style={{ margin: 0 }}>
          {appChat.app?.appName ?? t("pages.chat")}
        </Title>
        <Space wrap>
          {appChat.app ? (
            <Tag data-testid="ai-app-version">
              {t("aiApp.version", { version: String(appChat.app.versionNo) })}
            </Tag>
          ) : null}
          {appChat.app ? <Text type="secondary">{scopeText}</Text> : null}
          {appChat.status === "ready" ? (
            <Button onClick={appChat.startNewSession} data-testid="ai-app-new-session">
              {t("aiApp.newSession")}
            </Button>
          ) : null}
        </Space>
      </div>
      {modeBar}
      {appChat.status === "idle" || appChat.status === "resolving" ? (
        <div data-testid="ai-app-resolving" style={{ padding: 12 }}>
          <Spin size="small" /> <Text type="secondary">{t("aiApp.loading")}</Text>
        </div>
      ) : null}
      {appChat.status === "unavailable" ? (
        <Alert
          data-testid="ai-app-unavailable"
          type="warning"
          showIcon
          message={t("aiApp.unavailable")}
          action={<Button onClick={onBackToGeneral}>{t("aiApp.backToGeneral")}</Button>}
        />
      ) : null}
      {appChat.status === "error" ? (
        <Alert
          data-testid="ai-app-resolve-error"
          type="error"
          showIcon
          message={t("aiApp.resolveError")}
          description={appChat.resolveErrorMessage ?? undefined}
          action={
            <Space direction="vertical">
              <Button onClick={() => void appChat.retryResolve()}>{t("aiApp.retry")}</Button>
              <Button onClick={onBackToGeneral}>{t("aiApp.backToGeneral")}</Button>
            </Space>
          }
        />
      ) : null}
      {appChat.status === "ready" && appChat.app ? (
        <div style={{ display: "flex", flex: 1, minHeight: 0 }}>
          <div
            style={{
              flex: 1,
              display: "flex",
              flexDirection: "column",
              minWidth: 0,
              overflow: "hidden",
            }}
          >
            {appChat.notice ? (
              <Alert
                data-testid="ai-app-notice"
                type="info"
                showIcon
                message={appChat.notice}
                style={{ marginBottom: 8 }}
              />
            ) : null}
            <AiAppMessageList
              messages={appChat.messages}
              restoring={appChat.restoring}
              restoreErrorCode={appChat.restoreErrorCode}
              error={appChat.error}
              onNewSession={appChat.startNewSession}
            />
            <AiAppChatPanel
              key={`${appKeyParam}:${appChat.sessionId ?? "new"}`}
              loading={appChat.loading || appChat.restoring}
              onSend={(question) => void appChat.send(question)}
            />
          </div>
          <AiAppHistoryPanel
            sessions={appChat.historySessions}
            total={appChat.historyTotal}
            loading={appChat.historyLoading}
            error={appChat.historyError}
            currentSessionId={appChat.sessionId}
            onRestore={(sessionId) => void appChat.restoreSession(sessionId)}
            onLoadMore={() => void appChat.loadHistory({ append: true })}
            onRetry={() => void appChat.loadHistory()}
          />
        </div>
      ) : null}
    </div>
  );
}
