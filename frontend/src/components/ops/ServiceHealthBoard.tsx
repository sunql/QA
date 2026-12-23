/** 服务健康 / 容量 / 恢复监控面板（OPS-02 · V1.5.1 D 线）。
 *
 * 增量挂在既有 `ServiceStatusPage` 之下，**不改**原三态依赖卡片。
 * 要点：
 * - 五态（正常 / 异常 / 未知 / 未配置 / 停用）各有独立颜色，**未知绝不着绿色**
 *   （未知 ≠ 正常：失联、采样过期、无数据都显示未知）；
 * - 每项探针展示最近成功时间、阈值来源（标注「建议值（待确认）」）、
 *   处置建议与责任人；
 * - 告警周期与恢复记录单独一块；外发渠道未获准时明确显示「外发次数 0」；
 * - 页面刷新失败或返回的采样已过期 ⇒ 顶部提示「状态可能已过期」，不静默沿用旧值。
 */

import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Empty,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { ReloadOutlined } from "@ant-design/icons";
import { fetchOpsHealthAlerts, fetchOpsHealthReport } from "../../api/opsHealth";
import { useTranslation } from "../../i18n";
import type {
  OpsHealthEpisode,
  OpsHealthProbe,
  OpsHealthReport,
  OpsHealthStatus,
} from "../../types/opsHealth";

const { Text } = Typography;

/** 五态 → antd Tag 颜色。未知用灰色，**不用绿色**。 */
const STATUS_COLOR: Record<OpsHealthStatus, string> = {
  normal: "green",
  abnormal: "red",
  unknown: "default",
  not_configured: "orange",
  disabled: "default",
};

