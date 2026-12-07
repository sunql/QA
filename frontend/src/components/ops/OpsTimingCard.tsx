/** 运行看板阶段耗时表（queueWait / parse / index / jobTotal / endToEnd）。
 *
 * 每行固定存在（无样本时数值列为「—」）；接仓库通用分页模板，窗口切换回到第 1 页。
 */

import { useEffect } from "react";
import { Card, Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "../../i18n";
import type { OpsStats, OpsTiming } from "../../types/opsDashboard";
import { useTablePagination } from "../../utils/useTablePagination";
import { formatMs } from "./opsDashboardFormat";

interface TimingRow {
  key: string;
  labelKey: string;
  stats: OpsStats;
}

export function OpsTimingCard({ timing, windowHours }: { timing: OpsTiming; windowHours: number }) {
  const { t } = useTranslation();
  const { pagination, setPage } = useTablePagination();
  // 窗口切换 ⇒ 回到第 1 页，但保留用户已选的 pageSize。
  useEffect(() => {
    setPage(1);
  }, [windowHours, setPage]);

  const rows: TimingRow[] = [
    { key: "queueWait", labelKey: "opsDashboard.timing.queueWait", stats: timing.queueWait },
    { key: "parse", labelKey: "opsDashboard.timing.parse", stats: timing.parse },
    { key: "index", labelKey: "opsDashboard.timing.index", stats: timing.index },
    { key: "jobTotal", labelKey: "opsDashboard.timing.jobTotal", stats: timing.jobTotal },
    { key: "endToEnd", labelKey: "opsDashboard.timing.endToEnd", stats: timing.endToEnd },
  ];
  const columns: ColumnsType<TimingRow> = [
    { title: t("opsDashboard.timing.metric"), dataIndex: "labelKey", render: (value: string) => t(value) },
    {
      title: t("opsDashboard.timing.samples"),
      dataIndex: "stats",
      align: "right",
      render: (_value: OpsStats, row: TimingRow) => row.stats.sampleCount,
    },
    {
      title: t("opsDashboard.timing.avg"),
      dataIndex: "stats",
      align: "right",
      render: (_value: OpsStats, row: TimingRow) => formatMs(row.stats.avgMs),
    },
    {
      title: t("opsDashboard.timing.p50"),
      dataIndex: "stats",
      align: "right",
      render: (_value: OpsStats, row: TimingRow) => formatMs(row.stats.p50Ms),
    },
    {
      title: t("opsDashboard.timing.p95"),
      dataIndex: "stats",
      align: "right",
      render: (_value: OpsStats, row: TimingRow) => formatMs(row.stats.p95Ms),
    },
    {
      title: t("opsDashboard.timing.max"),
      dataIndex: "stats",
      align: "right",
      render: (_value: OpsStats, row: TimingRow) => formatMs(row.stats.maxMs),
    },
  ];
  return (
    <Card size="small" title={t("opsDashboard.sections.timing")} style={{ marginBottom: 12 }}>
      <Table<TimingRow>
        rowKey="key"
        size="small"
        columns={columns}
        dataSource={rows}
        pagination={pagination}
        locale={{ emptyText: t("opsDashboard.empty") }}
      />
    </Card>
  );
}
