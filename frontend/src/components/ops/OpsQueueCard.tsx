/** 运行看板队列表：按状态计数 + 按 stage/kind 活动分布。 */

import { Card, Space, Statistic, Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "../../i18n";
import type { OpsQueue, OpsQueueStage } from "../../types/opsDashboard";
import { formatSeconds } from "./opsDashboardFormat";

export function OpsQueueCard({ queue }: { queue: OpsQueue }) {
  const { t } = useTranslation();
  const columns: ColumnsType<OpsQueueStage> = [
    { title: t("opsDashboard.queue.stage"), dataIndex: "stage" },
    { title: t("opsDashboard.queue.kind"), dataIndex: "kind" },
    { title: t("opsDashboard.queue.queued"), dataIndex: "queued", align: "right" },
    { title: t("opsDashboard.queue.leased"), dataIndex: "leased", align: "right" },
    { title: t("opsDashboard.queue.running"), dataIndex: "running", align: "right" },
    { title: t("opsDashboard.queue.active"), dataIndex: "active", align: "right" },
    {
      title: t("opsDashboard.queue.oldestWait"),
      dataIndex: "oldestQueuedSeconds",
      align: "right",
      render: (value: number | null) => formatSeconds(value),
    },
  ];
  return (
    <Card size="small" title={t("opsDashboard.sections.queue")} style={{ marginBottom: 12 }}>
      <Space size="large" wrap style={{ marginBottom: 8 }}>
        <Statistic title={t("opsDashboard.queue.queued")} value={queue.byState.QUEUED ?? 0} />
        <Statistic title={t("opsDashboard.queue.leased")} value={queue.byState.LEASED ?? 0} />
        <Statistic title={t("opsDashboard.queue.running")} value={queue.byState.RUNNING ?? 0} />
        <Statistic title={t("opsDashboard.queue.oldestWait")} value={formatSeconds(queue.oldestQueuedSeconds)} />
      </Space>
      <Table<OpsQueueStage>
        rowKey={(row) => `${row.stage}-${row.kind}`}
        size="small"
        columns={columns}
        dataSource={queue.byStage}
        pagination={false}
        locale={{ emptyText: t("opsDashboard.empty") }}
      />
    </Card>
  );
}
