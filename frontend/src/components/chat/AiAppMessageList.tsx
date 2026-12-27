/** APP-02 · 应用模式消息列表（仅展示服务端可展示内容，不造可点击数字）。
 *
 * 受权卡片（指标 / 证据 / 明细下钻 / 收藏 / 报告 / 反馈）由**服务端 RunRead**
 * 派生（`answerCardFromApplicationRun` + `analysisTargetFromChatMessage`）：
 * 数字逐字来自服务端，前端不重算；缺目标给**显式原因**（不猜默认对象）。
 *
 * ⚠️ 应用视图与通用 `MessageList` **分开**：通用页面通过**不代表**应用视图通过
 * ⇒ 本文件自带受权卡片渲染与用例。
 */

import { Alert, Button, Card, Empty, Spin, Tag, Typography } from "antd";

import { useTranslation } from "../../i18n";
import { AiAppAnswerCard } from "./AiAppAnswerCard";
import type { AiAppMessageView } from "../../utils/aiAppRuntime";

const { Text, Paragraph } = Typography;

interface AiAppMessageListProps {
  messages: AiAppMessageView[];
  restoring: boolean;
  restoreErrorCode: string | null;
  error: string | null;
  onNewSession: () => void;
}

function assistantFallback(
  message: AiAppMessageView,
  t: ReturnType<typeof useTranslation>["t"],
): string {
  if (message.answerStatus) {
    return t("aiApp.message.answerStatus", { status: message.answerStatus });
  }
  if (message.errorMessage || message.errorCode) {
    return t("aiApp.message.runFailed", {
      message: message.errorMessage ?? message.errorCode ?? "",
    });
  }
  return t("aiApp.message.answerUnavailable");
}

export default function AiAppMessageList({
  messages,
  restoring,
  restoreErrorCode,
  error,
  onNewSession,
}: AiAppMessageListProps): JSX.Element {
  const { t } = useTranslation();

  if (restoreErrorCode) {
    return (
      <div data-testid="ai-app-message-list" style={{ flex: 1, overflow: "auto", padding: 12 }}>
        <Alert
          type="warning"
          showIcon
          message={t("aiApp.history.invalidVersion")}
          action={
            <Button size="small" onClick={onNewSession} data-testid="ai-app-new-from-invalid">
              {t("aiApp.newSession")}
            </Button>
          }
        />
      </div>
    );
  }

  if (restoring) {
    return (
      <div data-testid="ai-app-message-list" style={{ flex: 1, overflow: "auto", padding: 12 }}>
        <Spin size="small" /> <Text type="secondary">{t("aiApp.loading")}</Text>
      </div>
    );
  }

  if (messages.length === 0) {
    return (
      <div data-testid="ai-app-message-list" style={{ flex: 1, overflow: "auto", padding: 12 }}>
        {error ? (
          <Alert
            type="error"
            showIcon
            message={t("aiApp.history.restoreFailed")}
            description={error}
            style={{ marginBottom: 12 }}
          />
        ) : null}
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("aiApp.message.emptyHint")} />
      </div>
    );
  }

  return (
    <div
      data-testid="ai-app-message-list"
      style={{ flex: 1, overflow: "auto", padding: 12, display: "flex", flexDirection: "column", gap: 10 }}
    >
      {messages.map((message) =>
        message.role === "user" ? (
          <div key={message.id} data-testid="ai-app-user-message" style={{ alignSelf: "flex-end", maxWidth: "80%" }}>
            <Card size="small" style={{ background: "#e6f4ff" }}>
              {message.questionMissing ? (
                <Text type="secondary" italic>{t("aiApp.message.questionMissing")}</Text>
              ) : (
                <Text strong>{message.content}</Text>
              )}
            </Card>
          </div>
        ) : (
          <div key={message.id} data-testid="ai-app-assistant-message" style={{ maxWidth: "90%" }}>
            <Card size="small">
              {message.isStreaming ? (
                <span>
                  <Spin size="small" /> <Text type="secondary">{t("aiApp.sending")}</Text>
                </span>
              ) : message.content ? (
                <Paragraph style={{ marginBottom: 8, whiteSpace: "pre-wrap" }}>{message.content}</Paragraph>
              ) : (
                <Text type={message.isError ? "danger" : "secondary"}>
                  {assistantFallback(message, t)}
                </Text>
              )}
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
                {message.versionNo != null ? (
                  <Tag>{t("aiApp.message.versionTag", { version: String(message.versionNo) })}</Tag>
                ) : null}
                {message.runId ? (
                  <Tag>{t("aiApp.message.runTag", { runId: message.runId })}</Tag>
                ) : null}
                {message.restored ? <Tag color="blue">{t("aiApp.message.restored")}</Tag> : null}
                {message.degradedReasons && message.degradedReasons.length > 0 ? (
                  <Tag color="orange">
                    {t("aiApp.message.degraded", { reasons: message.degradedReasons.join(", ") })}
                  </Tag>
                ) : null}
              </div>
              {message.citations && message.citations.length > 0 ? (
                <div data-testid="ai-app-citations" style={{ marginTop: 8 }}>
                  <Text strong>{t("aiApp.message.citations")}</Text>
                  <ul style={{ margin: "4px 0 0 16px", padding: 0 }}>
                    {message.citations.map((citation) => (
                      <li key={citation.citationId}>
                        <Text type="secondary">{citation.locator}</Text>{" "}
                        <Text>{citation.text}</Text>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <AiAppAnswerCard message={message} />
            </Card>
          </div>
        ),
      )}
    </div>
  );
}