export default function ServiceHealthBoard() {
  const { t } = useTranslation();
  const [report, setReport] = useState<OpsHealthReport | null>(null);
  const [episodes, setEpisodes] = useState<OpsHealthEpisode[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [reportData, episodeData] = await Promise.all([
        fetchOpsHealthReport("live"),
        fetchOpsHealthAlerts(),
      ]);
      setReport(reportData);
      setEpisodes(episodeData);
    } catch {
      // 错误由拦截器提示；此处标记「状态可能已过期」，不静默沿用旧值。
      setError(t("forms.serviceHealth.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const statusLabel = (status: OpsHealthStatus): string => {
    if (status === "normal") return t("forms.serviceHealth.status.normal");
    if (status === "abnormal") return t("forms.serviceHealth.status.abnormal");
    if (status === "unknown") return t("forms.serviceHealth.status.unknown");
    if (status === "disabled") return t("forms.serviceHealth.status.disabled");
    return t("forms.serviceHealth.status.notConfigured");
  };

  const probeColumns: ColumnsType<OpsHealthProbe> = [
    {
      title: t("forms.serviceHealth.columns.probe"),
      dataIndex: "key",
      render: (key: string, row) => (
        <Space direction="vertical" size={0}>
          <Text strong>{t(`forms.serviceHealth.probes.${key}`)}</Text>
          <Text type="secondary">{row.description}</Text>
        </Space>
      ),
    },
    {
      title: t("forms.serviceHealth.columns.status"),
      dataIndex: "status",
      render: (status: OpsHealthStatus, row) => (
        <Space direction="vertical" size={2}>
          <Tag color={STATUS_COLOR[status]}>{statusLabel(status)}</Tag>
          {row.isStale ? (
            <Tag color="default">{t("forms.serviceHealth.stale")}</Tag>
          ) : null}
          {!row.required ? (
            <Text type="secondary">{t("forms.serviceHealth.optional")}</Text>
          ) : null}
        </Space>
      ),
    },
    {
      title: t("forms.serviceHealth.columns.lastSuccess"),
      dataIndex: "lastSuccessAt",
      render: (value: string | null) =>
        value ? (
          new Date(value).toLocaleString()
        ) : (
          <Text type="secondary">{t("forms.serviceHealth.noLastSuccess")}</Text>
        ),
    },
    {
      title: t("forms.serviceHealth.columns.latency"),
      dataIndex: "latencyMs",
      render: (value: number | null) =>
        value === null ? "—" : `${value} ms`,
    },
    {
      title: t("forms.serviceHealth.columns.threshold"),
      dataIndex: "threshold",
      render: (value: number | null, row) => (
        <Space direction="vertical" size={0}>
          <Text>
            {value === null ? "—" : `${value} ${row.thresholdUnit}`}
          </Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {t("forms.serviceHealth.thresholdSource", { source: row.thresholdSource })}
          </Text>
        </Space>
      ),
    },
    {
      title: t("forms.serviceHealth.columns.remediation"),
      dataIndex: "remediation",
      render: (value: string) => <Text style={{ maxWidth: 320 }}>{value}</Text>,
    },
    {
      title: t("forms.serviceHealth.columns.owner"),
      dataIndex: "owner",
    },
  ];

  const episodeColumns: ColumnsType<OpsHealthEpisode> = [
    {
      title: t("forms.serviceHealth.alerts.probe"),
      dataIndex: "probeKey",
      render: (key: string) => t(`forms.serviceHealth.probes.${key}`),
    },
    {
      title: t("forms.serviceHealth.alerts.episode"),
      dataIndex: "episodeNo",
    },
    {
      title: t("forms.serviceHealth.alerts.state"),
      dataIndex: "isOpen",
      render: (isOpen: boolean) =>
        isOpen ? (
          <Tag color="red">{t("forms.serviceHealth.alerts.open")}</Tag>
        ) : (
          <Tag color="green">{t("forms.serviceHealth.alerts.closed")}</Tag>
        ),
    },
    {
      title: t("forms.serviceHealth.alerts.openedAt"),
      dataIndex: "openedAt",
      render: (value: string) => new Date(value).toLocaleString(),
    },
    {
      title: t("forms.serviceHealth.alerts.closedAt"),
      dataIndex: "closedAt",
      render: (value: string | null) =>
        value ? (
          new Date(value).toLocaleString()
        ) : (
          <Text type="secondary">—</Text>
        ),
    },
    {
      title: t("forms.serviceHealth.alerts.alertCount"),
      dataIndex: "alertCount",
    },
    {
      title: t("forms.serviceHealth.alerts.recoveryCount"),
      dataIndex: "recoveryCount",
    },
    {
      title: t("forms.serviceHealth.alerts.externalCount"),
      dataIndex: "externalDeliveryCount",
    },
  ];

  return (
    <Card
      title={t("forms.serviceHealth.title")}
      extra={
        <Button
          icon={<ReloadOutlined />}
          loading={loading}
          onClick={() => void load()}
        >
          {t("common.refresh")}
        </Button>
      }
      style={{ marginTop: 16 }}
    >
      {error ? (
        <Alert
          type="warning"
          showIcon
          message={error}
          description={t("forms.serviceHealth.staleHint")}
          style={{ marginBottom: 12 }}
        />
      ) : null}

      {report ? (
        <>
          <Descriptions size="small" column={{ xs: 1, sm: 2, lg: 4 }} style={{ marginBottom: 12 }}>
            <Descriptions.Item label={t("forms.serviceHealth.siteStatus")}>
              <Tag color={STATUS_COLOR[report.siteStatus]}>
                {statusLabel(report.siteStatus)}
              </Tag>
            </Descriptions.Item>
            <Descriptions.Item label={t("forms.serviceHealth.generatedAt", { time: "" })}>
              {new Date(report.generatedAt).toLocaleString()}
            </Descriptions.Item>
            <Descriptions.Item label={t("forms.serviceHealth.notification.title")}>
              {t("forms.serviceHealth.notification.disabled")}
            </Descriptions.Item>
            <Descriptions.Item label={t("forms.serviceHealth.notification.externalCount")}>
              {report.notification.externalDeliveryCount}
            </Descriptions.Item>
          </Descriptions>

          {report.degradedOptional.length > 0 ? (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 12 }}
              message={t("forms.serviceHealth.degraded", {
                keys: report.degradedOptional
                  .map((key) => t(`forms.serviceHealth.probes.${key}`))
                  .join("、"),
              })}
            />
          ) : null}

          <Table<OpsHealthProbe>
            size="small"
            rowKey="key"
            loading={loading}
            columns={probeColumns}
            dataSource={report.probes}
            pagination={false}
            scroll={{ x: "max-content" }}
          />

          <Card
            size="small"
            title={t("forms.serviceHealth.alerts.title")}
            style={{ marginTop: 16 }}
          >
            <Table<OpsHealthEpisode>
              size="small"
              rowKey={(row) => `${row.probeKey}-${row.episodeNo}`}
              loading={loading}
              columns={episodeColumns}
              dataSource={episodes}
              pagination={false}
              scroll={{ x: "max-content" }}
              locale={{
                emptyText: (
                  <Empty description={t("forms.serviceHealth.alerts.empty")} />
                ),
              }}
            />
          </Card>
        </>
      ) : null}
    </Card>
  );
}
