/** P1-08 · AI 应用管理页（管理区）：卡片 / 详情 / 状态流转 / 差异 / 操作历史。
 *
 * APP-01 · V1.5.1：新增「设计器入口」（八步向导）。向导关闭后本页行为不变
 * （原管理页与已存草稿保留）。
 */
import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Input,
  Modal,
  Row,
  Space,
  Spin,
  Typography,
} from "antd";
import { useTranslation } from "../i18n";
import AiApplicationCard from "../components/aiApplications/AiApplicationCard";
import AiApplicationDetailPanel from "../components/aiApplications/AiApplicationDetailPanel";
import AiAppDesignerWizard from "../components/aiApplications/AiAppDesignerWizard";
import AiAppOwnerScopeFields from "../components/aiApplications/AiAppOwnerScopeFields";
import {
  aiApplicationErrorStatus,
  createAiApplication,
  getAiApplication,
  isAiApplicationTimeout,
  listAiApplications,
  aiApplicationValidationDetail,
} from "../api/aiApplications";
import type {
  AiApplication,
  AiApplicationSummary,
  AiApplicationVersion,
} from "../types/aiApplications";

export default function AiApplicationsPage() {
  const { t } = useTranslation();
  const [apps, setApps] = useState<AiApplicationSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [detail, setDetail] = useState<AiApplication | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [designerKey, setDesignerKey] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [newAppKey, setNewAppKey] = useState("");
  const [newAppName, setNewAppName] = useState("");
  const [newOwner, setNewOwner] = useState<string | null>(null);
  const [newOrganizationScope, setNewOrganizationScope] = useState<string | null>(null);
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const describeError = useCallback(
    (err: unknown): string => {
      if (isAiApplicationTimeout(err)) return t("aiApplications.timeout");
      if (aiApplicationErrorStatus(err) === 403) {
        return t("aiApplications.authFailed");
      }
      const status = aiApplicationErrorStatus(err);
      // ⚠️ 422 必须**带出校验详情**（哪个字段、为什么）：只显示「HTTP 422」
      // ⇒ 用户无从定位（此前线上表现就是「加载 AI 应用失败：HTTP 422」）。
      if (status === 422) {
        const validation = aiApplicationValidationDetail(err);
        return t("aiApplications.loadFailed", {
          detail: validation ? `HTTP 422 ${validation}` : "HTTP 422",
        });
      }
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

  /** 打开设计器：**已创建的应用**也要能补维护（负责人 / 组织范围）与继续走八步。 */
  const handleOpenDesigner = useCallback(
    (appKey: string): void => {
      setSelectedKey(appKey);
      setDesignerKey(appKey);
      void loadDetail(appKey);
    },
    [loadDetail],
  );

  const handleDesignerSaved = useCallback(
    (_version: AiApplicationVersion): void => {
      void refreshAll();
    },
    [refreshAll],
  );

  /** 向导里维护了负责人 / 组织范围 ⇒ 详情与卡片同步刷新。 */
  const handleApplicationUpdated = useCallback(
    (next: AiApplication): void => {
      setDetail((prev) => (prev === null ? prev : next));
      void refreshAll();
    },
    [refreshAll],
  );

  const handleCreateApp = useCallback(async (): Promise<void> => {
    setCreateError(null);
    if (newAppKey.trim() === "" || newAppName.trim() === "") {
      setCreateError(t("aiApplications.designer.createRequired"));
      return;
    }
    setCreating(true);
    try {
      const created = await createAiApplication({
        appKey: newAppKey.trim(),
        name: newAppName.trim(),
        owner: newOwner,
        organizationScope: newOrganizationScope,
      });
      setCreateOpen(false);
      setNewAppKey("");
      setNewAppName("");
      setNewOwner(null);
      setNewOrganizationScope(null);
      setSelectedKey(created.appKey);
      setDetail(created);
      await refreshAll();
      setDesignerKey(created.appKey);
    } catch (err: unknown) {
      setCreateError(describeError(err));
    } finally {
      setCreating(false);
    }
  }, [
    describeError,
    newAppKey,
    newAppName,
    newOrganizationScope,
    newOwner,
    refreshAll,
    t,
  ]);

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
        <Button
          data-testid="ai-app-designer-open"
          onClick={() => setCreateOpen(true)}
        >
          {t("aiApplications.designer.newApp")}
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
                onOpenDesigner={handleOpenDesigner}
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

      {designerKey !== null ? (
        <div data-testid="ai-app-designer">
          <AiAppDesignerWizard
            appKey={designerKey}
            app={designerKey === selectedKey ? detail : null}
            onClose={() => setDesignerKey(null)}
            onSaved={handleDesignerSaved}
            onApplicationUpdated={handleApplicationUpdated}
          />
        </div>
      ) : null}

      <Modal
        open={createOpen}
        title={t("aiApplications.designer.newApp")}
        okText={t("aiApplications.designer.create")}
        cancelText={t("aiApplications.cancel")}
        confirmLoading={creating}
        onOk={() => void handleCreateApp()}
        onCancel={() => setCreateOpen(false)}
      >
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          {createError ? (
            <Alert type="error" showIcon role="alert" message={createError} />
          ) : null}
          <Input
            data-testid="ai-app-create-key"
            aria-label={t("aiApplications.appKey")}
            placeholder={t("aiApplications.appKey")}
            value={newAppKey}
            onChange={(event) => setNewAppKey(event.target.value)}
          />
          <Input
            data-testid="ai-app-create-name"
            aria-label={t("aiApplications.designer.appName")}
            placeholder={t("aiApplications.designer.appName")}
            value={newAppName}
            onChange={(event) => setNewAppName(event.target.value)}
          />
          <AiAppOwnerScopeFields
            owner={newOwner}
            organizationScope={newOrganizationScope}
            onOwnerChange={setNewOwner}
            onOrganizationScopeChange={setNewOrganizationScope}
            testIdPrefix="ai-app-create"
          />
        </Space>
      </Modal>
    </Space>
  );
}
