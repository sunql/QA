/** P1-08 · AI 应用管理页（管理区）：卡片 / 详情 / 状态流转 / 差异 / 操作历史。 */
import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Card, Col, Empty, Row, Space, Spin, Typography } from "antd";
import { useTranslation } from "../i18n";
import AiApplicationCard from "../components/aiApplications/AiApplicationCard";
import AiApplicationDetailPanel from "../components/aiApplications/AiApplicationDetailPanel";
import {
  aiApplicationErrorStatus,
  getAiApplication,
  isAiApplicationTimeout,
  listAiApplications,
} from "../api/aiApplications";
import type { AiApplication, AiApplicationSummary } from "../types/aiApplications";

export default function AiApplicationsPage() {
  const { t } = useTranslation();
  const [apps, setApps] = useState<AiApplicationSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [detail, setDetail] = useState<AiApplication | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const describeError = useCallback(
    (err: unknown): string => {
      if (isAiApplicationTimeout(err)) return t("aiApplications.timeout");
      if (aiApplicationErrorStatus(err) === 403) {
        return t("aiApplications.authFailed");
      }
      const status = aiApplicationErrorStatus(err);
      return t("aiApplications.loadFailed", {
        detail: status !== undefined ? `HTTP ${status}` : String(err),
      });
    },
    [t],
  );

  const loadList = useCallback(async (): Promise<void> => {
    setError(null);
    try {
      setApps(await listAiApplications());
    } catch (err: unknown) {
      setError(describeError(err));
    } finally {
      setLoading(false);
    }
  }, [describeError]);

  const loadDetail = useCallback(
    async (appKey: string): Promise<void> => {
      setDetailLoading(true);
      try {
        setDetail(await getAiApplication(appKey));
        setError(null);
      } catch (err: unknown) {
        setError(describeError(err));
      } finally {
        setDetailLoading(false);
      }
    },
    [describeError],
  );

  useEffect(() => {
    void loadList();
  }, [loadList]);

  const handleSelect = (appKey: string): void => {
    setSelectedKey(appKey);
    void loadDetail(appKey);
  };

  const refreshAll = useCallback(async (): Promise<void> => {
    setError(null);
    try {
      setApps(await listAiApplications());
    } catch (err: unknown) {
      setError(describeError(err));
    }
    if (selectedKey) {
      try {
        setDetail(await getAiApplication(selectedKey));
      } catch (err: unknown) {
        setError(describeError(err));
      }
    }
  }, [describeError, selectedKey]);

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Space wrap align="center" style={{ justifyContent: "space-between", width: "100%" }}>
        <div>
          <Typography.Title level={3} style={{ marginBottom: 0 }}>
            {t("aiApplications.title")}
          </Typography.Title>
          <Typography.Text type="secondary">
            {t("aiApplications.subtitle")}
          </Typography.Text>
        </div>
        <Button data-testid="ai-app-refresh" onClick={() => void refreshAll()}>
          {t("aiApplications.refresh")}
        </Button>
      </Space>

      {error ? <Alert type="error" showIcon role="alert" message={error} /> : null}

      {loading ? (
        <Card size="small">
          <Space>
            <Spin size="small" />
            <span>{t("aiApplications.loading")}</span>
          </Space>
        </Card>
      ) : apps.length === 0 && !error ? (
        <Card size="small">
          <Empty description={t("aiApplications.empty")} />
        </Card>
      ) : (
        <Row gutter={[12, 12]}>
          {apps.map((app) => (
            <Col key={app.appKey} xs={24} sm={24} md={12} xl={8}>
              <AiApplicationCard
                app={app}
                selected={selectedKey === app.appKey}
                onSelect={handleSelect}
              />
            </Col>
          ))}
        </Row>
      )}

      {detailLoading ? (
        <Card size="small">
          <Space>
            <Spin size="small" />
            <span>{t("aiApplications.loadingDetail")}</span>
          </Space>
        </Card>
      ) : null}

      {detail && !detailLoading ? (
        <div data-testid="ai-app-detail">
          <AiApplicationDetailPanel
            app={detail}
            onUpdated={(next) => setDetail(next)}
            onRefresh={refreshAll}
          />
        </div>
      ) : null}
    </Space>
  );
}
