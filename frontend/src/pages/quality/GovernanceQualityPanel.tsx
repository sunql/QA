/**
 * GOV-01 · 数据 / 本体 / 知识**质量联查**面板（V1.5.1 B 线第三批）。
 *
 * 挂在「数据质量」页的一个 Tab 下（`DataQualityPage` ⇒ `?tab=governanceQuality`）。
 *
 * ⚠️ **未运行 ≠ 零问题**（本面板的第一硬要求）
 * ----------------------------------------------------
 * 逐类检查状态有**四态**：`OK`（跑了且零问题）/ `FINDINGS`（跑了且有问题）/
 * `NOT_RUN`（**没跑**）/ `ERROR`（跑了但出错）。
 * ⇒ `NOT_RUN` 与 `ERROR` **都不得**显示成「0 个问题」——
 * 前端对这两态显示的是「未检查」/「检查出错」，并把 `issueCount` 标成 **—**。
 *
 * ⚠️ **计数不泄露**
 * ------------------
 * 后端只给 `totalVisible`（**当前用户可见**的问题数）⇒ 页面**只**显示这一个数。
 * 前端**不**自行拼装「全库总数」⇒ 失权用户拿不到「总数 vs 可见数」的差分。
 *
 * ⚠️ **写动作 admin 专属**
 * ----------------------
 * 扫描 / 认领 / 整改 / 复检 / 批次列表都是后端 `requireAdmin` ⇒ 非 admin
 * **不渲染**这些按钮（发了也是 403）。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Alert,
  App,
  Button,
  Card,
  Col,
  Empty,
  Row,
  Space,
  Spin,
  Statistic,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import { ReloadOutlined, ScanOutlined } from "@ant-design/icons";
import GovernanceQualityIssueDetail from "./GovernanceQualityIssueDetail";
import {
  buildBatchColumns,
  buildEventColumns,
  buildIssueColumns,
} from "./qualityIssueColumns";
import type { EChartsOption } from "echarts";
import EChart from "../../components/EChart";
import { useTranslation } from "../../i18n";
import HelpDrawer from "../../components/common/HelpDrawer";
import { useAuthStore } from "../../stores/authStore";
import { useTablePagination } from "../../utils/useTablePagination";
import { statusOf } from "../../api/document";
import {
  acknowledgeIssue,
  getIssue,
  getSummary,
  getTrend,
  listIssueEvents,
  listIssues,
  listScanBatches,
  recheckIssue,
  resolveIssue,
  runScan,
} from "../../api/governanceQuality";
import {
  QUALITY_FALLBACK_PATH,
  buildFeedbackReturnPath,
  sanitizeQualityBackLinkParams,
} from "../../utils/governanceQualityLink";
import type {
  GovCheckState,
  GovQualityIssue,
  GovQualityIssueEvent,
  GovQualityIssueParams,
  GovQualityScanBatch,
  GovQualitySummary,
  GovQualityTrend,
} from "../../types/governanceQuality";

/** 逐类检查状态 → 展示口径。
 *
 * ⚠️ `NOT_RUN` / `ERROR` 的 `issueCount` **不代表零问题** ⇒ 显示「—」。
 */
const CHECK_STATE_COLOR: Record<GovCheckState, string> = {
  OK: "green",
  FINDINGS: "orange",
  NOT_RUN: "default",
  ERROR: "red",
};

const CHECK_STATE_LABEL_KEY: Record<GovCheckState, string> = {
  OK: "governanceQuality.state.ok",
  FINDINGS: "governanceQuality.state.findings",
  NOT_RUN: "governanceQuality.state.notRun",
  ERROR: "governanceQuality.state.error",
};

interface CategoryStateCardProps {
  category: string;
  title: string;
  state: GovCheckState | undefined;
  issueCount: number | undefined;
  detail: string | undefined;
}

