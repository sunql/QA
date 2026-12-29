/** OPS-01 · V1.5.1 D 线 —— 反馈闭环面板。
 *
 * 展示反馈闭环的当前状态：正式评分分母（唯一题数）+ 闭环案件列表。
 *
 * 展示规则：
 * - **未批准样本不进正式分母**：分母卡展示「唯一题数」，并单列「待处理案件」；
 * - **重放不重复入题**：案件列表展示 ``sampleKey``（题目键）与重放来源，
 *   同一题目的重放不会把唯一题数 +1；
 * - **默认脱敏**：面板不展示任何用户备注原文。
 *
 * GOV-01 双向导航（R14 / V1.5.2）：
 * - 追溯弹窗消费 ``trace.navigation.backLink``（``gov01-quality-link/v1``），
 *   仅经 ``buildSafeQualityLink`` 校验后的**站内质量路由 + 契约参数**导航；
 * - 关联强度 ``CONFIRMED`` / ``POSSIBLE`` / ``versionMatch`` 中文区分展示，
 *   ``POSSIBLE`` 或版本不一致**不得**展示为已确认；
 * - 缺授权回链 ⇒ 只给静态安全退路（不推测 URL、不转发任意查询串）；
 * - 切换记录 / 迟到响应 / 撤权（401/403）⇒ 清空旧追溯内容，不留旧链接。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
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
  Tooltip,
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
import { statusOf } from "../../api/document";
import { useTranslation } from "../../i18n";
import HelpDrawer from "../common/HelpDrawer";
import { useTablePagination } from "../../utils/useTablePagination";
import {
  QUALITY_FALLBACK_PATH,
  FEEDBACK_PATH,
  buildIssueDetailLink,
  buildSafeQualityLink,
  isConfirmedFeedbackLink,
  parseCaseIdParam,
} from "../../utils/governanceQualityLink";
import type {
  OpsFeedbackCase,
  OpsFeedbackLinkedIssue,
  OpsFeedbackTrace,
  OpsOfficialSamples,
} from "../../types/opsFeedback";

const { Text } = Typography;

export interface OpsFeedbackPanelProps {
  /** 是否展示「导入反馈」按钮（写动作：admin-only）。 */
  canWrite?: boolean;
}

type Translate = (
  key: string,
  vars?: Readonly<Record<string, string | number | boolean>>,
) => string;

function isAuthError(err: unknown): boolean {
  const status = statusOf(err);
  return status === 401 || status === 403;
}

function opsEnumLabel(t: Translate, group: string, value: string): string {
  const key = `opsFeedback.${group}.${value}`;
  const translated = t(key);
  return translated === key ? value : translated;
}

function issueStatusLabel(t: Translate, status: string): string {
  return opsEnumLabel(t, "issueStates", status);
}

function linkedRelationLabel(t: Translate, issue: OpsFeedbackLinkedIssue): string {
  if (isConfirmedFeedbackLink(issue)) return t("opsFeedback.relations.confirmed");
  if (issue.relation === "CONFIRMED") return t("opsFeedback.relations.versionMismatch");
  if (issue.versionMatch === false) {
    return t("opsFeedback.relations.possibleVersionMismatch");
  }
  return t("opsFeedback.relations.possible");
}

function linkedRelationColor(issue: OpsFeedbackLinkedIssue): string {
  if (isConfirmedFeedbackLink(issue)) return "green";
  if (issue.relation === "CONFIRMED") return "orange";
  return "default";
}

