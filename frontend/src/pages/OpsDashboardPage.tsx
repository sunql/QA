/** 运行看板页（批 5c T7）。
 *
 * 只读展示文档处理管线与检索质量六块聚合（队列 / 耗时 / 失败 / 复核 / 证据 /
 * 召回），数据来自 T6 `fetchOpsDashboardSummary`。要点：
 * - 30s 轮询 + 卸载清理；窗口切换重置分页并立即重取；
 * - 比例 / 分位无样本时后端返回 null ⇒ 显示「—」，绝不拿 0 冒充；
 * - severity 由后端 SSOT 驱动 Tag 颜色（ok 绿 / warn 橙 / error 红 / unknown 灰）；
 * - `dataNotes[].code` 是词表键，前端映射 i18n 文案；
 * - 非 admin 调端点得 403 ⇒ 顶部可行动错误（需要管理员权限）。
 */

import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { ReloadOutlined } from "@ant-design/icons";
import { fetchOpsDashboardSummary } from "../api/opsDashboard";
import { statusOf } from "../api/document";
import { useTranslation } from "../i18n";
import { useTablePagination } from "../utils/useTablePagination";
import type {
  OpsDataNote,
  OpsDataNoteCode,
  OpsDashboardSummary,
  OpsEvidence,
  OpsFailureStage,
  OpsFailures,
  OpsQueue,
  OpsQueueStage,
  OpsRecall,
  OpsReview,
  OpsRunLevelItem,
  OpsSeverityLevel,
  OpsStats,
  OpsTiming,
} from "../types/opsDashboard";

const { Text } = Typography;
const EM_DASH = "—";
const OPS_POLL_INTERVAL_MS = 30_000;
const DEFAULT_WINDOW_HOURS = 24;
const HTTP_FORBIDDEN = 403;

const SEVERITY_COLOR: Record<OpsSeverityLevel, string> = {
  ok: "green",
  warn: "orange",
  error: "red",
  unknown: "default",
};

const SEVERITY_LABEL_KEY: Record<OpsSeverityLevel, string> = {
  ok: "opsDashboard.severityLevels.ok",
  warn: "opsDashboard.severityLevels.warn",
  error: "opsDashboard.severityLevels.error",
  unknown: "opsDashboard.severityLevels.unknown",
};

const WINDOW_OPTIONS: ReadonlyArray<{ value: number; labelKey: string }> = [
  { value: 24, labelKey: "opsDashboard.window24h" },
  { value: 72, labelKey: "opsDashboard.window72h" },
  { value: 168, labelKey: "opsDashboard.window7d" },
  { value: 720, labelKey: "opsDashboard.window30d" },
];

const NOTE_LABEL_KEY: Record<OpsDataNoteCode, string> = {
  LEGACY_QUEUE_WAIT_MISSING: "opsDashboard.notes.LEGACY_QUEUE_WAIT_MISSING",
  NO_PUBLISHED_PARSE_RUN: "opsDashboard.notes.NO_PUBLISHED_PARSE_RUN",
  CONTRACT_DOCS_WITHOUT_CANDIDATES: "opsDashboard.notes.CONTRACT_DOCS_WITHOUT_CANDIDATES",
  NO_RECALL_RUN: "opsDashboard.notes.NO_RECALL_RUN",
  RECALL_SNAPSHOT_STALE: "opsDashboard.notes.RECALL_SNAPSHOT_STALE",
};

/** 比例：null ⇒ 「—」（无样本），否则百分比一位小数。 */
function formatRate(rate: number | null): string {
  return rate === null ? EM_DASH : `${(rate * 100).toFixed(1)}%`;
}

/** 毫秒：null ⇒ 「—」（无样本或样本不足）。 */
function formatMs(value: number | null): string {
  return value === null ? EM_DASH : `${Math.round(value)} ms`;
}

/** 秒：null ⇒ 「—」。 */
function formatSeconds(value: number | null): string {
  return value === null ? EM_DASH : `${Math.round(value)} s`;
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleString();
}

