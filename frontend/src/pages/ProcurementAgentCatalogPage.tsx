/** M4-3 采购场景目录页（消费 M3-3 catalog API）。
 *
 * 设计稿 §8.4：场景 + 可用工具 + 能力说明 + 可运行性——**不暴露 handlerRef**
 * （后端目录本就不含，前端纯展示）。
 *
 * Q4-C04：接入 V31 共用模板 —— 页面标题走 `PageHeader`（唯一 h1）、
 * 卡片走 `CardSurface`，并去掉页面自身 `padding`（外壳已提供 24px 内容边距）；
 * 局部导航仅由 `ProcurementWorkspace` 提供一次。
 */

import { useCallback, useEffect, useState } from "react";
import { Alert, Space, Spin, Tag } from "antd";
import { useTranslation } from "../i18n";
import CardSurface from "../components/common/CardSurface";
import PageHeader from "../components/layout/PageHeader";
import {
  getAgentCatalog,
  type AgentCatalogEntry,
} from "../api/procurementKnowledge";

export default function ProcurementAgentCatalogPage() {
  const { t } = useTranslation();
  const [entries, setEntries] = useState<AgentCatalogEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      setEntries(await getAgentCatalog());
    } catch (err) {
      setLoadError(
        err instanceof Error ? err.message : t("procurement.catalog.loadFailed"),
      );
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void reload();
  }, [reload]);

  return (
    <div>
      <PageHeader title={t("procurement.catalog.title")} />
      {loadError && (
        <Alert type="error" message={loadError} style={{ marginBottom: 12 }} showIcon />
      )}
      <Spin spinning={loading}>
        <Space direction="vertical" style={{ width: "100%" }} size="middle">
          {entries.map((e) => (
            <CardSurface
              key={e.agentCode}
              data-testid={`procurement-agent-card-${e.agentCode}`}
              header={
                <Space wrap size={6}>
                  <span style={{ fontSize: "var(--card-name-font-size, 14px)" }}>
                    {e.agentName}
                  </span>
                  <Tag color={e.runnable ? "success" : "default"}>
                    {e.runnable
                      ? t("procurement.catalog.runnable")
                      : t("procurement.catalog.notRunnable")}
                  </Tag>
                  <Tag>{e.status}</Tag>
                </Space>
              }
            >
              <p style={{ margin: 0 }}>{e.description ?? "-"}</p>
              {e.tool != null && (
                <p style={{ margin: "6px 0 0" }}>
                  <Tag color="blue">{e.tool.name}</Tag>
                  {e.tool.description ?? ""}
                </p>
              )}
            </CardSurface>
          ))}
          {!loading && entries.length === 0 && !loadError && (
            <Alert type="info" message={t("procurement.catalog.empty")} showIcon />
          )}
        </Space>
      </Spin>
    </div>
  );
}
