/** AI 应用详情 · **只读展示区块**（应用元信息 / 校验结果 / 应用授权）。
 *
 * 规范 §1.2：契约标识符（应用稳定键 / 组织编码 / 清单字段路径）**保留原键**
 * 但旁边给中文解释；§2.3：每一项都有「这一列 / 这一项是什么」的说明。
 *
 * 单独成文件：`AiApplicationDetailPanel.tsx` 已接近 800 行上限，
 * 且要保持单个函数可读（抽块 ⇒ 主体函数只做编排）。
 */
import { Alert, Descriptions, Space, Tag, Tooltip, Typography } from "antd";
import { useTranslation } from "../../i18n";
import {
  appStatusLabel,
  manifestPathLabel,
  permissionLabel,
  reasonCodeLabel,
  subjectTypeLabel,
} from "./aiAppLabels";
import type {
  AiApplication,
  AiApplicationValidationResult,
} from "../../types/aiApplications";

/** 应用元信息（应用稳定键 / 负责人 / 组织范围 / 当前版本 / 灰度版本）。 */
export function AiAppMetaBlock({ app }: { app: AiApplication }) {
  const { t } = useTranslation();
  return (
    <Descriptions size="small" column={{ xs: 1, sm: 2, md: 3 }}>
      <Descriptions.Item label={t("aiApplications.appKey")}>
        <Tooltip title={t("aiApplications.columnHints.appKey")}>
          <span>{app.appKey}</span>
        </Tooltip>
      </Descriptions.Item>
      <Descriptions.Item label={t("aiApplications.owner")}>
        <Tooltip title={t("aiApplications.fieldGuide.ownerHint")}>
          <span>{app.owner ?? "—"}</span>
        </Tooltip>
      </Descriptions.Item>
      <Descriptions.Item label={t("aiApplications.orgScope")}>
        <Tooltip title={t("aiApplications.fieldGuide.orgScopeHint")}>
          <span>{app.organizationScope ?? t("aiApplications.orgScopeAll")}</span>
        </Tooltip>
      </Descriptions.Item>
      <Descriptions.Item label={t("aiApplications.activeVersion")}>
        <Tooltip title={t("aiApplications.columnHints.activeVersion")}>
          <span>{app.activeVersionNo ?? t("aiApplications.activeVersionNone")}</span>
        </Tooltip>
      </Descriptions.Item>
      <Descriptions.Item label={t("aiApplications.grayVersion")}>
        <Tooltip title={t("aiApplications.columnHints.grayVersion")}>
          <span>{app.grayVersionNo ?? t("aiApplications.grayVersionNone")}</span>
        </Tooltip>
      </Descriptions.Item>
      {app.disabledReason ? (
        <Descriptions.Item label={t("aiApplications.status")}>
          {app.disabledReason}
        </Descriptions.Item>
      ) : null}
    </Descriptions>
  );
}

/** 某个版本的**校验结果**（问题清单：中文解释 + 原键 / 原原因码）。 */
export function AiAppValidationBlock({
  versionNo,
  validation,
}: {
  versionNo: number | null;
  validation: AiApplicationValidationResult | null;
}) {
  const { t } = useTranslation();
  return (
    <div data-testid="ai-validation-result">
      <Typography.Text strong>
        {t("aiApplications.validation")}
        {versionNo !== null ? ` · v${versionNo}` : ""}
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
              message={issueTitle(t, issue.field, issue.reason)}
              description={`${issue.message} · ${t("aiApplications.fixEntry", { fix: issue.fixEntry })}`}
            />
          ))}
          {validation.warnings.map((issue, index) => (
            <Alert
              key={`warn:${issue.field}:${index}`}
              type="warning"
              showIcon
              message={issueTitle(t, issue.field, issue.reason)}
              description={issue.message}
            />
          ))}
        </Space>
      )}
    </div>
  );
}

/** 问题的标题：**中文解释（原键）· 中文解释（原原因码）**。 */
function issueTitle(
  t: (key: string) => string,
  field: string,
  reason: string,
): string {
  return `${manifestPathLabel(t, field)}（${field}）· ${reasonCodeLabel(t, reason)}（${reason}）`;
}

/** 应用授权（谁被授权使用本应用）。 */
export function AiAppGrantsBlock({ app }: { app: AiApplication }) {
  const { t } = useTranslation();
  return (
    <div>
      <Typography.Text strong>{t("aiApplications.grants")}</Typography.Text>
      {app.grants.length === 0 ? (
        <Typography.Paragraph type="secondary">
          {t("aiApplications.noGrants")}
        </Typography.Paragraph>
      ) : (
        <Space wrap size={6} style={{ marginTop: 6 }}>
          {app.grants.map((grant) => (
            <Tooltip
              key={grant.id}
              title={t("aiApplications.columnHints.grantPermission")}
            >
              <Tag>
                {subjectTypeLabel(t, grant.subjectType)} · {grant.subjectKey}
                （{permissionLabel(t, grant.permission)}）
              </Tag>
            </Tooltip>
          ))}
        </Space>
      )}
    </div>
  );
}

/** 卡片 / 面板标题上的应用状态标签。 */
export function AiAppStatusTag({ status }: { status: string }) {
  const { t } = useTranslation();
  const colors: Readonly<Record<string, string>> = {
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
  return <Tag color={colors[status] ?? "default"}>{appStatusLabel(t, status)}</Tag>;
}
