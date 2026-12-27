/**
 * GOV-01 · V1.5.2 —— 质量问题**详情抽屉**。
 *
 * 展示 B4 主责要求的问题详情（后端 `GET /issues/{issueId}` 只给**可见**问题）：
 * - 获准的**原运行**（executionId / runId / 应用与版本 / 会话；无则明示「未关联」）；
 * - 对象**版本**、**责任人**（部门 / 责任人）、**原因**（规则标题 + 处置建议 + 标识级证据）；
 * - **复检结果**（`NOT_HIT` / `STILL_HIT` / `NOT_RUN` / `ERROR` 如实显示，未知不当通过）；
 * - **反馈回链**（仅 admin 可见）：反馈案件号、关联强度（经确认 / 可能相关）。
 *
 * ⚠️ 管理员专属操作只在 `isAdmin` 时渲染；普通用户看不到任何 admin 链接或按钮。
 */

import { Alert, Button, Descriptions, Drawer, Space, Tag, Typography } from "antd";
import { useTranslation } from "../../i18n";
import type {
  GovFeedbackLink,
  GovQualityIssue,
  GovRecheckResult,
  GovSourceRun,
} from "../../types/governanceQuality";
import {
  FEEDBACK_PATH,
  buildFeedbackReturnPath,
  isConfirmedFeedbackLink,
} from "../../utils/governanceQualityLink";

/** 后端给的是 ISO-8601 UTC ⇒ 只做展示裁剪，不引入时区换算。 */
export function formatQualityTimestamp(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replace("T", " ").replace("Z", "").slice(0, 19);
}

type Translate = (key: string) => string;

/** 枚举/状态码 → 中文（未知值回退原值，不显示 undefined）。 */
export function qualityEnumLabel(
  t: Translate,
  group: "issueStatus" | "feedbackState" | "severity" | "scanStatus" | "eventType",
  value: string,
): string {
  const key = `governanceQuality.${group}.${value}`;
  const translated = t(key);
  return translated === key ? value : translated;
}

/** 问题 → 反馈案件「关联强度」中文标签（POSSIBLE / 未过 versionMatch 不得称已确认）。 */
export function feedbackRelationLabel(t: Translate, link: GovFeedbackLink): string {
  if (isConfirmedFeedbackLink(link)) {
    return t("governanceQuality.detail.relationConfirmed");
  }
  if (link.relation === "CONFIRMED") {
    return t("governanceQuality.detail.relationConfirmedVersionMismatch");
  }
  if (link.versionMatch) {
    return t("governanceQuality.detail.relationPossible");
  }
  return t("governanceQuality.detail.relationPossibleVersionMismatch");
}

interface GovernanceQualityIssueDetailProps {
  open: boolean;
  issue: GovQualityIssue | null;
  loading: boolean;
  error: string | null;
  isAdmin: boolean;
  onClose: () => void;
  onRetry?: () => void;
  onAcknowledge?: (issue: GovQualityIssue) => void;
  onResolve?: (issue: GovQualityIssue) => void;
  onRecheck?: (issue: GovQualityIssue) => void;
  onNavigate?: (path: string) => void;
}

function SourceRunBlock({ run }: { run: GovSourceRun | null | undefined }) {
  const { t } = useTranslation();
  if (!run) {
    return <Typography.Text type="secondary">{t("governanceQuality.detail.sourceRunNone")}</Typography.Text>;
  }
  return (
    <Space direction="vertical" size={0}>
      <span>
        {t("governanceQuality.detail.executionId")}：{run.executionId}
      </span>
      <span>
        {t("governanceQuality.detail.runId")}：{run.runId ?? "—"}
      </span>
      <span>
        {t("governanceQuality.detail.appKey")}：{run.appKey ?? "—"} ·
        {t("governanceQuality.detail.appVersionNo")}：{run.versionNo ?? "—"}
      </span>
      <span>
        {t("governanceQuality.detail.sessionId")}：{run.sessionId ?? "—"}
      </span>
    </Space>
  );
}

function RecheckBlock({ recheck }: { recheck: GovRecheckResult | null | undefined }) {
  const { t } = useTranslation();
  if (!recheck) {
    return <Typography.Text type="secondary">{t("governanceQuality.detail.recheckNone")}</Typography.Text>;
  }
  const outcomeKey = `governanceQuality.detail.outcome.${recheck.outcome}`;
  const translated = t(outcomeKey);
  const outcomeLabel = translated === outcomeKey ? recheck.outcome : translated;
  return (
    <Space direction="vertical" size={0}>
      <Tag data-testid="govq-detail-recheck-outcome">{outcomeLabel}</Tag>
      <span>
        {t("governanceQuality.detail.recheckTime")}：{formatQualityTimestamp(recheck.checkedAt)}
      </span>
      <span>
        {t("governanceQuality.detail.recheckActor")}：{recheck.actor ?? "—"} ·
        {t("governanceQuality.detail.recheckBatch")}：{recheck.batchNo ?? "—"}
      </span>
    </Space>
  );
}