/** 逐类检查状态卡：**未运行**与**零问题**必须一眼可分。 */
function CategoryStateCard({
  category,
  title,
  state,
  issueCount,
  detail,
}: CategoryStateCardProps) {
  const { t } = useTranslation();
  const resolved = state ?? "NOT_RUN";
  const notRun = resolved === "NOT_RUN" || resolved === "ERROR";
  return (
    <Card size="small" data-testid={`govq-category-${category}`}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
        <span style={{ fontWeight: 500 }}>{title || category}</span>
        <Tag color={CHECK_STATE_COLOR[resolved]}>
          {t(CHECK_STATE_LABEL_KEY[resolved])}
        </Tag>
      </div>
      <Statistic
        title={t("governanceQuality.issueCount")}
        // ⚠️ 未运行 / 出错 ⇒ 显示「—」而不是 0（0 会被读成「查过、没问题」）。
        value={notRun ? "—" : (issueCount ?? 0)}
        valueStyle={{ fontSize: 22 }}
      />
      {detail ? (
        <Tooltip title={detail}>
          <div
            style={{
              fontSize: 12,
              color: "rgba(0,0,0,0.45)",
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
          >
            {detail}
          </div>
        </Tooltip>
      ) : null}
    </Card>
  );
}

export default function GovernanceQualityPanel() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const isAdmin = (user?.roles ?? []).includes("admin");

  const [summary, setSummary] = useState<GovQualitySummary | null>(null);
  const [issues, setIssues] = useState<GovQualityIssue[]>([]);
  const [trend, setTrend] = useState<GovQualityTrend | null>(null);
  const [batches, setBatches] = useState<GovQualityScanBatch[]>([]);
  const [events, setEvents] = useState<GovQualityIssueEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [scanning, setScanning] = useState(false);
  // 详情抽屉（B4：获准原运行 / 版本 / 责任人 / 原因 / 复检结果 + admin 反馈回链）。
  const [detailOpen, setDetailOpen] = useState(false);
  const [detailIssue, setDetailIssue] = useState<GovQualityIssue | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  // 请求序号：刷新可能重叠，只有最新一次允许提交状态。
  const requestSeq = useRef(0);
  const detailSeq = useRef(0);
  const mountedRef = useRef(true);
  const previousBackLinkIssueRef = useRef<number | null>(null);
  const lastDetailIssueIdRef = useRef<number | null>(null);

  // 回链参数（反馈页 → 质量页，`gov01-quality-link/v1`）：
  // 只认站内质量路由 + 契约参数白名单；非法 / 未知参数整组作废（不转发任意查询串）。
  const [searchParams] = useSearchParams();
  const searchKey = searchParams.toString();
  const backLink = useMemo(
    () => sanitizeQualityBackLinkParams(new URLSearchParams(searchKey)),
    [searchKey],
  );
  const backLinkRejected = backLink.rejected;
  const backLinkObjectKey = backLinkRejected ? "" : (backLink.objectKey ?? "");
  const backLinkVersionKey = backLinkRejected ? "" : (backLink.versionKey ?? "");
  const backLinkCaseId = backLinkRejected ? "" : (backLink.caseId ?? "");
  const backLinkIssueId = backLinkRejected ? null : (backLink.issueId ?? null);

  const issueQueryParams = useMemo<GovQualityIssueParams>(() => {
    const params: GovQualityIssueParams = { limit: 200 };
    if (backLinkObjectKey) params.objectKey = backLinkObjectKey;
    if (backLinkVersionKey) params.versionKey = backLinkVersionKey;
    return params;
  }, [backLinkObjectKey, backLinkVersionKey]);

  // 三个 Tab 各自一张表 ⇒ 各自独立的分页状态（不能共用一个 hook 实例）。
  // 统一走仓库通用分页模板 useTablePagination（禁硬编码分页对象字面量）。
  const { pagination: issuesPagination, setPage: setIssuesPage } =
    useTablePagination();
  const batchesPagination = useTablePagination();
  const eventsPagination = useTablePagination();

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const load = useCallback(async () => {
    const seq = ++requestSeq.current;
    setLoading(true);
    try {
      const [nextSummary, nextIssues, nextTrend] = await Promise.all([
        getSummary(),
        listIssues(issueQueryParams),
        getTrend(14),
      ]);
      if (!mountedRef.current || seq !== requestSeq.current) return;
      setSummary(nextSummary);
      setIssues(nextIssues);
      setTrend(nextTrend);
      setLoadFailed(false);
    } catch (err) {
      if (!mountedRef.current || seq !== requestSeq.current) return;
      // 撤权（401/403）⇒ 清除详情、列表、汇总与流水，不留旧证据。
      if (statusOf(err) === 401 || statusOf(err) === 403) {
        detailSeq.current += 1;
        setDetailOpen(false);
        setDetailIssue(null);
        setDetailError(null);
        setDetailLoading(false);
        setSummary(null);
        setIssues([]);
        setTrend(null);
        setBatches([]);
        setEvents([]);
      }
      // 错误已由 axios 拦截器 toast；页面保留内联 Alert（可读 + 可重试）。
      setLoadFailed(true);
    } finally {
      if (mountedRef.current && seq === requestSeq.current) setLoading(false);
    }
  }, [issueQueryParams]);

  const loadBatches = useCallback(async () => {
    if (!isAdmin) return;
    try {
      setBatches(await listScanBatches(20));
    } catch (err) {
      // 批次列表失败不影响主台账（错误已 toast）；撤权时清掉旧批次。
      if (statusOf(err) === 401 || statusOf(err) === 403) setBatches([]);
    }
  }, [isAdmin]);

  useEffect(() => {
    void load();
    void loadBatches();
  }, [load, loadBatches]);

  const handleScan = useCallback(async () => {
    setScanning(true);
    try {
      const result = await runScan();
      message.success(
        t("governanceQuality.scanDone", {
          created: result.created,
          refreshed: result.refreshed,
          closed: result.closed,
          reopened: result.reopened,
        }),
      );
      await load();
      await loadBatches();
    } catch (err: unknown) {
      // ⚠️ 扫描**开关关闭**时后端返回 404（对外「没有这个面」）⇒ 友好提示，
      // 不弹「请求失败 (HTTP 404)」（该请求已设 ``silentErrors``）。
      const status =
        typeof err === "object" && err !== null && "status" in err
          ? Number((err as { status: unknown }).status)
          : 0;
      if (status === 404) {
        message.warning(t("governanceQuality.scanDisabled"));
      } else {
        message.error(t("governanceQuality.scanFailed"));
      }
    } finally {
      setScanning(false);
    }
  }, [load, loadBatches, message, t]);

  const handleAcknowledge = useCallback(
    async (issue: GovQualityIssue) => {
      try {
        await acknowledgeIssue(issue.id, {
          responsibleUser: issue.responsibleUser ?? undefined,
        });
        message.success(t("governanceQuality.ackDone"));
        await load();
      } catch {
        // 错误已由拦截器 toast。
      }
    },
    [load, message, t],
  );

  const handleResolve = useCallback(
    async (issue: GovQualityIssue) => {
      try {
        await resolveIssue(issue.id, "");
        message.success(t("governanceQuality.resolveDone"));
        await load();
      } catch {
        // 错误已由拦截器 toast。
      }
    },
    [load, message, t],
  );

  const handleRecheck = useCallback(
    async (issue: GovQualityIssue) => {
      try {
        const updated = await recheckIssue(issue.id);
        message.success(
          updated.status === "CLOSED"
            ? t("governanceQuality.recheckClosed")
            : t("governanceQuality.recheckStillHit"),
        );
        await load();
      } catch {
        // 错误已由拦截器 toast。
      }
    },
    [load, message, t],
  );

  const handleShowEvents = useCallback(
    async (issue: GovQualityIssue) => {
      try {
        setEvents(await listIssueEvents(issue.id));
      } catch {
        setEvents([]);
      }
    },
    [],
  );

  /** 打开问题详情（后端只对**可见**问题返回数据；404 只给通用文案，不泄露存在性）。 */
  const openIssueDetail = useCallback(
    async (issueId: number) => {
      lastDetailIssueIdRef.current = issueId;
      const seq = ++detailSeq.current;
      setDetailOpen(true);
      setDetailIssue(null);
      setDetailError(null);
      setDetailLoading(true);
      try {
        const detail = await getIssue(issueId);
        if (!mountedRef.current || seq !== detailSeq.current) return;
        setDetailIssue(detail ?? null);
      } catch (err) {
        if (!mountedRef.current || seq !== detailSeq.current) return;
        setDetailIssue(null);
        if (statusOf(err) === 401 || statusOf(err) === 403) {
          setDetailError(t("governanceQuality.detailForbidden"));
        } else {
          setDetailError(t("governanceQuality.detailLoadFailed"));
        }
      } finally {
        if (mountedRef.current && seq === detailSeq.current) setDetailLoading(false);
      }
    },
    [t],
  );

  const closeIssueDetail = useCallback(() => {
    detailSeq.current += 1;
    setDetailOpen(false);
    setDetailIssue(null);
    setDetailError(null);
    setDetailLoading(false);
  }, []);

  const retryIssueDetail = useCallback(() => {
    const target = lastDetailIssueIdRef.current;
    if (target !== null) void openIssueDetail(target);
  }, [openIssueDetail]);

  // 回链带 issueId ⇒ 直接打开详情（切换记录 / 失效时清旧详情与在途响应）。
  useEffect(() => {
    if (backLinkIssueId === null) {
      if (previousBackLinkIssueRef.current !== null) {
        previousBackLinkIssueRef.current = null;
        closeIssueDetail();
      }
      return;
    }
    previousBackLinkIssueRef.current = backLinkIssueId;
    void openIssueDetail(backLinkIssueId);
  }, [backLinkIssueId, closeIssueDetail, openIssueDetail]);

  // 回链定位（objectKey / versionKey）变化 ⇒ 回到第 1 页。
  useEffect(() => {
    setIssuesPage(1);
  }, [issueQueryParams, setIssuesPage]);

  const categoryCards = useMemo(() => {
    const categories = summary?.categories ?? [];
    const states = summary?.categoryStates ?? {};
    return categories.map((item) => ({
      ...item,
      state: states[item.category]?.state,
      issueCount: states[item.category]?.issueCount,
      detail: states[item.category]?.detail,
    }));
  }, [summary]);

  const trendOption = useMemo<EChartsOption | null>(() => {
    if (!trend || trend.days.length === 0) return null;
    return {
      tooltip: { trigger: "axis" },
      legend: { data: [t("governanceQuality.trendOpened"), t("governanceQuality.trendClosed")] },
      xAxis: { type: "category", data: trend.days },
      yAxis: { type: "value", minInterval: 1 },
      series: [
        {
          name: t("governanceQuality.trendOpened"),
          type: "line",
          smooth: false,
          data: trend.opened,
        },
        {
          name: t("governanceQuality.trendClosed"),
          type: "line",
          smooth: false,
          data: trend.closed,
        },
      ],
    };
  }, [trend, t]);

  const issueColumns = useMemo(
    () =>
      buildIssueColumns(t, {
        isAdmin,
        onOpenDetail: (issueId) => void openIssueDetail(issueId),
        onNavigate: navigate,
        onShowEvents: (issue) => void handleShowEvents(issue),
        onAcknowledge: (issue) => void handleAcknowledge(issue),
        onResolve: (issue) => void handleResolve(issue),
        onRecheck: (issue) => void handleRecheck(issue),
      }),
    [
      handleAcknowledge,
      handleRecheck,
      handleResolve,
      handleShowEvents,
      isAdmin,
      navigate,
      openIssueDetail,
      t,
    ],
  );

  const batchColumns = useMemo(() => buildBatchColumns(t), [t]);
  const eventColumns = useMemo(() => buildEventColumns(t), [t]);

  const hasBackLinkFilter = Boolean(backLinkObjectKey || backLinkVersionKey);
  const backLinkActive = Boolean(
    backLinkRejected ||
      hasBackLinkFilter ||
      backLinkIssueId !== null ||
      backLinkCaseId,
  );
  const feedbackReturnPath = buildFeedbackReturnPath(backLinkCaseId);
  const backLinkMessage = backLinkRejected
    ? t("governanceQuality.backLinkInvalid")
    : hasBackLinkFilter
      ? issues.length === 0
        ? t("governanceQuality.backLinkNotFound")
        : `${t("governanceQuality.backLinkTitle")}：${backLinkObjectKey}${backLinkVersionKey ? ` · ${backLinkVersionKey}` : ""}`
      : isAdmin && backLinkCaseId
        ? t("governanceQuality.backLinkCase", { caseId: backLinkCaseId })
        : t("governanceQuality.backLinkTitle");

  if (loading && !summary) {
    return (
      <div data-testid="govq-loading">
        <Spin />
      </div>
    );
  }

  return (
    <div data-testid="govq-panel">
      <Space direction="vertical" size={16} style={{ width: "100%" }}>
        <Alert
          type="info"
          showIcon
          data-testid="govq-page-intro"
          message={t("ui02.notices.qualityScope")}
        />
        <Row gutter={[16, 16]} align="middle">
          <Col flex="auto">
            <Statistic
              title={t("governanceQuality.visibleIssueCount")}
              value={summary?.totalVisible ?? 0}
              // ⚠️ 只有**可见**口径 —— 页面不展示任何全量/隐藏计数。
              suffix={t("governanceQuality.visibleIssueCountSuffix")}
            />
          </Col>
          <Col>
            <Space>
              <HelpDrawer
                title={t("ui02.help.title", { page: t("pages.dataQuality") })}
                triggerAriaLabel={t("ui02.help.triggerLabel", {
                  page: t("pages.dataQuality"),
                })}
                triggerTestId="ui02-quality-help-trigger"
                drawerTestId="ui02-quality-help-content"
              >
                <Space direction="vertical" size={4} style={{ width: "100%" }}>
                  <Typography.Text strong>
                    {t("governanceQuality.pageIntro.title")}
                  </Typography.Text>
                  <Typography.Text>
                    {t("governanceQuality.pageIntro.body")}
                  </Typography.Text>
                </Space>
              </HelpDrawer>
              <Button
                icon={<ReloadOutlined />}
                onClick={() => void load()}
                loading={loading}
                title={t("governanceQuality.actionHint.refresh")}
              >
                {t("common.refresh")}
              </Button>
              {isAdmin ? (
                <Button
                  type="primary"
                  icon={<ScanOutlined />}
                  onClick={() => void handleScan()}
                  loading={scanning}
                  data-testid="govq-scan"
                  title={t("governanceQuality.actionHint.scan")}
                >
                  {t("governanceQuality.action.scan")}
                </Button>
              ) : null}
            </Space>
          </Col>
        </Row>

        {loadFailed ? (
          <Alert
            type="error"
            showIcon
            message={t("governanceQuality.loadFailed")}
            action={
              <Button size="small" onClick={() => void load()}>
                {t("common.refresh")}
              </Button>
            }
          />
        ) : null}

        {backLinkActive ? (
          <Alert
            type={backLinkRejected ? "warning" : "info"}
            showIcon
            data-testid={backLinkRejected ? "govq-backlink-invalid" : "govq-backlink-banner"}
            message={backLinkMessage}
            action={
              <Button
                size="small"
                data-testid="govq-backlink-clear"
                onClick={() => navigate(QUALITY_FALLBACK_PATH)}
              >
                {t("governanceQuality.backLinkClear")}
              </Button>
            }
            description={
              !backLinkRejected && isAdmin && backLinkCaseId && feedbackReturnPath ? (
                <Space wrap>
                  <span>{t("governanceQuality.backLinkCase", { caseId: backLinkCaseId })}</span>
                  <Button
                    size="small"
                    data-testid="govq-backlink-open-feedback"
                    title={t("governanceQuality.actionHint.openFeedback")}
                    onClick={() => navigate(feedbackReturnPath)}
                  >
                    {t("governanceQuality.detail.openFeedback")}
                  </Button>
                </Space>
              ) : null
            }
          />
        ) : null}

        <Card size="small" title={t("governanceQuality.categoryStatesTitle")}>
          {categoryCards.length === 0 ? (
            <Empty description={t("governanceQuality.neverScanned")} />
          ) : (
            <Row gutter={[12, 12]}>
              {categoryCards.map((item) => (
                <Col xs={24} sm={12} md={8} lg={6} key={item.category}>
                  <CategoryStateCard
                    category={item.category}
                    title={item.title}
                    state={item.state}
                    issueCount={item.issueCount}
                    detail={item.detail}
                  />
                </Col>
              ))}
            </Row>
          )}
        </Card>

        <Tabs
          items={[
            {
              key: "issues",
              label: t("governanceQuality.tab.issues"),
              children: (
                <Table
                  rowKey="id"
                  size="small"
                  columns={issueColumns}
                  dataSource={issues}
                  loading={loading}
                  pagination={issuesPagination}
                  locale={{
                    emptyText: <Empty description={t("governanceQuality.noIssue")} />,
                  }}
                />
              ),
            },
            ...(isAdmin
              ? [
                  {
                    key: "batches",
                    label: t("governanceQuality.tab.batches"),
                    children: (
                      <Table
                        rowKey="batchNo"
                        size="small"
                        columns={batchColumns}
                        dataSource={batches}
                        pagination={batchesPagination.pagination}
                      />
                    ),
                  },
                ]
              : []),
            {
              key: "trend",
              label: t("governanceQuality.tab.trend"),
              children: trendOption ? (
                <EChart option={trendOption} height={280} testId="govq-trend" />
              ) : (
                <Empty description={t("governanceQuality.noTrend")} />
              ),
            },
            {
              key: "events",
              label: t("governanceQuality.tab.events"),
              children: (
                <Table
                  rowKey="id"
                  size="small"
                  columns={eventColumns}
                  dataSource={events}
                  pagination={eventsPagination.pagination}
                  locale={{
                    emptyText: <Empty description={t("governanceQuality.noEvent")} />,
                  }}
                />
              ),
            },
          ]}
        />
      </Space>
      <GovernanceQualityIssueDetail
        open={detailOpen}
        issue={detailIssue}
        loading={detailLoading}
        error={detailError}
        isAdmin={isAdmin}
        onClose={closeIssueDetail}
        onRetry={retryIssueDetail}
        onAcknowledge={(issue) => {
          void handleAcknowledge(issue).then(() => openIssueDetail(issue.id));
        }}
        onResolve={(issue) => {
          void handleResolve(issue).then(() => openIssueDetail(issue.id));
        }}
        onRecheck={(issue) => {
          void handleRecheck(issue).then(() => openIssueDetail(issue.id));
        }}
        onNavigate={(path) => navigate(path)}
      />
    </div>
  );
}
