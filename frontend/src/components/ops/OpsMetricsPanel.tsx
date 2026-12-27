/** OPS-01 · V1.5.1 D 线 —— AI 运营指标面板。
 *
 * 展示服务端算好的运营指标（问答量 / 活跃用户 / 无答案 / 检索命中 / SQL 成功率 /
 * 响应时间 / Token / 成本），按应用 / 版本 / 模型 / 期间分组。
 *
 * 三条展示规则（与后端口径一一对应）：
 * - **零分母显示「无数据」**：``value === null`` ⇒ 显示「—」+「无数据」，
 *   **绝不显示 0%**（0 会被读成「成功率 0%」）。
 * - **默认脱敏**：明细里没有任何正文（服务端根本不下发）。
 * - **明细可复算汇总**：明细与汇总同源，运营方可自行核对。
 */

import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Divider,
  Empty,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Tooltip,
  Typography,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { ReloadOutlined } from "@ant-design/icons";
import {
  fetchOpsMetricExecutions,
  fetchOpsMetricsExport,
  fetchOpsMetricsSummary,
} from "../../api/opsMetrics";
import { statusOf } from "../../api/document";
import { useTranslation } from "../../i18n";
import { useTablePagination } from "../../utils/useTablePagination";
import { downloadBlob } from "../../utils/download";
import type {
  OpsExecutionDetail,
  OpsMetricDimension,
  OpsMetricEntry,
  OpsMetricsSummary,
} from "../../types/opsMetrics";

const { Text } = Typography;

/** 无数据占位（**不是 0**）。 */
const EM_DASH = "—";

/** 无数据占位（**不是 0**）。 */
const DIMENSION_OPTIONS: OpsMetricDimension[] = [
  "none",
  "application",
  "version",
  "model",
  "period",
];

/** 指标键 ⇒ i18n 键（缺 key 时回落到服务端 label）。 */
const METRIC_LABEL_KEYS: Record<string, string> = {
  questionCount: "opsMetrics.metricLabels.questionCount",
  activeUsers: "opsMetrics.metricLabels.activeUsers",
  answeredCount: "opsMetrics.metricLabels.answeredCount",
  noAnswerCount: "opsMetrics.metricLabels.noAnswerCount",
  cancelledCount: "opsMetrics.metricLabels.cancelledCount",
  rejectedCount: "opsMetrics.metricLabels.rejectedCount",
  degradedCount: "opsMetrics.metricLabels.degradedCount",
  degradationKnownCount: "opsMetrics.metricLabels.degradationKnownCount",
  degradationUnknownCount: "opsMetrics.metricLabels.degradationUnknownCount",
  retrievalHitRate: "opsMetrics.metricLabels.retrievalHitRate",
  sqlSuccessRate: "opsMetrics.metricLabels.sqlSuccessRate",
  responseTimeP50Ms: "opsMetrics.metricLabels.responseTimeP50Ms",
  responseTimeP95Ms: "opsMetrics.metricLabels.responseTimeP95Ms",
  modelCallCount: "opsMetrics.metricLabels.modelCallCount",
  retriedExecutionCount: "opsMetrics.metricLabels.retriedExecutionCount",
  totalTokens: "opsMetrics.metricLabels.totalTokens",
  totalCost: "opsMetrics.metricLabels.totalCost",
};

/** 指标在卡片里展示的顺序（与指标字典一致）。 */
const HEADLINE_KEYS = [
  "questionCount",
  "activeUsers",
  "noAnswerCount",
  "cancelledCount",
  "degradedCount",
  "degradationUnknownCount",
  "retrievalHitRate",
  "sqlSuccessRate",
  "responseTimeP95Ms",
  "totalTokens",
  "totalCost",
];

export interface OpsMetricsPanelProps {
  /** 初始维度（可由页面覆盖）。 */
  dimension?: OpsMetricDimension;
  /** 是否展示执行明细表。 */
  showExecutions?: boolean;
}

