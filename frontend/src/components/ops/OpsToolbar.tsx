/** 运行看板工具栏：标题 / 统计窗口选择 / 刷新 / 数据时间。 */

import { Button, Select, Space, Typography } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import { useTranslation } from "../../i18n";
import { WINDOW_OPTIONS, formatTime } from "./opsDashboardFormat";

const { Text } = Typography;

export interface OpsToolbarProps {
  windowHours: number;
  onWindowChange: (value: number) => void;
  loading: boolean;
  onRefresh: () => void;
  generatedAt: string | null;
}

export function OpsToolbar({
  windowHours,
  onWindowChange,
  loading,
  onRefresh,
  generatedAt,
}: OpsToolbarProps) {
  const { t } = useTranslation();
  return (
    <Space wrap style={{ marginBottom: 12 }}>
      <Typography.Title level={4} style={{ margin: 0 }}>
        {t("opsDashboard.title")}
      </Typography.Title>
      <Select
        value={windowHours}
        onChange={onWindowChange}
        options={WINDOW_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
        aria-label={t("opsDashboard.windowLabel")}
        style={{ width: 140 }}
      />
      <Button icon={<ReloadOutlined />} loading={loading} onClick={onRefresh}>
        {t("common.refresh")}
      </Button>
      {generatedAt ? (
        <Text type="secondary">{t("opsDashboard.lastUpdated", { time: formatTime(generatedAt) })}</Text>
      ) : null}
    </Space>
  );
}
