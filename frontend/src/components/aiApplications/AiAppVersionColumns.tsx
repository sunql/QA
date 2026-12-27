/** AI 应用详情 · **版本列表的列定义**（列说明 + 动作禁用原因）。
 *
 * 规范：《界面可用性与可理解性规范》§2.3（表格每列要能被解释）+
 * §2.4（禁用条件 = 后端该动作的**全部拒绝前提**）。
 *
 * ⚠️ 单独成文件：`AiApplicationDetailPanel.tsx` 已接近 800 行上限。
 */
import { Tag, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import AiAppActionButton from "./AiAppActionButton";
import {
  canGrayVersion,
  canPublishVersion,
  canRetireVersion,
  canRollbackTo,
  canValidateVersion,
} from "./aiAppGuards";
import { appStatusLabel, type Translate, validationStatusLabel } from "./aiAppLabels";
import type { AiApplication, AiApplicationVersion } from "../../types/aiApplications";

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

export interface AiAppVersionColumnsParams {
  app: AiApplication;
  busy: boolean;
  t: Translate;
  onValidate: (versionNo: number) => void;
  onOpenGray: (versionNo: number) => void;
  onPublish: (versionNo: number) => void;
  onOpenRollback: (versionNo: number) => void;
  onRetireVersion: (versionNo: number) => void;
  onView: (versionNo: number) => void;
}

/** 表头带「这一列是什么」的说明（规范 §2.3）。 */
function header(title: string, hint: string) {
  return (
    <Tooltip title={hint}>
      <span data-hint={hint}>{title}</span>
    </Tooltip>
  );
}

/** 版本列表的列定义。 */
export function buildVersionColumns(
  params: AiAppVersionColumnsParams,
): ColumnsType<AiApplicationVersion> {
  const { app, busy, t } = params;
  return [
    {
      title: header(t("aiApplications.versionNo"), t("aiApplications.columnHints.versionNo")),
      dataIndex: "versionNo",
      render: (no: number) => `v${no}`,
    },
    {
      title: header(t("aiApplications.status"), t("aiApplications.columnHints.status")),
      dataIndex: "status",
      render: (value: string) => (
        <Tag color={STATUS_COLORS[value] ?? "default"}>
          {appStatusLabel(t, value)}
        </Tag>
      ),
    },
    {
      title: header(
        t("aiApplications.validationStatus"),
        t("aiApplications.columnHints.validationStatus"),
      ),
      dataIndex: "validationStatus",
      render: (value: string) => (
        <Tag color={STATUS_COLORS[value] ?? "default"}>
          {validationStatusLabel(t, value)}
        </Tag>
      ),
    },
    {
      title: header(t("aiApplications.digest"), t("aiApplications.columnHints.digest")),
      dataIndex: "manifestDigest",
      render: (value: string) => (
        <Typography.Text code>{value.slice(0, 12)}</Typography.Text>
      ),
    },
    {
      title: header(
        t("aiApplications.changeReason"),
        t("aiApplications.columnHints.changeReason"),
      ),
      dataIndex: "changeReason",
      render: (value: string | null | undefined) => value ?? "—",
    },
    {
      title: t("aiApplications.actions"),
      key: "actions",
      render: (_: unknown, row: AiApplicationVersion) => (
        <VersionActions app={app} busy={busy} t={t} row={row} params={params} />
      ),
    },
  ];
}

/** 版本行的动作按钮组（禁用原因来自后端拒绝前提）。 */
function VersionActions({
  app,
  busy,
  t,
  row,
  params,
}: {
  app: AiApplication;
  busy: boolean;
  t: Translate;
  row: AiApplicationVersion;
  params: AiAppVersionColumnsParams;
}) {
  const validateGuard = canValidateVersion(row);
  const grayGuard = canGrayVersion(app, row);
  const publishGuard = canPublishVersion(app, row);
  const rollbackGuard = canRollbackTo(app, row);
  const retireGuard = canRetireVersion(app, row);
  // ⚠️ 原因要给**中文**（`reasonKey` 是 i18n key ⇒ 这里翻译）。
  const reason = (guard: { allowed: boolean; reasonKey: string | null }): string | null =>
    guard.allowed || guard.reasonKey === null ? null : t(guard.reasonKey);
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
      <AiAppActionButton
        testId={`ai-action-validate-${row.versionNo}`}
        label={t("aiApplications.validate")}
        hint={t("aiApplications.actionHints.validate")}
        disabledReason={reason(validateGuard)}
        disabled={busy || !validateGuard.allowed}
        onClick={() => params.onValidate(row.versionNo)}
      />
      <AiAppActionButton
        testId={`ai-action-gray-${row.versionNo}`}
        label={t("aiApplications.gray")}
        hint={t("aiApplications.actionHints.gray")}
        disabledReason={reason(grayGuard)}
        disabled={busy || !grayGuard.allowed}
        onClick={() => params.onOpenGray(row.versionNo)}
      />
      <AiAppActionButton
        testId={`ai-action-publish-${row.versionNo}`}
        label={t("aiApplications.publish")}
        hint={t("aiApplications.actionHints.publish")}
        disabledReason={reason(publishGuard)}
        disabled={busy || !publishGuard.allowed}
        primary
        onClick={() => params.onPublish(row.versionNo)}
      />
      <AiAppActionButton
        testId={`ai-action-rollback-${row.versionNo}`}
        label={t("aiApplications.rollback")}
        hint={t("aiApplications.actionHints.rollback")}
        disabledReason={reason(rollbackGuard)}
        disabled={busy || !rollbackGuard.allowed}
        onClick={() => params.onOpenRollback(row.versionNo)}
      />
      <AiAppActionButton
        testId={`ai-action-retire-${row.versionNo}`}
        label={t("aiApplications.retireVersion")}
        hint={t("aiApplications.actionHints.retireVersion")}
        disabledReason={reason(retireGuard)}
        disabled={busy || !retireGuard.allowed}
        danger
        onClick={() => params.onRetireVersion(row.versionNo)}
      />
      {/* ⚠️ 「查看校验」是**只读**动作 ⇒ **不受**禁用限制（规范 §2.4 尾注）。 */}
      <AiAppActionButton
        testId={`ai-action-view-${row.versionNo}`}
        label={t("aiApplications.viewValidation")}
        hint={t("aiApplications.actionHints.viewValidation")}
        link
        onClick={() => params.onView(row.versionNo)}
      />
    </div>
  );
}
