/** APP-02 · 应用模式历史会话面板（服务端索引：本人 + 当前应用范围）。 */

import { Alert, Button, Card, Empty, Spin, Tag, Typography } from "antd";

import { useTranslation } from "../../i18n";
import type { AiApplicationSessionIndexItem } from "../../types/aiApplications";

const { Text } = Typography;

interface AiAppHistoryPanelProps {
  sessions: AiApplicationSessionIndexItem[];
  total: number;
  loading: boolean;
  error: string | null;
  currentSessionId: string | null;
  onRestore: (sessionId: string) => void;
  onLoadMore: () => void;
  onRetry: () => void;
}

export default function AiAppHistoryPanel({
  sessions,
  total,
  loading,
  error,
  currentSessionId,
  onRestore,
  onLoadMore,
  onRetry,
}: AiAppHistoryPanelProps): JSX.Element {
  const { t } = useTranslation();

  return (
    <aside
      data-testid="ai-app-history-panel"
      style={{
        width: 260,
        flexShrink: 0,
        borderLeft: "1px solid #f0f0f0",
        padding: 12,
        overflow: "auto",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
        <Text strong>{t("aiApp.history.title")}</Text>
        <Button size="small" onClick={onRetry} loading={loading}>
          {t("aiApp.message.historyRefresh")}
        </Button>
      </div>
      {error ? (
        <Alert
          type="error"
          showIcon
          message={t("aiApp.history.loadError")}
          description={error}
          style={{ marginBottom: 8 }}
        />
      ) : null}
      {loading && sessions.length === 0 ? (
        <div>
          <Spin size="small" /> <Text type="secondary">{t("aiApp.loading")}</Text>
        </div>
      ) : null}
      {!loading && !error && sessions.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("aiApp.history.empty")} />
      ) : null}
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {sessions.map((session) => (
          <Card key={session.sessionId} size="small" data-testid={`ai-app-session-${session.sessionId}`}>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 4 }}>
              <Tag>{t("aiApp.message.versionTag", { version: String(session.versionNo) })}</Tag>
              {currentSessionId === session.sessionId ? <Tag color="blue">当前</Tag> : null}
            </div>
            <Text type="secondary" style={{ fontSize: 12 }}>
              {session.createdTime}
            </Text>
            <div style={{ marginTop: 6 }}>
              <Button
                size="small"
                onClick={() => onRestore(session.sessionId)}
                aria-label={`${t("aiApp.history.restore")} ${session.sessionId}`}
              >
                {t("aiApp.history.restore")}
              </Button>
            </div>
          </Card>
        ))}
      </div>
      {sessions.length < total ? (
        <Button size="small" style={{ marginTop: 8 }} onClick={onLoadMore} loading={loading}>
          {t("aiApp.history.loadMore")}
        </Button>
      ) : null}
    </aside>
  );
}
