/** P1-08 · AI 应用管理页（管理区）：卡片 / 详情 / 状态流转 / 差异 / 操作历史。
 *
 * APP-01 · V1.5.1：新增「设计器入口」（八步向导）。向导关闭后本页行为不变
 * （原管理页与已存草稿保留）。
 *
 * 可用性（规范 §2.1）：页面顶部有**中文说明**（这页干什么 / 几步工作流 /
 * 副作用边界），让用户不看文档就能走完流程。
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
  Tooltip,
  Typography,
} from "antd";
import { useTranslation } from "../i18n";
import HelpDrawer from "../components/common/HelpDrawer";
import PageHeader from "../components/layout/PageHeader";
import AiApplicationCard from "../components/aiApplications/AiApplicationCard";
import AiApplicationDetailPanel from "../components/aiApplications/AiApplicationDetailPanel";
import AiAppDesignerWizard from "../components/aiApplications/AiAppDesignerWizard";
import AiAppFieldGuide from "../components/aiApplications/AiAppFieldGuide";
import AiAppOwnerScopeFields from "../components/aiApplications/AiAppOwnerScopeFields";
import { isValidAppKey } from "../components/aiApplications/aiAppGuards";
import { errorCodeHint } from "../components/aiApplications/aiAppLabels";
import {
  aiApplicationErrorStatus,
  createAiApplication,
  getAiApplication,
  isAiApplicationTimeout,
  listAiApplications,
  aiApplicationValidationDetail,
  aiApplicationErrorCode,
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
  /** Q4-C04：服务端 403（非管理员）⇒ 不渲染任何设计面入口（新建/设计器/详情）。
   *  运行者不可进入设计面（fail-closed：界面不挂写面，服务端 403 兜底）。 */
  const [authDenied, setAuthDenied] = useState(false);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [detail, setDetail] = useState<AiApplication | null>(null);
  /** ⚠️ `detail` 属于**哪个应用**（避免把上一个应用的详情喂给设计器）。 */
  const [detailKey, setDetailKey] = useState<string | null>(null);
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
      // 业务错误码 ⇒ 中文 + 可操作（保留原码便于反查）。
      const code = aiApplicationErrorCode(err);
      const hint = code ? errorCodeHint(t, code) : "";
      return t("aiApplications.loadFailed", {
        detail: hint
          ? `${code} —— ${hint}`
          : status !== undefined
            ? `HTTP ${status}`
            : String(err),
      });
    },
    [t],
  );

  const loadList = useCallback(async (): Promise<void> => {
    setError(null);
    setAuthDenied(false);
    try {
      setApps(await listAiApplications());
    } catch (err: unknown) {
      setAuthDenied(aiApplicationErrorStatus(err) === 403);
      setError(describeError(err));
    } finally {
      setLoading(false);
    }
  }, [describeError]);

  const loadDetail = useCallback(
    async (appKey: string): Promise<void> => {
      setDetailLoading(true);
      try {
        const next = await getAiApplication(appKey);
        setDetail(next);
        setDetailKey(next.appKey);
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
      setAuthDenied(false);
    } catch (err: unknown) {
      setAuthDenied(aiApplicationErrorStatus(err) === 403);
      setError(describeError(err));
    }
    if (selectedKey) {
      try {
        const next = await getAiApplication(selectedKey);
        setDetail(next);
        setDetailKey(next.appKey);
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
      setDetailKey(next.appKey);
      void refreshAll();
    },
    [refreshAll],
  );

  /** 应用稳定键的**前端校验**（与后端同口径）⇒ 别让用户点完创建才吃 422。 */
  const appKeyInvalid =
    newAppKey.trim() !== "" && !isValidAppKey(newAppKey);
  const createDisabled =
    newAppKey.trim() === "" || newAppName.trim() === "" || appKeyInvalid;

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
      setDetailKey(created.appKey);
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

  if (authDenied) {
    return (
      <Space
        direction="vertical"
        size="middle"
        style={{ width: "100%" }}
        data-testid="ai-app-auth-denied"
      >
        <PageHeader
          title={t("aiApplications.title")}
          toolbar={
            <Typography.Text type="secondary">
              {t("aiApplications.subtitle")}
            </Typography.Text>
          }
        />
        <Alert
          type="error"
          showIcon
          role="alert"
          message={error ?? t("aiApplications.authFailed")}
        />
      </Space>
    );
  }

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <PageHeader
        title={t("aiApplications.title")}
        actions={
          <Space wrap align="center">
            <Tooltip title={t("aiApplications.actionHints.refresh")}>
              <Button
                data-testid="ai-app-refresh"
                data-hint={t("aiApplications.actionHints.refresh")}
                onClick={() => void refreshAll()}
              >
                {t("aiApplications.refresh")}
              </Button>
            </Tooltip>
            <Tooltip title={t("aiApplications.actionHints.newApp")}>
              <Button
                data-testid="ai-app-designer-open"
                data-hint={t("aiApplications.actionHints.newApp")}
                onClick={() => setCreateOpen(true)}
              >
                {t("aiApplications.designer.newApp")}
              </Button>
            </Tooltip>
            <HelpDrawer
              title={t("ui02.help.title", { page: t("aiApplications.title") })}
              triggerAriaLabel={t("ui02.help.triggerLabel", {
                page: t("aiApplications.title"),
              })}
              triggerTestId="ui02-ai-applications-help-trigger"
              drawerTestId="ui02-ai-applications-help-content"
            >
              <Space direction="vertical" size={4} style={{ width: "100%" }}>
                <Typography.Text strong>
                  {t("aiApplications.guideTitle")}
                </Typography.Text>
                <Typography.Text>{t("aiApplications.guidePurpose")}</Typography.Text>
                <Typography.Text>
                  <Typography.Text strong>
                    {t("aiApplications.guideWorkflowTitle")}
                  </Typography.Text>
                  {`：${t("aiApplications.guideWorkflow")}`}
                </Typography.Text>
                <Typography.Text type="secondary">
                  {t("aiApplications.guideContractHint")}
                </Typography.Text>
              </Space>
            </HelpDrawer>
          </Space>
        }
        toolbar={
          <Typography.Text type="secondary">
            {t("aiApplications.subtitle")}
          </Typography.Text>
        }
      />

      <Alert
        type="info"
        showIcon
        data-testid="ai-app-page-intro"
        role="note"
        message={t("aiApplications.guideSideEffectTitle")}
        description={t("aiApplications.guideSideEffect")}
      />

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
            onUpdated={(next) => {
              setDetail(next);
              setDetailKey(next.appKey);
            }}
            onRefresh={refreshAll}
          />
        </div>
      ) : null}

      {designerKey !== null ? (
        <div data-testid="ai-app-designer">
          <AiAppDesignerWizard
            appKey={designerKey}
            app={designerKey === selectedKey && detailKey === designerKey ? detail : null}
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
        okButtonProps={{ disabled: createDisabled }}
        onOk={() => void handleCreateApp()}
        onCancel={() => setCreateOpen(false)}
      >
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          {createError ? (
            <Alert type="error" showIcon role="alert" message={createError} />
          ) : null}
          {newAppKey.trim() === "" || newAppName.trim() === "" ? (
            <Typography.Text
              type="warning"
              data-testid="ai-app-create-required-hint"
            >
              {t("aiApplications.designer.createRequired")}
            </Typography.Text>
          ) : null}
          {appKeyInvalid ? (
            <Alert
              type="warning"
              showIcon
              role="alert"
              data-testid="ai-app-create-key-invalid"
              message={t("aiApplications.designer.createKeyInvalid")}
            />
          ) : null}
          <AiAppFieldGuide
            label={t("aiApplications.appKey")}
            module="meta"
            hint={t("aiApplications.fieldGuide.createKeyHint")}
          >
            <Input
              data-testid="ai-app-create-key"
              aria-label={t("aiApplications.appKey")}
              placeholder={t("aiApplications.appKey")}
              value={newAppKey}
              onChange={(event) => setNewAppKey(event.target.value)}
            />
          </AiAppFieldGuide>
          <AiAppFieldGuide
            label={t("aiApplications.designer.appName")}
            module="meta"
            hint={t("aiApplications.designer.appNameHint")}
          >
            <Input
              data-testid="ai-app-create-name"
              aria-label={t("aiApplications.designer.appName")}
              placeholder={t("aiApplications.designer.appName")}
              value={newAppName}
              onChange={(event) => setNewAppName(event.target.value)}
            />
          </AiAppFieldGuide>
          <AiAppFieldGuide
            label={t("aiApplications.designer.ownerScopeLabel")}
            module="meta"
            hint={t("aiApplications.fieldGuide.ownerHint")}
          >
            <AiAppOwnerScopeFields
              owner={newOwner}
              organizationScope={newOrganizationScope}
              onOwnerChange={setNewOwner}
              onOrganizationScopeChange={setNewOrganizationScope}
              testIdPrefix="ai-app-create"
            />
          </AiAppFieldGuide>
        </Space>
      </Modal>
    </Space>
  );
}
