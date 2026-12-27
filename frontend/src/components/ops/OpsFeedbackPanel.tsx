/** OPS-01 · V1.5.1 D 线 —— 反馈闭环面板。
 *
 * 展示反馈闭环的当前状态：正式评分分母（唯一题数）+ 闭环案件列表。
 *
 * 展示规则：
 * - **未批准样本不进正式分母**：分母卡展示「唯一题数」，并单列「待处理案件」；
 * - **重放不重复入题**：案件列表展示 ``sampleKey``（题目键）与重放来源，
 *   同一题目的重放不会把唯一题数 +1；
 * - **默认脱敏**：面板不展示任何用户备注原文。
 */

import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Modal,
  Row,
  Space,
  Spin,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { ReloadOutlined } from "@ant-design/icons";
import {
  fetchOpsFeedbackCases,
  fetchOpsFeedbackTrace,
  fetchOpsOfficialSamples,
  ingestOpsFeedback,
} from "../../api/opsFeedback";
import { useTranslation } from "../../i18n";
import { useTablePagination } from "../../utils/useTablePagination";
import type {
  OpsFeedbackCase,
  OpsFeedbackTrace,
  OpsOfficialSamples,
} from "../../types/opsFeedback";

const { Text } = Typography;

export interface OpsFeedbackPanelProps {
  /** 是否展示「导入反馈」按钮（写动作：admin-only）。 */
  canWrite?: boolean;
}

