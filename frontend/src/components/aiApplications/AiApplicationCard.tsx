/** AI 应用卡片：当前版 / 负责人 / 校验结果 / 状态 + 查看详情。
 *
 * 可读性（规范 §1.1 / §1.2）：状态与校验结果走 i18n 标签（**未知值回退原值**），
 * 契约标识符（应用稳定键 / 组织编码）**保留原键**但旁边给中文解释。
 */
import { Button, Card, Space, Tag, Tooltip, Typography } from "antd";
import { useTranslation } from "../../i18n";
import { appStatusLabel, validationStatusLabel } from "./aiAppLabels";
import type { AiApplicationSummary } from "../../types/aiApplications";

export interface AiApplicationCardProps {
  app: AiApplicationSummary;
  selected: boolean;
  onSelect: (appKey: string) => void;
  /** 打开设计器（**已创建的应用也要能补维护**负责人 / 组织范围）。 */
  onOpenDesigner?: (appKey: string) => void;
}

const STATUS_COLORS: Readonly<Record<string, string>> = {
  ACTIVE: "green",
  DISABLED: "orange",
  RETIRED: "default",
  VALIDATED: "green",
  PUBLISHED: "blue",
  GRAY: "purple",
  DRAFT: "default",
  INVALID: "red",
  UNVALIDATED: "default",
  VALID: "green",
};

export default function AiApplicationCard({
  app,
  selected,
  onSelect,
  onOpenDesigner,
}: AiApplicationCardProps) {
  const { t } = useTranslation();
  const validationKey = app.latestValidationStatus ?? "UNVALIDATED";
  return (
    <Card
      size="small"
      data-testid={`ai-app-card-${app.appKey}`}
      title={
        <Space wrap size={6}>
          <span>{app.name}</span>
          <Tag color={STATUS_COLORS[app.status] ?? "default"}>
            {appStatusLabel(t, app.status)}
          </Tag>
          {selected ? <Tag color="processing">{t("aiApplications.selected")}</Tag> : null}
        </Space>
      }
      extra={
        <Tooltip title={t("aiApplications.actionHints.viewDetail")}>
          <Button
            type="link"
            onClick={() => onSelect(app.appKey)}
            aria-pressed={selected}
          >
            {t("aiApplications.viewDetail")}
          </Button>
        </Tooltip>
      }
      style={{ height: "100%" }}
    >
      <Space direction="vertical" size={4} style={{ width: "100%" }}>
        <Tooltip title={t("aiApplications.columnHints.appKey")}>
          <Typography.Text type="secondary">
            {t("aiApplications.appKey")}：{app.appKey}
          </Typography.Text>
        </Tooltip>
        <Tooltip title={t("aiApplications.fieldGuide.ownerHint")}>
          <Typography.Text>
            {t("aiApplications.owner")}：{app.owner ?? "—"}
          </Typography.Text>
        </Tooltip>
        <Tooltip title={t("aiApplications.fieldGuide.orgScopeHint")}>
          <Typography.Text>
            {t("aiApplications.orgScope")}：
            {app.organizationScope ?? t("aiApplications.orgScopeAll")}
          </Typography.Text>
        </Tooltip>
        <Space wrap size={6}>
          <Tooltip title={t("aiApplications.columnHints.activeVersion")}>
            <Typography.Text>
              {t("aiApplications.activeVersion")}：
              {app.activeVersionNo ?? t("aiApplications.activeVersionNone")}
            </Typography.Text>
          </Tooltip>
          <Tooltip title={t("aiApplications.columnHints.grayVersion")}>
            <Typography.Text>
              {t("aiApplications.grayVersion")}：
              {app.grayVersionNo ?? t("aiApplications.grayVersionNone")}
            </Typography.Text>
          </Tooltip>
        </Space>
        <Space wrap size={6}>
          <Typography.Text>
            {t("aiApplications.latestValidation")}：
          </Typography.Text>
          <Tag color={STATUS_COLORS[validationKey] ?? "default"}>
            {validationStatusLabel(t, validationKey)}
          </Tag>
          <Typography.Text type="secondary">
            <Tooltip title={t("aiApplications.columnHints.revision")}>
              <span>
                {t("aiApplications.updateExpectedRevision", {
                  revision: app.revision,
                })}
              </span>
            </Tooltip>
          </Typography.Text>
        </Space>
        {onOpenDesigner ? (
          <Tooltip title={t("aiApplications.actionHints.openDesigner")}>
            <Button
              size="small"
              data-testid={`ai-app-open-designer-${app.appKey}`}
              onClick={() => onOpenDesigner(app.appKey)}
            >
              {t("aiApplications.designer.open")}
            </Button>
          </Tooltip>
        ) : null}
      </Space>
    </Card>
  );
}
