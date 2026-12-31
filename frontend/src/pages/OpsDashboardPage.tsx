/** 运行看板页（批 5c T7）。
 *
 * 只读展示文档处理管线与检索质量六块聚合（队列 / 耗时 / 失败 / 复核 / 证据 /
 * 召回），数据来自 T6 `fetchOpsDashboardSummary`。要点：
 * - 轮询调度（setTimeout 链 / 可见性暂停 / 手动刷新重置）见
 *   `components/ops/useOpsDashboardPolling.ts`；
 * - 比例 / 分位无样本时后端返回 null ⇒ 显示「—」，绝不拿 0 冒充；
 * - severity 由后端 SSOT 驱动 Tag 颜色（ok 绿 / warn 橙 / error 红 / unknown 灰）；
 * - `dataNotes[].code` 是词表键，前端映射 i18n 文案；
 * - 非 admin 调端点得 403 ⇒ 顶部可行动错误（需要管理员权限）。
 */

import { useCallback, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { fetchOpsDashboardSummary } from "../api/opsDashboard";
import { statusOf } from "../api/document";
import { useTranslation } from "../i18n";
import PageHeader from "../components/layout/PageHeader";
import OpsMetricsPanel from "../components/ops/OpsMetricsPanel";
import { OpsOverviewCards } from "../components/ops/OpsOverviewCards";
import { OpsQueueCard } from "../components/ops/OpsQueueCard";
import { OpsTimingCard } from "../components/ops/OpsTimingCard";
import { OpsToolbar } from "../components/ops/OpsToolbar";
import { useOpsDashboardPolling } from "../components/ops/useOpsDashboardPolling";
import {
  DEFAULT_WINDOW_HOURS,
  EM_DASH,
  HTTP_FORBIDDEN,
  formatRate,
  formatTime,
  hasAnyData,
} from "../components/ops/opsDashboardFormat";
import type {
  OpsDataNote,
  OpsDashboardSummary,
  OpsEvidence,
  OpsFailureStage,
  OpsFailures,
  OpsRecall,
  OpsReview,
  OpsRunLevelItem,
} from "../types/opsDashboard";

const { Text } = Typography;

function KeyCountTable({ title, rows }: { title: string; rows: OpsRunLevelItem[] }) {
  const { t } = useTranslation();
  const columns: ColumnsType<OpsRunLevelItem> = [
    { title: t("opsDashboard.failure.errorCode"), dataIndex: "errorCode" },
    { title: t("opsDashboard.failure.count"), dataIndex: "count", align: "right" },
  ];
  return (
    <div style={{ marginTop: 8 }}>
      <Text strong>{title}</Text>
      <Table<OpsRunLevelItem>
        rowKey="errorCode"
        size="small"
        columns={columns}
        dataSource={rows}
        pagination={false}
        locale={{ emptyText: t("opsDashboard.empty") }}
      />
    </div>
  );
}

function OpsFailureCard({ failures }: { failures: OpsFailures }) {
  const { t } = useTranslation();
  const stageColumns: ColumnsType<OpsFailureStage> = [
    { title: t("opsDashboard.failure.stage"), dataIndex: "stage" },
    { title: t("opsDashboard.failure.kind"), dataIndex: "kind" },
    { title: t("opsDashboard.failure.succeeded"), dataIndex: "succeeded", align: "right" },
    { title: t("opsDashboard.failure.failed"), dataIndex: "failed", align: "right" },
    { title: t("opsDashboard.failure.total"), dataIndex: "total", align: "right" },
    {
      title: t("opsDashboard.failure.failureRate"),
      dataIndex: "failureRate",
      align: "right",
      render: (value: number | null) => formatRate(value),
    },
  ];
  const codeColumns: ColumnsType<{ stage: string; errorCode: string; count: number }> = [
    { title: t("opsDashboard.failure.stage"), dataIndex: "stage" },
    { title: t("opsDashboard.failure.errorCode"), dataIndex: "errorCode" },
    { title: t("opsDashboard.failure.count"), dataIndex: "count", align: "right" },
  ];
  return (
    <Card size="small" title={t("opsDashboard.sections.failure")} style={{ marginBottom: 12 }}>
      <Text strong>{t("opsDashboard.failure.byStage")}</Text>
      <Table<OpsFailureStage>
        rowKey={(row) => `${row.stage}-${row.kind}`}
        size="small"
        columns={stageColumns}
        dataSource={failures.byStage}
        pagination={false}
        locale={{ emptyText: t("opsDashboard.empty") }}
      />
      <Text strong style={{ display: "block", marginTop: 8 }}>
        {t("opsDashboard.failure.byErrorCode")}
      </Text>
      <Table<{ stage: string; errorCode: string; count: number }>
        rowKey={(row) => `${row.stage}-${row.errorCode}`}
        size="small"
        columns={codeColumns}
        dataSource={failures.byErrorCode}
        pagination={false}
        locale={{ emptyText: t("opsDashboard.empty") }}
      />
      <Row gutter={12}>
        <Col xs={24} sm={12}>
          <KeyCountTable title={t("opsDashboard.failure.runLevelParse")} rows={failures.runLevel.parse} />
        </Col>
        <Col xs={24} sm={12}>
          <KeyCountTable title={t("opsDashboard.failure.runLevelIndex")} rows={failures.runLevel.index} />
        </Col>
      </Row>
    </Card>
  );
}

interface ReviewRow {
  key: string;
  label: string;
  reviewed: number;
  total: number;
  rate: number | null;
  acceptanceRate?: number | null;
}

function OpsReviewCard({ review }: { review: OpsReview }) {
  const { t } = useTranslation();
  const rows: ReviewRow[] = [
    { key: "blocks", label: t("opsDashboard.review.blocks"), ...review.blocks },
    {
      key: "clauseCandidates",
      label: t("opsDashboard.review.clauseCandidates"),
      ...review.clauseCandidates,
      acceptanceRate: review.clauseCandidates.acceptanceRate,
    },
    {
      key: "graphicRelations",
      label: t("opsDashboard.review.graphicRelations"),
      ...review.workInstruction.graphicRelations,
    },
    {
      key: "graphicEvidence",
      label: t("opsDashboard.review.graphicEvidence"),
      ...review.workInstruction.graphicEvidence,
    },
    {
      key: "workbookIssues",
      label: t("opsDashboard.review.workbookIssues"),
      ...review.workInstruction.workbookIssues,
    },
  ];
  const columns: ColumnsType<ReviewRow> = [
    { title: t("opsDashboard.review.item"), dataIndex: "label" },
    { title: t("opsDashboard.review.reviewed"), dataIndex: "reviewed", align: "right" },
    { title: t("opsDashboard.review.total"), dataIndex: "total", align: "right" },
    {
      title: t("opsDashboard.review.rate"),
      dataIndex: "rate",
      align: "right",
      render: (value: number | null) => formatRate(value),
    },
    {
      title: t("opsDashboard.review.acceptanceRate"),
      dataIndex: "acceptanceRate",
      align: "right",
      render: (value: number | null | undefined) =>
        value === undefined ? EM_DASH : formatRate(value),
    },
  ];
  return (
    <Card size="small" title={t("opsDashboard.sections.review")} style={{ marginBottom: 12 }}>
      <Table<ReviewRow>
        rowKey="key"
        size="small"
        columns={columns}
        dataSource={rows}
        pagination={false}
        locale={{ emptyText: t("opsDashboard.empty") }}
      />
    </Card>
  );
}

function OpsEvidenceCard({ evidence }: { evidence: OpsEvidence }) {
  const { t } = useTranslation();
  return (
    <Card size="small" title={t("opsDashboard.sections.evidence")} style={{ marginBottom: 12 }}>
      <Row gutter={12}>
        <Col xs={24} sm={12}>
          <Descriptions size="small" column={1} title={t("opsDashboard.evidence.documents")}>
            <Descriptions.Item label={t("opsDashboard.evidence.applicable")}>
              {evidence.documents.applicable}
            </Descriptions.Item>
            <Descriptions.Item label={t("opsDashboard.evidence.withAccepted")}>
              {evidence.documents.withAccepted}
            </Descriptions.Item>
            <Descriptions.Item label={t("opsDashboard.evidence.aiReady")}>
              {evidence.documents.aiReady}
            </Descriptions.Item>
            <Descriptions.Item label={t("opsDashboard.evidence.rate")}>
              {formatRate(evidence.documents.rate)}
            </Descriptions.Item>
          </Descriptions>
        </Col>
        <Col xs={24} sm={12}>
          <Descriptions size="small" column={1} title={t("opsDashboard.evidence.clauses")}>
            <Descriptions.Item label={t("opsDashboard.evidence.accepted")}>
              {evidence.clauses.accepted}
            </Descriptions.Item>
            <Descriptions.Item label={t("opsDashboard.evidence.reviewed")}>
              {evidence.clauses.reviewed}
            </Descriptions.Item>
            <Descriptions.Item label={t("opsDashboard.evidence.rate")}>
              {formatRate(evidence.clauses.rate)}
            </Descriptions.Item>
          </Descriptions>
        </Col>
      </Row>
    </Card>
  );
}

function OpsRecallCard({ recall }: { recall: OpsRecall | null }) {
  const { t } = useTranslation();
  if (recall === null) {
    return (
      <Card size="small" title={t("opsDashboard.sections.recall")} style={{ marginBottom: 12 }}>
        <Empty description={t("opsDashboard.noRecall")} />
      </Card>
    );
  }
  const freshness = recall.stale ? t("opsDashboard.recall.stale") : t("opsDashboard.recall.fresh");
  return (
    <Card
      size="small"
      title={t("opsDashboard.sections.recall")}
      style={{ marginBottom: 12 }}
      extra={
        <Space>
          <Tag color={recall.stale ? "orange" : "green"}>{freshness}</Tag>
          <Tag color={recall.passed ? "green" : "red"}>
            {t(recall.passed ? "opsDashboard.recall.passed" : "opsDashboard.recall.notPassed")}
          </Tag>
        </Space>
      }
    >
      <Space size="large" wrap>
        <Statistic title={t("opsDashboard.recall.hitAt3")} value={formatRate(recall.metrics.hitAt3)} />
        <Statistic title={t("opsDashboard.recall.hitAt5")} value={formatRate(recall.metrics.hitAt5)} />
        <Statistic title={t("opsDashboard.recall.mrr")} value={formatRate(recall.metrics.mrr)} />
        <Statistic title={t("opsDashboard.recall.pageHitRate")} value={formatRate(recall.metrics.pageHitRate)} />
        <Statistic
          title={t("opsDashboard.recall.negativeRejectRate")}
          value={formatRate(recall.metrics.negativeRejectRate)}
        />
      </Space>
      <Descriptions size="small" column={2} style={{ marginTop: 12 }}>
        <Descriptions.Item label={t("opsDashboard.recall.runAt")}>{formatTime(recall.runAt)}</Descriptions.Item>
        <Descriptions.Item label={t("opsDashboard.recall.engine")}>{recall.engine ?? EM_DASH}</Descriptions.Item>
        <Descriptions.Item label={t("opsDashboard.recall.caseCount")}>{recall.caseCount}</Descriptions.Item>
        <Descriptions.Item label={t("opsDashboard.recall.sampleCount")}>
          {recall.sampleCount === null ? EM_DASH : recall.sampleCount}
        </Descriptions.Item>
      </Descriptions>
      <Button type="link" href="/retrieval-evals" style={{ paddingInline: 0 }}>
        {t("opsDashboard.recall.viewEval")}
      </Button>
    </Card>
  );
}

function OpsDataNotes({ notes }: { notes: OpsDataNote[] }) {
  const { t } = useTranslation();
  if (notes.length === 0) return null;
  return (
    <Card
      size="small"
      type="inner"
      title={t("opsDashboard.notes.title")}
      style={{ marginTop: 12 }}
      data-testid="ops-data-notes"
    >
      <Space direction="vertical">
        {notes.map((note) => (
          <Text key={note.code}>{t(`opsDashboard.notes.${note.code}`, { count: note.count })}</Text>
        ))}
      </Space>
    </Card>
  );
}

type OpsLoadError = "forbidden" | "failed" | null;

export function OpsDashboardPage() {
  const { t } = useTranslation();
  const [windowHours, setWindowHours] = useState<number>(DEFAULT_WINDOW_HOURS);
  const [summary, setSummary] = useState<OpsDashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<OpsLoadError>(null);

  const load = useCallback(async (): Promise<void> => {
    setLoading(true);
    try {
      const data = await fetchOpsDashboardSummary({ windowHours });
      setSummary(data);
      setError(null);
    } catch (cause: unknown) {
      // 失败保留上一次成功数据；仅顶部提示（403 = 非 admin 正常访问）。
      setError(statusOf(cause) === HTTP_FORBIDDEN ? "forbidden" : "failed");
    } finally {
      setLoading(false);
    }
  }, [windowHours]);

  // setTimeout 链 + 可见性暂停 + 手动刷新重置；load 引用变化（窗口切换）自动重建。
  const { refresh } = useOpsDashboardPolling(load);

  const renderBody = () => {
    if (summary === null) {
      return loading ? <Card loading /> : error ? null : <Empty description={t("opsDashboard.empty")} />;
    }
    if (!hasAnyData(summary)) {
      return <Empty description={t("opsDashboard.empty")} data-testid="ops-empty" />;
    }
    return (
      <>
        {/* OPS-01 · V1.5.1 D 线：运营指标（问答量 / 活跃用户 / 无答案 / 检索命中 /
            SQL 成功率 / 响应时间 / Token / 成本），口径与看板同源。 */}
        <div style={{ marginBottom: 12 }}>
          <OpsMetricsPanel />
        </div>
        <OpsOverviewCards summary={summary} />
        <OpsQueueCard queue={summary.queue} />
        <OpsTimingCard timing={summary.timing} windowHours={windowHours} />
        <OpsFailureCard failures={summary.failures} />
        <OpsReviewCard review={summary.review} />
        <OpsEvidenceCard evidence={summary.evidence} />
        <OpsRecallCard recall={summary.recall} />
        <OpsDataNotes notes={summary.dataNotes} />
      </>
    );
  };

  return (
    <div>
      <PageHeader title={t("opsDashboard.title")} />
      <OpsToolbar
        windowHours={windowHours}
        onWindowChange={setWindowHours}
        loading={loading}
        onRefresh={refresh}
        generatedAt={summary?.generatedAt ?? null}
      />
      {error ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={t(error === "forbidden" ? "opsDashboard.forbidden" : "opsDashboard.loadFailed")}
          action={
            <Button size="small" onClick={refresh}>
              {t("common.refresh")}
            </Button>
          }
        />
      ) : null}
      {renderBody()}
    </div>
  );
}

export default OpsDashboardPage;
