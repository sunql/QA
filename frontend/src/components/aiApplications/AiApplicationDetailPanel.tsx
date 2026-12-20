/** AI 应用详情面板：版本列表 / 校验结果 / 灰度与发布 / 差异 / 操作历史。 */
import { useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Empty,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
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

const STATUS_COLORS: Readonly<Record<string, string>> = {
  ACTIVE: "green",
  DISABLED: "orange",
  RETIRED: "default",
  DRAFT: "default",
  VALIDATED: "green",
  GRAY: "purple",
  PUBLISHED: "blue",
  INVALID: "red",
  UNVALIDATED: "default",
  VALID: "green",
};

function formatValue(value: unknown): string {
  if (value === undefined) return "—";
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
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
  const [rollbackTarget, setRollbackTarget] = useState("");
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

  const selectedVersion =
    app.versions.find((item) => item.versionNo === selectedVersionNo) ??
    app.versions[app.versions.length - 1] ??
    null;
  const validation = selectedVersion?.validationResult ?? null;

  const errorText = (err: unknown): string => {
    if (isAiApplicationTimeout(err)) return t("aiApplications.timeout");
    if (aiApplicationErrorStatus(err) === 403) return t("aiApplications.authFailed");
    const message = err instanceof Error ? err.message : String(err);
    return t("aiApplications.actionFailed", { detail: message });
  };

  const handleError = async (err: unknown): Promise<void> => {
    if (aiApplicationErrorStatus(err) === 409) {
      const code = aiApplicationErrorCode(err);
      setConflict(
        `${t("aiApplications.conflictTitle")}：${t("aiApplications.conflictHint")}${
          code ? ` (${code})` : ""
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
    const target = Number(rollbackTarget);
    if (!Number.isInteger(target) || target < 1) {
      setRollbackError(t("aiApplications.rollbackRequired"));
      return;
    }
    await runAction(() =>
      rollbackAiApplication(app.appKey, target, app.revision),
    );
    setRollbackOpen(false);
    setRollbackTarget("");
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

  const versionColumns: ColumnsType<AiApplicationVersion> = [
    {
      title: t("aiApplications.versionNo"),
      dataIndex: "versionNo",
      render: (no: number) => `v${no}`,
    },
    {
      title: t("aiApplications.status"),
      dataIndex: "status",
      render: (value: string) => (
        <Tag color={STATUS_COLORS[value] ?? "default"}>
          {t(`aiApplications.statusLabels.${value}`)}
        </Tag>
      ),
    },
    {
      title: t("aiApplications.validation"),
      dataIndex: "validationStatus",
      render: (value: string) => (
        <Tag color={STATUS_COLORS[value] ?? "default"}>
          {t(`aiApplications.validationLabels.${value}`)}
        </Tag>
      ),
    },
    {
      title: t("aiApplications.digest"),
      dataIndex: "manifestDigest",
      render: (value: string) => (
        <Typography.Text code>{value.slice(0, 12)}</Typography.Text>
      ),
    },
    {
      title: t("aiApplications.changeReason"),
      dataIndex: "changeReason",
      render: (value: string | null | undefined) => value ?? "—",
    },
    {
      title: t("aiApplications.actions"),
      key: "actions",
      render: (_: unknown, row: AiApplicationVersion) => (
        <Space wrap size={4}>
          {(row.status === "DRAFT" || row.status === "VALIDATED") && (
            <Button
              size="small"
              disabled={busy}
              data-testid={`ai-action-validate-${row.versionNo}`}
              onClick={() => void onValidate(row.versionNo)}
            >
              {t("aiApplications.validate")}
            </Button>
          )}
          {row.status === "VALIDATED" && row.validationStatus === "VALID" && (
            <Button
              size="small"
              disabled={busy}
              data-testid={`ai-action-gray-${row.versionNo}`}
              onClick={() => openGray(row.versionNo)}
            >
              {t("aiApplications.gray")}
            </Button>
          )}
          {(row.status === "GRAY" || (row.status === "VALIDATED" && row.validationStatus === "VALID")) && (
            <Button
              size="small"
              type="primary"
              disabled={busy}
              data-testid={`ai-action-publish-${row.versionNo}`}
              onClick={() =>
                void runAction(() =>
                  publishAiApplicationVersion(
                    app.appKey,
                    row.versionNo,
                    app.revision,
                  ),
                )
              }
            >
              {t("aiApplications.publish")}
            </Button>
          )}
          {row.status === "PUBLISHED" && app.activeVersionNo !== row.versionNo && (
            <Button
              size="small"
              disabled={busy}
              data-testid={`ai-action-rollback-${row.versionNo}`}
              onClick={() => {
                setRollbackTarget(String(row.versionNo));
                setRollbackError(null);
                setRollbackOpen(true);
              }}
            >
              {t("aiApplications.rollback")}
            </Button>
          )}
          {row.status !== "RETIRED" && app.activeVersionNo !== row.versionNo && (
            <Button
              size="small"
              danger
              disabled={busy}
              data-testid={`ai-action-retire-${row.versionNo}`}
              onClick={() =>
                void runAction(() =>
                  retireAiApplicationVersion(
                    app.appKey,
                    row.versionNo,
                    app.revision,
                  ),
                )
              }
            >
              {t("aiApplications.retireVersion")}
            </Button>
          )}
          <Button
            size="small"
            type="link"
            data-testid={`ai-action-view-${row.versionNo}`}
            onClick={() => setSelectedVersionNo(row.versionNo)}
          >
            {t("aiApplications.viewValidation")}
          </Button>
        </Space>
      ),
    },
  ];

  const diffColumns: ColumnsType<AiApplicationVersionDiff["changes"][number]> = [
    { title: t("aiApplications.diffPath"), dataIndex: "path" },
    {
      title: t("aiApplications.diffBefore"),
      dataIndex: "before",
      render: (value: unknown) => formatValue(value),
    },
    {
      title: t("aiApplications.diffAfter"),
      dataIndex: "after",
      render: (value: unknown) => formatValue(value),
    },
  ];

  const historyColumns: ColumnsType<AiApplicationAuditEntry> = [
    { title: t("aiApplications.historyTime"), dataIndex: "createdAt" },
    {
      title: t("aiApplications.historyAction"),
      dataIndex: "action",
      render: (value: string) => <Tag>{value}</Tag>,
    },
    { title: t("aiApplications.historyActor"), dataIndex: "actor" },
    { title: t("aiApplications.historyEvent"), dataIndex: "eventType" },
  ];

  return (
    <Card
      size="small"
      title={
        <Space wrap size={8}>
          <span>{app.name}</span>
          <Tag color={STATUS_COLORS[app.status] ?? "default"}>
            {t(`aiApplications.statusLabels.${app.status}`)}
          </Tag>
          <Typography.Text type="secondary">
            {t("aiApplications.updateExpectedRevision", { revision: app.revision })}
          </Typography.Text>
        </Space>
      }
      extra={
        <Space wrap size={6}>
          <Button size="small" disabled={busy} onClick={() => void onRefresh()}>
            {t("aiApplications.refresh")}
          </Button>
          <Button
            size="small"
            data-testid="ai-app-diff-open"
            onClick={() => void openDiff()}
          >
            {t("aiApplications.compare")}
          </Button>
          <Button
            size="small"
            data-testid="ai-app-history-open"
            onClick={() => void openHistory()}
          >
            {t("aiApplications.historyTitle")}
          </Button>
          {app.grayVersionNo !== null ? (
            <Button
              size="small"
              disabled={busy}
              data-testid="ai-app-withdraw-gray"
              onClick={() =>
                void runAction(() =>
                  withdrawAiApplicationGray(app.appKey, app.revision),
                )
              }
            >
              {t("aiApplications.withdrawGray")}
            </Button>
          ) : null}
          {app.status === "ACTIVE" ? (
            <Button
              size="small"
              danger
              disabled={busy}
              data-testid="ai-app-disable"
              onClick={() =>
                void runAction(() =>
                  disableAiApplication(app.appKey, app.revision),
                )
              }
            >
              {t("aiApplications.disable")}
            </Button>
          ) : null}
          {app.status === "DISABLED" ? (
            <Button
              size="small"
              disabled={busy}
              data-testid="ai-app-enable"
              onClick={() =>
                void runAction(() =>
                  enableAiApplication(app.appKey, app.revision),
                )
              }
            >
              {t("aiApplications.enable")}
            </Button>
          ) : null}
          {app.status !== "RETIRED" ? (
            <Button
              size="small"
              danger
              disabled={busy}
              data-testid="ai-app-retire"
              onClick={() =>
                void runAction(() =>
                  retireAiApplication(app.appKey, app.revision),
                )
              }
            >
              {t("aiApplications.retire")}
            </Button>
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

        <Descriptions size="small" column={{ xs: 1, sm: 2, md: 3 }}>
          <Descriptions.Item label={t("aiApplications.appKey")}>
            {app.appKey}
          </Descriptions.Item>
          <Descriptions.Item label={t("aiApplications.owner")}>
            {app.owner ?? "—"}
          </Descriptions.Item>
          <Descriptions.Item label={t("aiApplications.orgScope")}>
            {app.organizationScope ?? t("aiApplications.orgScopeAll")}
          </Descriptions.Item>
          <Descriptions.Item label={t("aiApplications.activeVersion")}>
            {app.activeVersionNo ?? t("aiApplications.activeVersionNone")}
          </Descriptions.Item>
          <Descriptions.Item label={t("aiApplications.grayVersion")}>
            {app.grayVersionNo ?? t("aiApplications.grayVersionNone")}
          </Descriptions.Item>
          {app.disabledReason ? (
            <Descriptions.Item label={t("aiApplications.status")}>
              {app.disabledReason}
            </Descriptions.Item>
          ) : null}
        </Descriptions>

        <div data-testid="ai-validation-result">
          <Typography.Text strong>
            {t("aiApplications.validation")}
            {selectedVersion ? ` · v${selectedVersion.versionNo}` : ""}
          </Typography.Text>
          {validation === null ? (
            <Typography.Paragraph type="secondary">
              {t("aiApplications.noValidationResult")}
            </Typography.Paragraph>
          ) : (
            <Space direction="vertical" size={4} style={{ width: "100%" }}>
              <Tag color={validation.valid ? "green" : "red"}>
                {validation.valid
                  ? t("aiApplications.validationOk")
                  : t("aiApplications.validationErrors")}
              </Tag>
              {validation.errors.map((issue, index) => (
                <Alert
                  key={`${issue.field}:${issue.reason}:${index}`}
                  type="error"
                  showIcon
                  message={`${issue.field} · ${issue.reason}`}
                  description={`${issue.message} · ${t("aiApplications.fixEntry", { fix: issue.fixEntry })}`}
                />
              ))}
              {validation.warnings.map((issue, index) => (
                <Alert
                  key={`warn:${issue.field}:${index}`}
                  type="warning"
                  showIcon
                  message={`${issue.field} · ${issue.reason}`}
                  description={issue.message}
                />
              ))}
            </Space>
          )}
        </div>

        <Table<AiApplicationVersion>
          rowKey="versionNo"
          size="small"
          columns={versionColumns}
          dataSource={app.versions}
          pagination={false}
          scroll={{ x: 780 }}
          locale={{ emptyText: <Empty description={t("aiApplications.noVersions")} /> }}
        />

        <div>
          <Typography.Text strong>{t("aiApplications.grants")}</Typography.Text>
          {app.grants.length === 0 ? (
            <Typography.Paragraph type="secondary">
              {t("aiApplications.noGrants")}
            </Typography.Paragraph>
          ) : (
            <Space wrap size={6} style={{ marginTop: 6 }}>
              {app.grants.map((grant) => (
                <Tag key={grant.id}>
                  {grant.subjectType}:{grant.subjectKey}
                </Tag>
              ))}
            </Space>
          )}
        </div>
      </Space>

      <Modal
        open={grayVersionNo !== null}
        title={t("aiApplications.grayTitle", {
          version: grayVersionNo ?? "",
        })}
        okText={t("aiApplications.graySubmit")}
        cancelText={t("aiApplications.cancel")}
        confirmLoading={busy}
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
        onOk={() => void submitRollback()}
        onCancel={() => setRollbackOpen(false)}
      >
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          {rollbackError ? (
            <Alert type="error" showIcon message={rollbackError} />
          ) : null}
          <Input
            aria-label={t("aiApplications.targetVersion")}
            placeholder={t("aiApplications.targetVersionPlaceholder")}
            value={rollbackTarget}
            onChange={(event) => setRollbackTarget(event.target.value)}
          />
        </Space>
      </Modal>

      <Modal
        open={diffOpen}
        width={760}
        title={t("aiApplications.diffTitle")}
        footer={null}
        onCancel={() => setDiffOpen(false)}
      >
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          <Space wrap>
            <Select<number>
              aria-label={t("aiApplications.fromVersion")}
              style={{ width: 120 }}
              value={fromVersionNo ?? undefined}
              options={versionOptions}
              onChange={(value) => setFromVersionNo(value)}
            />
            <Typography.Text>→</Typography.Text>
            <Select<number>
              aria-label={t("aiApplications.toVersion")}
              style={{ width: 120 }}
              value={toVersionNo ?? undefined}
              options={versionOptions}
              onChange={(value) => setToVersionNo(value)}
            />
            <Button size="small" loading={diffLoading} onClick={() => void openDiff()}>
              {t("aiApplications.compare")}
            </Button>
          </Space>
          {diff && diff.changes.length === 0 ? (
            <Empty description={t("aiApplications.diffEmpty")} />
          ) : null}
          {diff && diff.changes.length > 0 ? (
            <Table
              rowKey={(row) => row.path}
              size="small"
              pagination={false}
              scroll={{ x: 620 }}
              columns={diffColumns}
              dataSource={diff.changes}
            />
          ) : null}
        </Space>
      </Modal>

      <Modal
        open={historyOpen}
        width={760}
        title={t("aiApplications.historyTitle")}
        footer={null}
        onCancel={() => setHistoryOpen(false)}
      >
        <Table<AiApplicationAuditEntry>
          rowKey="id"
          size="small"
          loading={historyLoading}
          pagination={false}
          scroll={{ x: 620 }}
          columns={historyColumns}
          dataSource={historyRows}
          locale={{
            emptyText: <Empty description={t("aiApplications.historyEmpty")} />,
          }}
        />
      </Modal>
    </Card>
  );
}
