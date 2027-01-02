import { Button, Space, Typography } from "antd";
import PageHeader from "../layout/PageHeader";
import { useTranslation } from "../../i18n";

export interface OrchestrationProfileHeaderProps {
  /** 打开「新建配置」弹窗。 */
  onCreate: () => void;
  /** 重新拉取配置列表。 */
  onRefresh: () => void;
}

/**
 * 编排配置页的页头：标题、说明与新建 / 刷新按钮。
 *
 * NAV-F05：接入共享 `PageHeader`（唯一可见 h1 20px/600）；标题、说明与
 * 新建/刷新操作分别复用 title / help / actions 插槽，不再自绘 h4 标题。
 */
export default function OrchestrationProfileHeader({
  onCreate,
  onRefresh,
}: OrchestrationProfileHeaderProps) {
  const { t } = useTranslation();
  return (
    <PageHeader
      title={t("agentOrchestration.title")}
      actions={
        <Space wrap>
          <Button type="primary" onClick={onCreate}>
            {t("agentOrchestration.createButton")}
          </Button>
          <Button onClick={onRefresh}>
            {t("agentOrchestration.refreshButton")}
          </Button>
        </Space>
      }
      help={
        <Typography.Paragraph type="secondary" style={{ margin: 0 }}>
          {t("agentOrchestration.subtitle")}
        </Typography.Paragraph>
      }
    />
  );
}