export default function OpsFeedbackPanel({ canWrite = false }: OpsFeedbackPanelProps) {
  const { t } = useTranslation();
  const { pagination } = useTablePagination();
  const [samples, setSamples] = useState<OpsOfficialSamples | null>(null);
  const [rows, setRows] = useState<OpsFeedbackCase[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [traceOpen, setTraceOpen] = useState(false);
  const [traceLoading, setTraceLoading] = useState(false);
  const [traceError, setTraceError] = useState<string | null>(null);
  const [trace, setTrace] = useState<OpsFeedbackTrace | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [official, cases] = await Promise.all([
        fetchOpsOfficialSamples(),
        fetchOpsFeedbackCases({ limit: 50 }),
      ]);
      setSamples(official);
      setRows(cases.rows);
      setTotal(cases.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "unknown");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const onIngest = useCallback(async () => {
    try {
      const result = await ingestOpsFeedback();
      message.success(
        t("opsFeedback.ingestDone", {
          created: result.created,
          scanned: result.scanned,
        }),
      );
      await load();
    } catch {
      message.error(t("opsFeedback.loadFailed"));
    }
  }, [load, t]);

  const openTrace = useCallback(async (caseId: number) => {
    setTraceOpen(true);
    setTraceLoading(true);
    setTraceError(null);
    setTrace(null);
    try {
      setTrace(await fetchOpsFeedbackTrace(caseId));
    } catch {
      setTraceError(t("opsFeedback.traceLoadFailed"));
    } finally {
      setTraceLoading(false);
    }
  }, [t]);

  const columns: ColumnsType<OpsFeedbackCase> = [
    {
      title: t("opsFeedback.columns.sampleKey"),
      dataIndex: "sampleKey",
      key: "sampleKey",
      ellipsis: true,
    },
    {
      title: t("opsFeedback.columns.state"),
      dataIndex: "state",
      key: "state",
      render: (value: string) => (
        <Tag color={stateColor(value)}>{t(`opsFeedback.states.${value}`)}</Tag>
      ),
    },
    {
      title: t("opsFeedback.columns.attribution"),
      dataIndex: "attribution",
      key: "attribution",
      render: (value: string | null) =>
        value ? t(`opsFeedback.attributions.${value}`) : EM_DASH,
    },
    {
      title: t("opsFeedback.columns.arbitration"),
      dataIndex: "arbitration",
      key: "arbitration",
      render: (value: string | null) =>
        value ? t(`opsFeedback.arbitrations.${value}`) : EM_DASH,
    },
    {
      title: t("opsFeedback.columns.ownerPackage"),
      dataIndex: "ownerPackage",
      key: "ownerPackage",
      render: (value: string | null) => value ?? EM_DASH,
    },
    {
      title: t("opsFeedback.columns.replay"),
      dataIndex: "replayExecutionId",
      key: "replayExecutionId",
      render: (value: string | null) => value ?? EM_DASH,
    },
    {
      title: t("opsFeedback.columns.trace"),
      key: "trace",
      width: 90,
      render: (_value, record) => (
        <Button size="small" type="link" onClick={() => void openTrace(record.id)}>
          {t("opsFeedback.columns.trace")}
        </Button>
      ),
    },
  ];

  return (
    <Card
      size="small"
      title={t("opsFeedback.title")}
      extra={
        <Space>
          {canWrite ? (
            <Button size="small" onClick={() => void onIngest()}>
              {t("opsFeedback.ingest")}
            </Button>
          ) : null}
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
      {error ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("opsFeedback.loadFailed")}
        />
      ) : null}
      <Row gutter={[12, 12]}>
        <Col xs={12} md={8}>
          <Statistic
            title={t("opsFeedback.officialSampleCount")}
            value={samples?.officialSampleCount ?? 0}
          />
        </Col>
        <Col xs={12} md={8}>
          <Statistic
            title={t("opsFeedback.approvedCaseCount")}
            value={samples?.approvedCaseCount ?? 0}
          />
        </Col>
        <Col xs={12} md={8}>
          <Statistic
            title={t("opsFeedback.pendingCaseCount")}
            value={samples?.pendingCaseCount ?? 0}
          />
        </Col>
      </Row>
      <Text type="secondary" style={{ fontSize: 12 }}>
        {t("opsFeedback.denominatorHint")}
      </Text>
      <Table<OpsFeedbackCase>
        style={{ marginTop: 8 }}
        rowKey="id"
        size="small"
        columns={columns}
        dataSource={rows}
        loading={loading}
        pagination={pagination}
        locale={{ emptyText: t("opsFeedback.noData") }}
      />
      <Text type="secondary" style={{ fontSize: 12 }}>
        {t("opsFeedback.total", { total })}
      </Text>
      <Modal
        open={traceOpen}
        onCancel={() => setTraceOpen(false)}
        footer={null}
        title={t("opsFeedback.traceTitle")}
        width={680}
      >
        {traceError ? (
          <Alert type="error" showIcon message={traceError} />
        ) : null}
        <Spin spinning={traceLoading}>
          {trace ? (
            <>
              <Descriptions size="small" column={1} bordered>
                <Descriptions.Item label={t("opsFeedback.traceSampleKey")}>
                  {trace.identifiers.sampleKey}
                </Descriptions.Item>
                <Descriptions.Item label={t("opsFeedback.traceExecutionId")}>
                  {trace.identifiers.executionId}
                </Descriptions.Item>
                <Descriptions.Item label={t("opsFeedback.traceRunId")}>
                  {trace.identifiers.runId ?? EM_DASH}
                </Descriptions.Item>
                <Descriptions.Item label={t("opsFeedback.traceFeedbackId")}>
                  {trace.identifiers.feedbackId ?? EM_DASH}
                </Descriptions.Item>
                <Descriptions.Item label={t("opsFeedback.traceObjectKey")}>
                  {trace.identifiers.answerObjectKey}
                </Descriptions.Item>
                <Descriptions.Item label={t("opsFeedback.traceLinkedIssues")}>
                  {trace.linkedIssues.length === 0 ? (
                    <Text type="secondary">{t("opsFeedback.traceNoLinkedIssues")}</Text>
                  ) : (
                    <Space direction="vertical" size={2}>
                      {trace.linkedIssues.map((issue) => (
                        <span key={issue.id}>
                          #{issue.id} · {issue.ruleKey} · {issue.status}
                        </span>
                      ))}
                    </Space>
                  )}
                </Descriptions.Item>
              </Descriptions>
              <Space style={{ marginTop: 12 }}>
                <a href={trace.navigation.qualityPath}>
                  {t("opsFeedback.traceIssueLink")}
                </a>
                <a href={trace.navigation.feedbackPath}>
                  {t("opsFeedback.traceBackToQuestion")}
                </a>
              </Space>
            </>
          ) : null}
        </Spin>
      </Modal>
    </Card>
  );
}

/** 状态配色（未知状态回落灰色，不误导）。 */
function stateColor(value: string): string {
  switch (value) {
    case "APPROVED":
      return "green";
    case "REJECTED":
      return "red";
    case "CLOSED":
      return "default";
    case "ATTRIBUTED":
      return "blue";
    case "ARBITRATED":
      return "cyan";
    default:
      return "orange";
  }
}

const EM_DASH = "—";
