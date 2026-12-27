/** AI 应用详情面板：版本列表 / 校验结果 / 灰度与发布 / 差异 / 操作历史。
 *
 * 可用性（规范 §1.1 / §1.2 / §2.2 / §2.3 / §2.4）：
 * - 状态 / 校验 / 审计动作 / 授权主体一律走 i18n 标签（**未知值回退原值**）；
 * - 契约标识符（应用稳定键 / 组织编码 / 清单字段路径）**保留原键 + 中文解释**；
 * - 表格每列有「这一列是什么」的说明；
 * - 每个动作按钮有**一句话说明**，禁用时给出**为什么**（= 后端拒绝前提）。
 */
import { useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Empty,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Tooltip,
  Typography,
} from "antd";
import { useTranslation } from "../../i18n";
import {
  aiApplicationErrorCode,
  aiApplicationErrorStatus,
  disableAiApplication,
  enableAiApplication,
  getAiApplicationDiff,
  getAiApplicationHistory,
  grayAiApplicationVersion,
  isAiApplicationTimeout,
  publishAiApplicationVersion,
  retireAiApplication,
  retireAiApplicationVersion,
  rollbackAiApplication,
  validateAiApplicationVersion,
  withdrawAiApplicationGray,
} from "../../api/aiApplications";
import AiAppActionButton from "./AiAppActionButton";
import AiAppReadOnlyModals from "./AiAppReadOnlyModals";
import { buildVersionColumns } from "./AiAppVersionColumns";
import { errorCodeHint } from "./aiAppLabels";
import {
  AiAppGrantsBlock,
  AiAppMetaBlock,
  AiAppStatusTag,
  AiAppValidationBlock,
} from "./AiAppDetailBlocks";
import {
  canDisableApp,
  canEnableApp,
  canRetireApp,
  canWithdrawGray,
} from "./aiAppGuards";
import type {
  AiApplication,
  AiApplicationAuditEntry,
  AiApplicationVersion,
  AiApplicationVersionDiff,
} from "../../types/aiApplications";

export interface AiApplicationDetailPanelProps {
  app: AiApplication;
  onUpdated: (next: AiApplication) => void;
  onRefresh: () => Promise<void>;
}

interface NoticeState {
  type: "success" | "warning" | "error";
  text: string;
}

function parseList(text: string): string[] {
  return Array.from(
    new Set(
      text
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean),
    ),
  );
}