export default function OpsFeedbackPanel({ canWrite = false }: OpsFeedbackPanelProps) {
  const { t } = useTranslation();
  const { pagination } = useTablePagination();
  const [searchParams] = useSearchParams();
  const requestedCaseId = parseCaseIdParam(searchParams.get("caseId"));
  const [samples, setSamples] = useState<OpsOfficialSamples | null>(null);
  const [rows, setRows] = useState<OpsFeedbackCase[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [traceOpen, setTraceOpen] = useState(false);
  const [traceLoading, setTraceLoading] = useState(false);
  const [traceError, setTraceError] = useState<string | null>(null);
  const [trace, setTrace] = useState<OpsFeedbackTrace | null>(null);
  const [traceCaseId, setTraceCaseId] = useState<number | null>(null);

  const mountedRef = useRef(true);
  const loadSeq = useRef(0);
  const traceSeq = useRef(0);
  const autoOpenedCaseRef = useRef<number | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const clearTraceState = useCallback(() => {
    traceSeq.current += 1;
    setTraceOpen(false);
    setTraceLoading(false);
    setTraceError(null);
    setTrace(null);
    setTraceCaseId(null);
  }, []);

  const load = useCallback(async () => {
    const seq = ++loadSeq.current;
    setLoading(true);
    setError(null);
    try {
      const [official, cases] = await Promise.all([
        fetchOpsOfficialSamples(),
        fetchOpsFeedbackCases({ limit: 50 }),
      ]);
      if (!mountedRef.current || seq !== loadSeq.current) return;
      setSamples(official);
      setRows(cases.rows);
      setTotal(cases.total);
    } catch (err) {
      if (!mountedRef.current || seq !== loadSeq.current) return;
      if (isAuthError(err)) {
        // 撤权 ⇒ 清除已加载的案件 / 分母 / 追溯内容（不留旧证据）。
        setSamples(null);
        setRows([]);
        setTotal(0);
        clearTraceState();
      }
      setError(err instanceof Error ? err.message : "unknown");
    } finally {
      if (mountedRef.current && seq === loadSeq.current) setLoading(false);
    }
  }, [clearTraceState]);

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

  const openTrace = useCallback(
    async (caseId: number) => {
      const seq = ++traceSeq.current;
      setTraceCaseId(caseId);
      setTraceOpen(true);
      setTraceLoading(true);
      setTraceError(null);
      setTrace(null);
      try {
        const next = await fetchOpsFeedbackTrace(caseId);
        if (!mountedRef.current || seq !== traceSeq.current) return;
        setTrace(next);
      } catch (err) {
        if (!mountedRef.current || seq !== traceSeq.current) return;
        setTrace(null);
        setTraceError(
          isAuthError(err) ? t("opsFeedback.traceForbidden") : t("opsFeedback.traceLoadFailed"),
        );
      } finally {
        if (mountedRef.current && seq === traceSeq.current) setTraceLoading(false);
      }
    },
    [t],
  );

  // 深链 / 从质量页返回：`/retrieval-evals?caseId=N` 自动打开对应反馈追踪。
  useEffect(() => {
    if (requestedCaseId === null) return;
    if (autoOpenedCaseRef.current === requestedCaseId) return;
    autoOpenedCaseRef.current = requestedCaseId;
    void openTrace(requestedCaseId);
  }, [requestedCaseId, openTrace]);

  const closeTrace = useCallback(() => {
    if (mountedRef.current) clearTraceState();
  }, [clearTraceState]);

  const safeQualityLink = useMemo(
    () => buildSafeQualityLink(trace?.navigation?.backLink?.path),
    [trace],
  );
  const backLink = trace?.navigation?.backLink ?? null;

  const columns: ColumnsType<OpsFeedbackCase> = [
    {
      title: (
        <Tooltip title={t("opsFeedback.columnHint.sampleKey")}>
          <span>{t("opsFeedback.columns.sampleKey")}</span>
        </Tooltip>
      ),
      dataIndex: "sampleKey",
      key: "sampleKey",
      ellipsis: true,
    },
    {
      title: (
        <Tooltip title={t("opsFeedback.columnHint.state")}>
          <span>{t("opsFeedback.columns.state")}</span>
        </Tooltip>
      ),
      dataIndex: "state",
      key: "state",
      render: (value: string) => (
        <Tag color={stateColor(value)}>{opsEnumLabel(t, "states", value)}</Tag>
      ),
    },
    {
      title: (
        <Tooltip title={t("opsFeedback.columnHint.attribution")}>
          <span>{t("opsFeedback.columns.attribution")}</span>
        </Tooltip>
      ),
      dataIndex: "attribution",
      key: "attribution",
      render: (value: string | null) =>
        value ? opsEnumLabel(t, "attributions", value) : EM_DASH,
    },
    {
      title: (
        <Tooltip title={t("opsFeedback.columnHint.arbitration")}>
          <span>{t("opsFeedback.columns.arbitration")}</span>
        </Tooltip>
      ),
      dataIndex: "arbitration",
      key: "arbitration",
      render: (value: string | null) =>
        value ? opsEnumLabel(t, "arbitrations", value) : EM_DASH,
    },
    {
      title: (
        <Tooltip title={t("opsFeedback.columnHint.ownerPackage")}>
          <span>{t("opsFeedback.columns.ownerPackage")}</span>
        </Tooltip>
      ),
      dataIndex: "ownerPackage",
      key: "ownerPackage",
      render: (value: string | null) => value ?? EM_DASH,
    },
    {
      title: (
        <Tooltip title={t("opsFeedback.columnHint.replay")}>
          <span>{t("opsFeedback.columns.replay")}</span>
        </Tooltip>
      ),
      dataIndex: "replayExecutionId",
      key: "replayExecutionId",
      render: (value: string | null) => value ?? EM_DASH,
    },
    {
      title: (
        <Tooltip title={t("opsFeedback.columnHint.trace")}>
          <span>{t("opsFeedback.columns.trace")}</span>
        </Tooltip>
      ),
      key: "trace",
      width: 90,
      render: (_value, record) => (
        <Button
          size="small"
          type="link"
          title={t("opsFeedback.hints.trace")}
          onClick={() => void openTrace(record.id)}
          data-testid={`ops-feedback-trace-${record.id}`}
        >
          {t("opsFeedback.columns.trace")}
        </Button>
      ),
    },
  ];

  const renderLinkedIssue = (issue: OpsFeedbackLinkedIssue) => {
    const relationLabel = linkedRelationLabel(t, issue);
    const issueLink = buildIssueDetailLink(backLink, issue.id);
    return (
      <div key={issue.id} data-testid={`ops-trace-issue-${issue.id}`}>
        <Space wrap size={4}>
          <span>#{issue.id}</span>
          <span>
            {t("opsFeedback.traceIssueTitle")}：{issue.title}
          </span>
          <span>
            {t("opsFeedback.traceIssueRule")}：{issue.ruleKey}
          </span>
          <span>
            {t("opsFeedback.traceIssueStatus")}：{issueStatusLabel(t, issue.status)}
          </span>
          <span>
            {t("opsFeedback.traceIssueVersion")}：{issue.versionKey}
          </span>
          <Tag
            color={linkedRelationColor(issue)}
            data-testid={`ops-trace-relation-${issue.id}`}
          >
            {relationLabel}
          </Tag>
          <Tag
            color={issue.versionMatch ? "blue" : "orange"}
            data-testid={`ops-trace-version-match-${issue.id}`}
          >
            {issue.versionMatch
              ? t("opsFeedback.versionMatch")
              : t("opsFeedback.versionMismatch")}
          </Tag>
          {issueLink ? (
            <Link
              to={issueLink}
              data-testid={`ops-trace-open-issue-${issue.id}`}
              title={t("opsFeedback.hints.openIssue")}
            >
              {t("opsFeedback.traceOpenIssue")}
            </Link>
          ) : null}
        </Space>
      </div>
    );
  };

  return (
    <Card
      size="small"
      title={t("opsFeedback.title")}
      extra={
        <Space>
          <HelpDrawer
            title={t("ui02.help.title", { page: t("opsFeedback.title") })}
            triggerAriaLabel={t("ui02.help.triggerLabel", {
              page: t("opsFeedback.title"),
            })}
            triggerTestId="ui02-ops-feedback-help-trigger"
            drawerTestId="ui02-ops-feedback-help-content"
          >
            <Space direction="vertical" size={4} style={{ width: "100%" }}>
              <Text>{t("ui02B.opsFeedback.purpose")}</Text>
              <Text>{t("ui02B.opsFeedback.step1")}</Text>
              <Text>{t("ui02B.opsFeedback.step2")}</Text>
            </Space>
          </HelpDrawer>
          {canWrite ? (
            <Button
              size="small"
              onClick={() => void onIngest()}
              title={t("opsFeedback.hints.ingest")}
            >
              {t("opsFeedback.ingest")}
            </Button>
          ) : null}
          <Button
            size="small"
            icon={<ReloadOutlined />}
            loading={loading}
            title={t("opsFeedback.hints.refresh")}
            onClick={() => void load()}
          >
            {t("common.refresh")}
          </Button>
        </Space>
      }
    >
      <Text
        type="secondary"
        style={{ fontSize: 12, display: "block", marginBottom: 8 }}
        data-testid="ops-feedback-keep-notice"
      >
        {t("ui02B.opsFeedback.keepNotice")}
      </Text>
      {error ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("opsFeedback.loadFailed")}
          action={
            <Button size="small" onClick={() => void load()} data-testid="ops-feedback-retry">
              {t("common.retry")}
            </Button>
          }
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
        onCancel={closeTrace}
        footer={null}
        title={t("opsFeedback.traceTitle")}
        width={680}
        destroyOnClose
      >
        {traceError ? (
          <Alert
            type="error"
            showIcon
            message={traceError}
            data-testid="ops-trace-error"
            action={
              traceCaseId !== null ? (
                <Button
                  size="small"
                  data-testid="ops-trace-retry"
                  onClick={() => void openTrace(traceCaseId)}
                >
                  {t("common.retry")}
                </Button>
              ) : undefined
            }
          />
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
                    <Space direction="vertical" size={4} data-testid="ops-trace-linked-issues">
                      {trace.linkedIssues.map(renderLinkedIssue)}
                    </Space>
                  )}
                </Descriptions.Item>
              </Descriptions>
              <Space style={{ marginTop: 12 }} wrap>
                {safeQualityLink ? (
                  <Link
                    to={safeQualityLink}
                    data-testid="ops-trace-quality-link"
                    title={t("opsFeedback.hints.openQuality")}
                  >
                    {t("opsFeedback.traceIssueLink")}
                  </Link>
                ) : (
                  <Space
                    direction="vertical"
                    size={2}
                    data-testid="ops-trace-backlink-fallback"
                  >
                    <Text type="secondary">{t("opsFeedback.traceBackLinkUnavailable")}</Text>
                    <Link
                      to={QUALITY_FALLBACK_PATH}
                      data-testid="ops-trace-quality-fallback"
                      title={t("opsFeedback.hints.openQualityFallback")}
                    >
                      {t("opsFeedback.traceIssueLinkFallback")}
                    </Link>
                  </Space>
                )}
                <Link
                  to={FEEDBACK_PATH}
                  data-testid="ops-trace-feedback-link"
                  title={t("opsFeedback.hints.backToQuestion")}
                >
                  {t("opsFeedback.traceBackToQuestion")}
                </Link>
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