export default function OpsMetricsPanel({
  dimension: initialDimension = "none",
  showExecutions = true,
}: OpsMetricsPanelProps) {
  const { t } = useTranslation();
  const { pagination } = useTablePagination();
  const [dimension, setDimension] = useState<OpsMetricDimension>(initialDimension);
  const [summary, setSummary] = useState<OpsMetricsSummary | null>(null);
  const [rows, setRows] = useState<OpsExecutionDetail[]>([]);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [authDenied, setAuthDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const nextSummary = await fetchOpsMetricsSummary({ dimension });
      setSummary(nextSummary);
      if (showExecutions) {
        const detail = await fetchOpsMetricExecutions({ limit: 50 });
        setRows(detail.rows);
      }
      setAuthDenied(false);
    } catch (err) {
      // 撤权（401/403）⇒ 清除旧指标 / 明细并收起导出入口，不留旧证据。
      if (statusOf(err) === 401 || statusOf(err) === 403) {
        setSummary(null);
        setRows([]);
        setAuthDenied(true);
      }
      setError(err instanceof Error ? err.message : "unknown");
    } finally {
      setLoading(false);
    }
  }, [dimension, showExecutions]);

  useEffect(() => {
    void load();
  }, [load]);

  const onExport = useCallback(async () => {
    setExporting(true);
    try {
      const blob = await fetchOpsMetricsExport();
      downloadBlob(blob, "ops-metrics-export.csv");
    } catch (err) {
      if (statusOf(err) === 401 || statusOf(err) === 403) {
        setSummary(null);
        setRows([]);
        setAuthDenied(true);
        message.error(t("opsMetrics.exportForbidden"));
      } else {
        message.error(t("opsMetrics.exportFailed"));
      }
    } finally {
      setExporting(false);
    }
  }, [t]);

  const labelOf = (key: string, fallback: string): string => {
    const i18nKey = METRIC_LABEL_KEYS[key];
    if (!i18nKey) {
      return fallback;
    }
    const translated = t(i18nKey);
    return translated === i18nKey ? fallback : translated;
  };

  const metricOf = (key: string): OpsMetricEntry | null => {
    const group = summary?.groups?.[0];
    if (!group) {
      return null;
    }
    return group.metrics.find((metric) => metric.key === key) ?? null;
  };

  const headline = HEADLINE_KEYS.map((key) => metricOf(key)).filter(
    (metric): metric is OpsMetricEntry => metric !== null,
  );

  const detailColumns: ColumnsType<OpsExecutionDetail> = [
    {
      title: t("opsMetrics.columns.executionId"),
      dataIndex: "executionId",
      key: "executionId",
      ellipsis: true,
    },
    {
      title: t("opsMetrics.columns.classification"),
      dataIndex: "classification",
      key: "classification",
      render: (value: string) => (
        <Tag color={classificationColor(value)}>{t(`opsMetrics.classes.${value}`)}</Tag>
      ),
    },
    {
      title: t("opsMetrics.columns.model"),
      dataIndex: "primaryModel",
      key: "primaryModel",
    },
    {
      title: t("opsMetrics.columns.calls"),
      dataIndex: "modelCallCount",
      key: "modelCallCount",
    },
    {
      title: t("opsMetrics.columns.tokens"),
      dataIndex: "totalTokens",
      key: "totalTokens",
    },
    {
      title: t("opsMetrics.columns.cost"),
      dataIndex: "totalCost",
      key: "totalCost",
    },
    {
      title: t("opsMetrics.columns.latency"),
      dataIndex: "latencyMs",
      key: "latencyMs",
      render: (value: number | null) => (value === null ? EM_DASH : `${value} ms`),
    },
  ];

  return (
    <Card
      size="small"
      title={t("opsMetrics.title")}
      extra={
        <Space>
          <Select<OpsMetricDimension>
            size="small"
            value={dimension}
            style={{ width: 140 }}
            onChange={(value) => setDimension(value)}
            options={DIMENSION_OPTIONS.map((value) => ({
              value,
              label: t(`opsMetrics.dimensions.${value}`),
            }))}
          />
          {authDenied ? null : (
            <Button
              size="small"
              loading={exporting}
              onClick={() => void onExport()}
              title={t("opsMetrics.exportHint")}
            >
              {t("opsMetrics.export")}
            </Button>
          )}
          <Button
            size="small"
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={() => void load()}
          >
            {t("common.refresh")}
          </Button>
        </Space>
      }
    >
      <Text type="secondary" style={{ fontSize: 12 }}>
        {t("opsMetrics.maskedHint")}
      </Text>
      {error ? (
        <Alert
          type="error"
          showIcon
          style={{ margin: "12px 0" }}
          message={t(authDenied ? "opsMetrics.forbidden" : "opsMetrics.loadFailed")}
        />
      ) : null}
      {summary && summary.state === "NO_DATA" ? (
        <Empty
          style={{ marginTop: 12 }}
          description={t("opsMetrics.noData")}
        />
      ) : (
        <Row gutter={[12, 12]} style={{ marginTop: 12 }}>
          {headline.map((metric) => (
            <Col key={metric.key} xs={12} sm={8} md={6} lg={4}>
              <Tooltip title={labelOf(metric.key, metric.label)}>
                <Statistic
                  title={labelOf(metric.key, metric.label)}
                  value={metric.value ?? EM_DASH}
                  suffix={metric.unit ?? undefined}
                  valueStyle={
                    metric.state === "NO_DATA" ? { color: "#999" } : undefined
                  }
                />
              </Tooltip>
            </Col>
          ))}
        </Row>
      )}
      {showExecutions ? (
        <>
          <Divider />
          <Text strong>{t("opsMetrics.executions")}</Text>
          <Table<OpsExecutionDetail>
            style={{ marginTop: 8 }}
            rowKey="executionId"
            size="small"
            columns={detailColumns}
            dataSource={rows}
            loading={loading}
            pagination={pagination}
            locale={{ emptyText: t("opsMetrics.noData") }}
          />
        </>
      ) : null}
    </Card>
  );
}

/** 分类配色（未知分类回落灰色，不误导）。 */
function classificationColor(value: string): string {
  switch (value) {
    case "ANSWERED":
      return "green";
    case "DEGRADED":
      return "orange";
    case "CANCELLED":
      return "blue";
    case "NO_ANSWER":
      return "gold";
    case "REJECTED":
      return "red";
    default:
      return "default";
  }
}