export default function AiApplicationDetailPanel({
  app,
  onUpdated,
  onRefresh,
}: AiApplicationDetailPanelProps) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [selectedVersionNo, setSelectedVersionNo] = useState<number | null>(
    app.activeVersionNo ?? app.latestVersionNo ?? null,
  );

  const [grayVersionNo, setGrayVersionNo] = useState<number | null>(null);
  const [grayRoles, setGrayRoles] = useState("");
  const [grayUsers, setGrayUsers] = useState("");
  const [grayOrgs, setGrayOrgs] = useState("");
  const [grayError, setGrayError] = useState<string | null>(null);

  const [rollbackOpen, setRollbackOpen] = useState(false);
  const [rollbackTarget, setRollbackTarget] = useState<number | null>(null);
  const [rollbackError, setRollbackError] = useState<string | null>(null);

  const [diffOpen, setDiffOpen] = useState(false);
  const [fromVersionNo, setFromVersionNo] = useState<number | null>(
    app.versions[0]?.versionNo ?? null,
  );
  const [toVersionNo, setToVersionNo] = useState<number | null>(
    app.latestVersionNo ?? app.activeVersionNo ?? null,
  );
  const [diff, setDiff] = useState<AiApplicationVersionDiff | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);

  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyRows, setHistoryRows] = useState<AiApplicationAuditEntry[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  const versionOptions = useMemo(
    () =>
      app.versions.map((item) => ({
        value: item.versionNo,
        label: `v${item.versionNo}`,
      })),
    [app.versions],
  );

  /** 可作为回退目标的版本（**已发布**且不是当前生效版本）。 */
  const rollbackOptions = useMemo(
    () =>
      app.versions
        .filter(
          (item) => item.status === "PUBLISHED" && item.versionNo !== app.activeVersionNo,
        )
        .map((item) => ({ value: item.versionNo, label: `v${item.versionNo}` })),
    [app.activeVersionNo, app.versions],
  );

  const selectedVersion =
    app.versions.find((item) => item.versionNo === selectedVersionNo) ??
    app.versions[app.versions.length - 1] ??
    null;
  const validation = selectedVersion?.validationResult ?? null;

  const errorText = (err: unknown): string => {
    if (isAiApplicationTimeout(err)) return t("aiApplications.timeout");
    if (aiApplicationErrorStatus(err) === 403) return t("aiApplications.authFailed");
    const message = err instanceof Error ? err.message : String(err);
    // ⚠️ 业务错误码 ⇒ 中文 + 可操作（保留原码便于反查）。
    const code = aiApplicationErrorCode(err);
    const hint = code ? errorCodeHint(t, code) : "";
    return t("aiApplications.actionFailed", {
      detail: hint ? `${code} —— ${hint}（${message}）` : message,
    });
  };

  const handleError = async (err: unknown): Promise<void> => {
    if (aiApplicationErrorStatus(err) === 409) {
      const code = aiApplicationErrorCode(err);
      const hint = code ? errorCodeHint(t, code) : "";
      setConflict(
        `${t("aiApplications.conflictTitle")}：${t("aiApplications.conflictHint")}${
          code ? ` (${code}${hint ? ` —— ${hint}` : ""})` : ""
        }`,
      );
      await onRefresh();
      return;
    }
    setNotice({ type: "error", text: errorText(err) });
  };

  const runAction = async (
    fn: () => Promise<AiApplication>,
  ): Promise<void> => {
    setBusy(true);
    setConflict(null);
    setNotice(null);
    try {
      const next = await fn();
      onUpdated(next);
      setNotice({ type: "success", text: t("aiApplications.actionSuccess") });
      await onRefresh();
    } catch (err: unknown) {
      await handleError(err);
    } finally {
      setBusy(false);
    }
  };

  const onValidate = async (versionNo: number): Promise<void> => {
    setBusy(true);
    setConflict(null);
    setNotice(null);
    try {
      const result = await validateAiApplicationVersion(app.appKey, versionNo);
      setSelectedVersionNo(versionNo);
      setNotice({
        type: result.valid ? "success" : "warning",
        text: result.valid
          ? t("aiApplications.validationOk")
          : t("aiApplications.validationErrors"),
      });
      await onRefresh();
    } catch (err: unknown) {
      await handleError(err);
    } finally {
      setBusy(false);
    }
  };

  const openGray = (versionNo: number): void => {
    setGrayVersionNo(versionNo);
    setGrayRoles("");
    setGrayUsers("");
    setGrayOrgs("");
    setGrayError(null);
  };

  const grayAudienceReady =
    grayRoles.trim() !== "" || grayUsers.trim() !== "" || grayOrgs.trim() !== "";

  const submitGray = async (): Promise<void> => {
    if (grayVersionNo === null) return;
    const audience = {
      roles: parseList(grayRoles),
      userIds: parseList(grayUsers),
      organizations: parseList(grayOrgs),
    };
    if (
      audience.roles.length === 0 &&
      audience.userIds.length === 0 &&
      audience.organizations.length === 0
    ) {
      setGrayError(t("aiApplications.audienceRequired"));
      return;
    }
    await runAction(() =>
      grayAiApplicationVersion(
        app.appKey,
        grayVersionNo,
        audience,
        app.revision,
      ),
    );
    setGrayVersionNo(null);
  };

  const submitRollback = async (): Promise<void> => {
    if (rollbackTarget === null) {
      setRollbackError(t("aiApplications.rollbackRequired"));
      return;
    }
    await runAction(() =>
      rollbackAiApplication(app.appKey, rollbackTarget, app.revision),
    );
    setRollbackOpen(false);
    setRollbackTarget(null);
  };

  const openDiff = async (): Promise<void> => {
    setDiffOpen(true);
    setDiffLoading(true);
    setDiff(null);
    try {
      if (fromVersionNo !== null && toVersionNo !== null) {
        setDiff(
          await getAiApplicationDiff(app.appKey, fromVersionNo, toVersionNo),
        );
      }
    } catch (err: unknown) {
      await handleError(err);
    } finally {
      setDiffLoading(false);
    }
  };

  const openHistory = async (): Promise<void> => {
    setHistoryOpen(true);
    setHistoryLoading(true);
    try {
      setHistoryRows(await getAiApplicationHistory(app.appKey));
    } catch (err: unknown) {
      await handleError(err);
    } finally {
      setHistoryLoading(false);
    }
  };

  const versionColumns = buildVersionColumns({
    app,
    busy,
    t,
    onValidate: (versionNo) => void onValidate(versionNo),
    onOpenGray: openGray,
    onPublish: (versionNo) =>
      void runAction(() =>
        publishAiApplicationVersion(app.appKey, versionNo, app.revision),
      ),
    onOpenRollback: (versionNo) => {
      setRollbackTarget(versionNo);
      setRollbackError(null);
      setRollbackOpen(true);
    },
    onRetireVersion: (versionNo) =>
      void runAction(() =>
        retireAiApplicationVersion(app.appKey, versionNo, app.revision),
      ),
    onView: (versionNo) => setSelectedVersionNo(versionNo),
  });

  const withdrawGuard = canWithdrawGray(app);
  const disableGuard = canDisableApp(app);
  const enableGuard = canEnableApp(app);
  const retireGuard = canRetireApp(app);

  return (
    <Card
      size="small"
      title={
        <Space wrap size={8}>
          <span>{app.name}</span>
          <AiAppStatusTag status={app.status} />
          <Tooltip title={t("aiApplications.columnHints.revision")}>
            <Typography.Text type="secondary">
              {t("aiApplications.updateExpectedRevision", { revision: app.revision })}
            </Typography.Text>
          </Tooltip>
        </Space>
      }
      extra={
        <Space wrap size={6}>
          <Tooltip title={t("aiApplications.actionHints.refresh")}>
            <Button
              size="small"
              disabled={busy}
              data-hint={t("aiApplications.actionHints.refresh")}
              onClick={() => void onRefresh()}
            >
              {t("aiApplications.refresh")}
            </Button>
          </Tooltip>
          <Tooltip title={t("aiApplications.actionHints.compare")}>
            <Button
              size="small"
              data-testid="ai-app-diff-open"
              data-hint={t("aiApplications.actionHints.compare")}
              onClick={() => void openDiff()}
            >
              {t("aiApplications.compare")}
            </Button>
          </Tooltip>
          <Tooltip title={t("aiApplications.actionHints.history")}>
            <Button
              size="small"
              data-testid="ai-app-history-open"
              data-hint={t("aiApplications.actionHints.history")}
              onClick={() => void openHistory()}
            >
              {t("aiApplications.historyTitle")}
            </Button>
          </Tooltip>
          {app.grayVersionNo !== null ? (
            <AiAppActionButton
              testId="ai-app-withdraw-gray"
              label={t("aiApplications.withdrawGray")}
              hint={t("aiApplications.actionHints.withdrawGray")}
              disabledReason={withdrawGuard.allowed || withdrawGuard.reasonKey === null ? null : t(withdrawGuard.reasonKey)}
              disabled={busy || !withdrawGuard.allowed}
              onClick={() =>
                void runAction(() =>
                  withdrawAiApplicationGray(app.appKey, app.revision),
                )
              }
            />
          ) : null}
          {app.status === "ACTIVE" ? (
            <AiAppActionButton
              testId="ai-app-disable"
              label={t("aiApplications.disable")}
              hint={t("aiApplications.actionHints.disable")}
              disabledReason={disableGuard.allowed || disableGuard.reasonKey === null ? null : t(disableGuard.reasonKey)}
              disabled={busy || !disableGuard.allowed}
              danger
              onClick={() =>
                void runAction(() =>
                  disableAiApplication(app.appKey, app.revision),
                )
              }
            />
          ) : null}
          {app.status === "DISABLED" ? (
            <AiAppActionButton
              testId="ai-app-enable"
              label={t("aiApplications.enable")}
              hint={t("aiApplications.actionHints.enable")}
              disabledReason={enableGuard.allowed || enableGuard.reasonKey === null ? null : t(enableGuard.reasonKey)}
              disabled={busy || !enableGuard.allowed}
              onClick={() =>
                void runAction(() =>
                  enableAiApplication(app.appKey, app.revision),
                )
              }
            />
          ) : null}
          {app.status !== "RETIRED" ? (
            <AiAppActionButton
              testId="ai-app-retire"
              label={t("aiApplications.retire")}
              hint={t("aiApplications.actionHints.retire")}
              disabledReason={retireGuard.allowed || retireGuard.reasonKey === null ? null : t(retireGuard.reasonKey)}
              disabled={busy || !retireGuard.allowed}
              danger
              onClick={() =>
                void runAction(() =>
                  retireAiApplication(app.appKey, app.revision),
                )
              }
            />
          ) : null}
        </Space>
      }
    >
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        {conflict ? (
          <Alert type="warning" showIcon role="alert" message={conflict} />
        ) : null}
        {notice ? (
          <Alert
            type={notice.type}
            showIcon
            role="alert"
            message={notice.text}
          />
        ) : null}

        <AiAppMetaBlock app={app} />

        <AiAppValidationBlock
          versionNo={selectedVersion ? selectedVersion.versionNo : null}
          validation={validation}
        />

        <Table<AiApplicationVersion>
          rowKey="versionNo"
          size="small"
          columns={versionColumns}
          dataSource={app.versions}
          pagination={false}
          scroll={{ x: 980 }}
          locale={{ emptyText: <Empty description={t("aiApplications.noVersions")} /> }}
        />

        <AiAppGrantsBlock app={app} />
      </Space>

      <Modal
        open={grayVersionNo !== null}
        title={t("aiApplications.grayTitle", {
          version: grayVersionNo ?? "",
        })}
        okText={t("aiApplications.graySubmit")}
        cancelText={t("aiApplications.cancel")}
        confirmLoading={busy}
        // ⚠️ 受众为空时**前置禁用**（后端必然 422）⇒ 不让用户点完才炸。
        okButtonProps={{ disabled: !grayAudienceReady }}
        onOk={() => void submitGray()}
        onCancel={() => setGrayVersionNo(null)}
      >
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          <Typography.Text type="secondary">
            {t("aiApplications.audienceHint")}
          </Typography.Text>
          {grayError ? (
            <Alert type="error" showIcon message={grayError} />
          ) : null}
          {!grayAudienceReady ? (
            <Typography.Text type="warning">
              {t("aiApplications.guardHints.audienceRequired")}
            </Typography.Text>
          ) : null}
          <Input
            aria-label={t("aiApplications.audienceRoles")}
            placeholder={t("aiApplications.audienceRoles")}
            value={grayRoles}
            onChange={(event) => setGrayRoles(event.target.value)}
          />
          <Input
            aria-label={t("aiApplications.audienceUsers")}
            placeholder={t("aiApplications.audienceUsers")}
            value={grayUsers}
            onChange={(event) => setGrayUsers(event.target.value)}
          />
          <Input
            aria-label={t("aiApplications.audienceOrganizations")}
            placeholder={t("aiApplications.audienceOrganizations")}
            value={grayOrgs}
            onChange={(event) => setGrayOrgs(event.target.value)}
          />
        </Space>
      </Modal>

      <Modal
        open={rollbackOpen}
        title={t("aiApplications.rollbackTitle")}
        okText={t("aiApplications.rollbackSubmit")}
        cancelText={t("aiApplications.cancel")}
        confirmLoading={busy}
        okButtonProps={{ disabled: rollbackTarget === null }}
        onOk={() => void submitRollback()}
        onCancel={() => setRollbackOpen(false)}
      >
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          <Typography.Text type="secondary">
            {t("aiApplications.rollbackHint")}
          </Typography.Text>
          {rollbackError ? (
            <Alert type="error" showIcon message={rollbackError} />
          ) : null}
          {rollbackOptions.length === 0 ? (
            <Alert
              type="warning"
              showIcon
              message={t("aiApplications.rollbackNoTarget")}
            />
          ) : null}
          <Select<number>
            aria-label={t("aiApplications.targetVersion")}
            style={{ width: "100%" }}
            placeholder={t("aiApplications.targetVersionPlaceholder")}
            value={rollbackTarget ?? undefined}
            options={rollbackOptions}
            onChange={(value: number) => {
              setRollbackTarget(value);
              setRollbackError(null);
            }}
          />
        </Space>
      </Modal>

      <AiAppReadOnlyModals
        t={t}
        versionOptions={versionOptions}
        fromVersionNo={fromVersionNo}
        toVersionNo={toVersionNo}
        onFromVersionChange={setFromVersionNo}
        onToVersionChange={setToVersionNo}
        diffOpen={diffOpen}
        diffLoading={diffLoading}
        diff={diff}
        onOpenDiff={() => void openDiff()}
        onCloseDiff={() => setDiffOpen(false)}
        historyOpen={historyOpen}
        historyLoading={historyLoading}
        historyRows={historyRows}
        onCloseHistory={() => setHistoryOpen(false)}
      />
    </Card>
  );
}
