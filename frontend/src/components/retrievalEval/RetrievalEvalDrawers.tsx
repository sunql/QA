/** 检索评估页的两个只读抽屉：详情（指标/门槛 + 失败用例）与两次运行对比。 */

import { useMemo } from "react";
import {
  Descriptions,
  Drawer,
  Space,
  Spin,
  Table,
  Tag,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "../../i18n";
import {
  type RetrievalEvalCompare,
  type RetrievalEvalDeltaRow,
  type RetrievalEvalFailures,
  type RetrievalEvalMetrics,
  type RetrievalEvalMetricKey,
  type RetrievalEvalRow,
} from "../../api/retrievalEval";
import {
  DELTA_COLOR,
  FAILED_COLOR,
  METRIC_KEYS,
  PassedTag,
  deltaMeta,
  formatDateTime,
  formatDuration,
  formatPercent,
} from "../../utils/retrievalEvalFormat";

// ---------------------------------------------------------------------------
// 指标明细
// ---------------------------------------------------------------------------

interface MetricRow {
  key: RetrievalEvalMetricKey;
  label: string;
  value: number | null;
  threshold: number | null;
  failed: boolean;
}

function MetricDetailTable({
  metrics,
  failedMetrics,
}: {
  metrics: RetrievalEvalMetrics;
  failedMetrics: RetrievalEvalFailures["metrics"] | undefined;
}) {
  const { t } = useTranslation();
  const rows = useMemo<MetricRow[]>(
    () =>
      METRIC_KEYS.map((key) => {
        const failure = failedMetrics?.[key];
        return {
          key,
          label: t(`retrievalEval.metricNames.${key}`),
          value: metrics[key],
          threshold: failure?.threshold ?? null,
          failed: failure != null,
        };
      }),
    [metrics, failedMetrics, t],
  );

  const columns: ColumnsType<MetricRow> = [
    { title: t("retrievalEval.metric"), dataIndex: "label", width: 140 },
    {
      title: t("retrievalEval.actual"),
      dataIndex: "value",
      width: 120,
      render: (value: number | null, row: MetricRow) => (
        <span style={row.failed ? { color: FAILED_COLOR } : undefined}>
          {formatPercent(value)}
        </span>
      ),
    },
    {
      title: t("retrievalEval.threshold"),
      dataIndex: "threshold",
      width: 120,
      render: (value: number | null) => formatPercent(value),
    },
    {
      title: t("retrievalEval.status"),
      key: "status",
      width: 100,
      render: (_: unknown, row: MetricRow) => (
        <Tag color={row.failed ? "red" : "green"}>
          {t(row.failed ? "retrievalEval.failed" : "retrievalEval.metricPassed")}
        </Tag>
      ),
    },
  ];

  return (
    <Table<MetricRow>
      rowKey="key"
      size="small"
      pagination={false}
      dataSource={rows}
      columns={columns}
    />
  );
}

// ---------------------------------------------------------------------------
// 详情抽屉
// ---------------------------------------------------------------------------

export function RetrievalEvalDetailDrawer({
  open,
  detail,
  loading,
  onClose,
}: {
  open: boolean;
  detail: RetrievalEvalRow | null;
  loading: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const title = detail
    ? `${t("retrievalEval.detailTitle")} #${detail.id}`
    : t("retrievalEval.detailTitle");

  return (
    <Drawer title={title} open={open} width={760} onClose={onClose} destroyOnHidden>
      {loading || !detail ? (
        <Spin />
      ) : (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Descriptions size="small" column={2} bordered>
            <Descriptions.Item label={t("retrievalEval.runAt")}>
              {formatDateTime(detail.runAt)}
            </Descriptions.Item>
            <Descriptions.Item label={t("retrievalEval.status")}>
              <PassedTag
                passed={detail.passed}
                label={t(detail.passed ? "retrievalEval.passed" : "retrievalEval.failed")}
              />
            </Descriptions.Item>
            <Descriptions.Item label={t("retrievalEval.goldenVersion")}>
              {detail.goldenVersion ?? "—"}
            </Descriptions.Item>
            <Descriptions.Item label={t("retrievalEval.gitSha")}>
              {detail.gitSha ?? "—"}
            </Descriptions.Item>
            <Descriptions.Item label={t("retrievalEval.caseCount")}>
              {detail.caseCount}
            </Descriptions.Item>
            <Descriptions.Item label={t("retrievalEval.corpusDocCount")}>
              {detail.corpusDocCount}
            </Descriptions.Item>
            <Descriptions.Item label={t("retrievalEval.duration")}>
              {formatDuration(detail.durationMs)}
            </Descriptions.Item>
          </Descriptions>

          <div>
            <strong>{t("retrievalEval.metricsDetail")}</strong>
            <MetricDetailTable
              metrics={detail.metrics}
              failedMetrics={detail.failures?.metrics}
            />
          </div>

          <div>
            <strong>{t("retrievalEval.failedCases")}</strong>
            <Table
              rowKey="id"
              size="small"
              pagination={false}
              locale={{ emptyText: t("retrievalEval.noFailures") }}
              dataSource={detail.failures?.cases ?? []}
              columns={[
                { title: "ID", dataIndex: "id", width: 120 },
                { title: t("retrievalEval.caseType"), dataIndex: "type", width: 100 },
                { title: t("retrievalEval.question"), dataIndex: "question" },
              ]}
            />
          </div>
        </Space>
      )}
    </Drawer>
  );
}

// ---------------------------------------------------------------------------
// 对比抽屉
// ---------------------------------------------------------------------------

export function RetrievalEvalCompareDrawer({
  open,
  compare,
  onClose,
}: {
  open: boolean;
  compare: RetrievalEvalCompare | null;
  onClose: () => void;
}) {
  const { t } = useTranslation();

  const columns: ColumnsType<RetrievalEvalDeltaRow> = [
    {
      title: t("retrievalEval.metric"),
      dataIndex: "metric",
      width: 160,
      render: (metric: string) => t(`retrievalEval.metricNames.${metric}`),
    },
    {
      title: t("retrievalEval.baselineA"),
      dataIndex: "a",
      width: 140,
      render: (value: number | null) => formatPercent(value),
    },
    {
      title: t("retrievalEval.newerB"),
      dataIndex: "b",
      width: 140,
      render: (value: number | null) => formatPercent(value),
    },
    {
      title: t("retrievalEval.delta"),
      dataIndex: "delta",
      render: (value: number | null) => {
        const meta = deltaMeta(value);
        return (
          <span data-sign={meta.sign} style={{ color: DELTA_COLOR[meta.sign] }}>
            {meta.text}
          </span>
        );
      },
    },
  ];

  return (
    <Drawer
      title={t("retrievalEval.compareTitle")}
      open={open}
      width={680}
      onClose={onClose}
      destroyOnHidden
    >
      <Table<RetrievalEvalDeltaRow>
        rowKey="metric"
        size="small"
        pagination={false}
        dataSource={compare?.deltas ?? []}
        columns={columns}
      />
    </Drawer>
  );
}
