/** APP-02 · 首页「我的 AI 应用」卡片（R8）。
 *
 * - 数据来自共享目录 store（按身份隔离，与 /chat 选择器同一份加载结果）；
 * - 能力关闭（404）隐藏入口；加载 / 空态 / 失败重试 / 中文提示；
 * - 「进入应用」走 `/chat?appKey=...` 深链（打开时由 ChatPage 重新 resolve，
 *   不拿卡片上的旧版本号当授权或版本依据）。
 */

import { useNavigate } from "react-router-dom";
import { Button, Card, Empty, Spin, Tag, Typography } from "antd";

import { useAiAppDirectory } from "../../hooks/useAiAppDirectory";
import { useTranslation } from "../../i18n";

const { Text } = Typography;

const gridStyle: React.CSSProperties = {
  display: "grid",
  gap: 12,
  gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))",
};

const itemStyle: React.CSSProperties = {
  border: "1px solid #f0f0f0",
  borderRadius: 8,
  padding: 12,
  display: "flex",
  flexDirection: "column",
  gap: 8,
};

export default function HomeMyApplicationsCard(): JSX.Element | null {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { status, items, total, error, retry } = useAiAppDirectory();

  // 能力关闭 / 尚未识别身份：隐藏入口（不影响首页其他组件与通用问答）
  if (status === "idle" || status === "disabled") return null;
  const title = t("aiApp.home.title");

  if (status === "loading" && items.length === 0) {
    return (
      <section data-testid="home-my-apps-card">
        <Card title={title}>
          <Spin size="small" /> <Text type="secondary">{t("aiApp.home.loading")}</Text>
        </Card>
      </section>
    );
  }

  if (status === "error") {
    return (
      <section data-testid="home-my-apps-card">
        <Card title={title}>
          <Text type="danger">{t("aiApp.home.error")}</Text>
          {error ? <Text type="secondary"> {error}</Text> : null}
          <div style={{ marginTop: 8 }}>
            <Button onClick={() => void retry()}>{t("aiApp.retry")}</Button>
          </div>
        </Card>
      </section>
    );
  }

  if (items.length === 0) {
    return (
      <section data-testid="home-my-apps-card">
        <Card title={title}>
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("aiApp.home.empty")} />
        </Card>
      </section>
    );
  }

  return (
    <section data-testid="home-my-apps-card">
      <Card title={title}>
        <div style={gridStyle}>
          {items.map((app) => (
            <div key={app.appKey} style={itemStyle} data-testid={`home-my-app-${app.appKey}`}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <Text strong>{app.appName}</Text>
                <Tag>{t("aiApp.home.version", { version: String(app.versionNo) })}</Tag>
              </div>
              {app.description ? <Text type="secondary">{app.description}</Text> : null}
              <Button
                type="primary"
                aria-label={`${t("aiApp.home.enter")} ${app.appName}`}
                onClick={() =>
                  navigate(`/chat?appKey=${encodeURIComponent(app.appKey)}`)
                }
              >
                {t("aiApp.home.enter")}
              </Button>
            </div>
          ))}
        </div>
        {total > items.length ? (
          <Text type="secondary" style={{ display: "block", marginTop: 8 }}>
            {t("aiApp.home.more", { count: String(total - items.length) })}
          </Text>
        ) : null}
      </Card>
    </section>
  );
}