function FeedbackLinksBlock({
  links,
  isAdmin,
  onNavigate,
}: {
  links: GovFeedbackLink[];
  isAdmin: boolean;
  onNavigate?: (path: string) => void;
}) {
  const { t } = useTranslation();
  if (!isAdmin) return <Typography.Text type="secondary">—</Typography.Text>;
  if (links.length === 0) {
    return <Typography.Text type="secondary">{t("governanceQuality.detail.feedbackNone")}</Typography.Text>;
  }
  return (
    <Space direction="vertical" size={4}>
      {links.map((link) => {
        const confirmed = isConfirmedFeedbackLink(link);
        const relationLabel = feedbackRelationLabel(t, link);
        const returnPath = buildFeedbackReturnPath(link.caseId) ?? FEEDBACK_PATH;
        return (
          <Space key={link.caseId} wrap size={4} data-testid={`govq-detail-feedback-${link.caseId}`}>
            <Tag>{`${t("governanceQuality.detail.feedbackCase")} #${link.caseId}`}</Tag>
            <Tag
              color={confirmed ? "green" : link.relation === "CONFIRMED" ? "orange" : "default"}
              data-testid={`govq-detail-relation-${link.caseId}`}
            >
              {relationLabel}
            </Tag>
            <Tag
              color={link.versionMatch ? "blue" : "orange"}
              data-testid={`govq-detail-version-match-${link.caseId}`}
            >
              {link.versionMatch
                ? t("governanceQuality.detail.versionMatch")
                : t("governanceQuality.detail.versionMismatch")}
            </Tag>
            <Tag color="default">
              {qualityEnumLabel(t, "feedbackState", link.state)}
            </Tag>
            {onNavigate ? (
              <Button
                size="small"
                data-testid={`govq-detail-open-feedback-${link.caseId}`}
                title={t("governanceQuality.actionHint.openFeedback")}
                onClick={() => onNavigate(returnPath)}
              >
                {t("governanceQuality.detail.openFeedback")}
              </Button>
            ) : null}
          </Space>
        );
      })}
    </Space>
  );
}

export default function GovernanceQualityIssueDetail({
  open,
  issue,
  loading,
  error,
  isAdmin,
  onClose,
  onRetry,
  onAcknowledge,
  onResolve,
  onRecheck,
  onNavigate,
}: GovernanceQualityIssueDetailProps) {
  const { t } = useTranslation();
  return (
    <Drawer
      open={open}
      width={640}
      onClose={onClose}
      title={t("governanceQuality.detailTitle")}
      destroyOnClose
    >
      {error ? (
        <Alert
          type="error"
          showIcon
          message={error}
          data-testid="govq-detail-error"
          action={
            onRetry ? (
              <Button size="small" onClick={onRetry} data-testid="govq-detail-retry">
                {t("common.retry")}
              </Button>
            ) : undefined
          }
        />
      ) : null}
      {issue ? (
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <Descriptions size="small" column={1} bordered>
            <Descriptions.Item label={t("governanceQuality.detail.object")}>
              {issue.objectKey}
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.version")}>
              {issue.versionKey}
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.rule")}>
              {issue.ruleKey}
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.category")}>
              {issue.categoryTitle || issue.category}
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.severity")}>
              <Tag>{qualityEnumLabel(t, "severity", issue.severity)}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.status")}>
              <Tag>{qualityEnumLabel(t, "issueStatus", issue.status)}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.owner")}>
              {issue.owner ?? t("governanceQuality.unassigned")}
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.responsibleUser")}>
              {issue.responsibleUser ?? t("governanceQuality.unassigned")}
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.reason")}>
              <Space direction="vertical" size={0}>
                <span>{issue.title}</span>
                {issue.remediation ? (
                  <Typography.Text type="secondary">{issue.remediation}</Typography.Text>
                ) : null}
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.evidence")}>
              <Typography.Text code>
                {issue.evidence ? JSON.stringify(issue.evidence) : "—"}
              </Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.sourceRun")}>
              <Space direction="vertical" size={4}>
                <SourceRunBlock run={issue.sourceRun} />
                {isAdmin && issue.sourceRun && onNavigate ? (
                  <Button
                    size="small"
                    data-testid="govq-detail-open-run"
                    title={t("governanceQuality.actionHint.openRun")}
                    onClick={() => onNavigate("/ops-dashboard")}
                  >
                    {t("governanceQuality.detail.openRun")}
                  </Button>
                ) : null}
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.recheck")}>
              <RecheckBlock recheck={issue.lastRecheck} />
            </Descriptions.Item>
            <Descriptions.Item label={t("governanceQuality.detail.feedbackLinks")}>
              <FeedbackLinksBlock
                links={issue.feedbackLinks ?? []}
                isAdmin={isAdmin}
                onNavigate={onNavigate}
              />
            </Descriptions.Item>
          </Descriptions>
          {isAdmin ? (
            <Space wrap>
              <Button
                size="small"
                data-testid="govq-detail-acknowledge"
                title={t("governanceQuality.actionHint.acknowledge")}
                onClick={() => onAcknowledge?.(issue)}
              >
                {t("governanceQuality.action.acknowledge")}
              </Button>
              <Button
                size="small"
                data-testid="govq-detail-resolve"
                title={t("governanceQuality.actionHint.resolve")}
                onClick={() => onResolve?.(issue)}
              >
                {t("governanceQuality.action.resolve")}
              </Button>
              <Button
                size="small"
                loading={loading}
                data-testid="govq-detail-recheck"
                title={t("governanceQuality.actionHint.recheck")}
                onClick={() => onRecheck?.(issue)}
              >
                {t("governanceQuality.action.recheck")}
              </Button>
            </Space>
          ) : null}
        </Space>
      ) : null}
    </Drawer>
  );
}
