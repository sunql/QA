/** AI 应用卡片：当前版 / 负责人 / 校验结果 / 状态 + 查看详情。 */
import { Button, Card, Space, Tag, Typography } from "antd";
import { useTranslation } from "../../i18n";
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
            {t(`aiApplications.statusLabels.${app.status}`)}
          </Tag>
          {selected ? <Tag color="processing">{t("aiApplications.selected")}</Tag> : null}
        </Space>
      }
      extra={
        <Button
          type="link"
          onClick={() => onSelect(app.appKey)}
          aria-pressed={selected}
        >
          {t("aiApplications.viewDetail")}
        </Button>
      }
      style={{ height: "100%" }}
    >
      <Space direction="vertical" size={4} style={{ width: "100%" }}>
        <Typography.Text type="secondary">
          {t("aiApplications.appKey")}：{app.appKey}
        </Typography.Text>
        <Typography.Text>
          {t("aiApplications.owner")}：{app.owner ?? "—"}
        </Typography.Text>
        <Typography.Text>
          {t("aiApplications.orgScope")}：
          {app.organizationScope ?? t("aiApplications.orgScopeAll")}
        </Typography.Text>
        <Space wrap size={6}>
          <Typography.Text>
            {t("aiApplications.activeVersion")}：
            {app.activeVersionNo ?? t("aiApplications.activeVersionNone")}
          </Typography.Text>
          <Typography.Text>
            {t("aiApplications.grayVersion")}：
            {app.grayVersionNo ?? t("aiApplications.grayVersionNone")}
          </Typography.Text>
        </Space>
        <Space wrap size={6}>
          <Typography.Text>{t("aiApplications.latestValidation")}：</Typography.Text>
          <Tag color={STATUS_COLORS[validationKey] ?? "default"}>
            {t(`aiApplications.validationLabels.${validationKey}`)}
          </Tag>
          <Typography.Text type="secondary">
            {t("aiApplications.updateExpectedRevision", { revision: app.revision })}
          </Typography.Text>
        </Space>
        {onOpenDesigner ? (
          <Button
            size="small"
            data-testid={`ai-app-open-designer-${app.appKey}`}
            onClick={() => onOpenDesigner(app.appKey)}
          >
            {t("aiApplications.designer.open")}
          </Button>
        ) : null}
      </Space>
    </Card>
  );
}