function SeverityTag({ severity, testId }: { severity: OpsSeverityLevel; testId: string }) {
  const { t } = useTranslation();
  return (
    <Tag data-testid={testId} color={SEVERITY_COLOR[severity]}>
      {t(SEVERITY_LABEL_KEY[severity])}
    </Tag>
  );
}

interface OpsToolbarProps {
  windowHours: number;
  onWindowChange: (value: number) => void;
  loading: boolean;
  onRefresh: () => void;
  generatedAt: string | null;
}

function OpsToolbar({ windowHours, onWindowChange, loading, onRefresh, generatedAt }: OpsToolbarProps) {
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

function OpsOverviewCards({ summary }: { summary: OpsDashboardSummary }) {
  const { t } = useTranslation();
  const failedCount = summary.failures.byStage.reduce((sum, row) => sum + row.failed, 0);
  const hitAt5 = summary.recall?.metrics.hitAt5 ?? null;
  return (
    <Row gutter={12} style={{ marginBottom: 12 }}>
      <Col xs={24} sm={8}>
        <Card
          size="small"
          title={t("opsDashboard.severitySections.queue")}
          extra={<SeverityTag severity={summary.severity.queue} testId="ops-severity-queue" />}
        >
          <div data-testid="ops-queue-active">
            <Statistic title={t("opsDashboard.queue.active")} value={summary.queue.active} />
          </div>
        </Card>
      </Col>
      <Col xs={24} sm={8}>
        <Card
          size="small"
          title={t("opsDashboard.severitySections.failure")}
          extra={<SeverityTag severity={summary.severity.failure} testId="ops-severity-failure" />}
        >
          <Statistic title={t("opsDashboard.failure.failed")} value={failedCount} />
        </Card>
      </Col>
      <Col xs={24} sm={8}>
        <Card
          size="small"
          title={t("opsDashboard.severitySections.recall")}
          extra={<SeverityTag severity={summary.severity.recall} testId="ops-severity-recall" />}
        >
          <Statistic title={t("opsDashboard.recall.hitAt5")} value={formatRate(hitAt5)} />
        </Card>
      </Col>
    </Row>
  );
}

function OpsQueueCard({ queue }: { queue: OpsQueue }) {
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

interface TimingRow {
  key: string;
  labelKey: string;
  stats: OpsStats;
}

function OpsTimingCard({ timing, windowHours }: { timing: OpsTiming; windowHours: number }) {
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
          <Text key={note.code}>{t(NOTE_LABEL_KEY[note.code] ?? note.code, { count: note.count })}</Text>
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

  useEffect(() => {
    void load();
  }, [load]);

  // 固定 30s 轮询；卸载 / 窗口切换（load 变引用）时重置计时器并清理。
  useEffect(() => {
    const timer = window.setInterval(() => {
      void load();
    }, OPS_POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  return (
    <div>
      <OpsToolbar
        windowHours={windowHours}
        onWindowChange={setWindowHours}
        loading={loading}
        onRefresh={() => void load()}
        generatedAt={summary?.generatedAt ?? null}
      />
      {error ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={t(error === "forbidden" ? "opsDashboard.forbidden" : "opsDashboard.loadFailed")}
          action={
            <Button size="small" onClick={() => void load()}>
              {t("common.refresh")}
            </Button>
          }
        />
      ) : null}
      {summary ? (
        <>
          <OpsOverviewCards summary={summary} />
          <OpsQueueCard queue={summary.queue} />
          <OpsTimingCard timing={summary.timing} windowHours={windowHours} />
          <OpsFailureCard failures={summary.failures} />
          <OpsReviewCard review={summary.review} />
          <OpsEvidenceCard evidence={summary.evidence} />
          <OpsRecallCard recall={summary.recall} />
          <OpsDataNotes notes={summary.dataNotes} />
        </>
      ) : loading ? (
        <Card loading />
      ) : error ? null : (
        // 首次加载失败时顶部 Alert 已经给出可行动错误，不再叠加误导性的空态。
        <Empty description={t("opsDashboard.empty")} />
      )}
    </div>
  );
}

export default OpsDashboardPage;
