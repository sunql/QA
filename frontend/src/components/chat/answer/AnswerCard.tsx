/** 回答卡片（CHAT-01 · V1.5.1 A 线）——分区呈现的容器。
 *
 * 分区顺序（CHAT-01 §建设顺序 ①）：**结论 → 指标 → 数据时点 / 筛选范围 → 数据
 * （图 / 表）→ 证据 → 反馈**。
 *
 * 铁律：
 * - **只呈现**：所有数字逐字来自服务端（`AnswerCardModel`）；卡片不重算总量、
 *   不由当前页行数推算、不补零；
 * - **状态分离**：空结果 / 口径不可用 / 加载中 / 超时 / 失权 / 中断各有各的呈现，
 *   「查不到」不等于「查不动」，中断不得呈现为最终成功；
 * - **撤权不泄露**：证据只展示标识，正文需重新鉴权后才出现（见 AnswerEvidencePanel）。
 */

import { Alert, Card, Divider, Space, Typography } from "antd";
import { useTranslation } from "../../../i18n";
import { AnswerMetrics } from "./AnswerMetrics";
import { AnswerScopeBar } from "./AnswerScopeBar";
import { AnswerDataView } from "./AnswerDataView";
import { AnswerEvidencePanel } from "./AnswerEvidencePanel";
import { AnswerFeedbackBar } from "./AnswerFeedbackBar";
import { AnswerStatusBanner } from "./AnswerStatusBanner";
import AnswerDrilldownPanel from "./AnswerDrilldownPanel";
import type { ChatDrilldownTarget } from "./AnswerDrilldownPanel";
import type { AnswerCardModel, AnswerEvidence } from "../../../types/answerCard";

const { Text } = Typography;

export interface AnswerCardProps {
  card: AnswerCardModel;
  /** 追问修改范围（由上层执行重新取数）。 */
  onFollowUp?: () => void;
  /** 重置范围（由上层执行重新取数）。 */
  onReset?: () => void;
  /** 排序意图（转发服务端）。 */
  onSortChange?: (field: string, order: "asc" | "desc") => void;
  /** 翻页意图（转发服务端）。 */
  onPageChange?: (page: number, pageSize: number) => void;
  /** 打开引用（重新鉴权）。 */
  onOpenEvidence?: (item: AnswerEvidence) => Promise<void | { content?: string | null }>;
  /** 反馈提交成功回调。 */
  onFeedbackSubmitted?: (executionId: string) => void;
  /** 会话 id（反馈关联用）。 */
  sessionId?: string | null;
  /** 消息 id（反馈关联用）。 */
  messageId?: number | null;
  /**
   * 明细下钻目标（CHAT-02）：业务对象 / 指标键 / 执行号 / 运行号。
   * **不给就不渲染**（没有目标就没有下钻入口，不做空壳按钮）。
   */
  drilldownTarget?: ChatDrilldownTarget | null;
  /**
   * CHAT-02 V1.5.2：缺目标时的可诊断原因（如 NO_METRIC_EVIDENCE /
   * LEGACY_MESSAGE_NO_EXECUTION / METRIC_NOT_MOUNTED）；null/缺省 = 不显示。
   */
  drilldownUnavailableReason?: string | null;
}

export function AnswerCard({
  card,
  onFollowUp,
  onReset,
  onSortChange,
  onPageChange,
  onOpenEvidence,
  onFeedbackSubmitted,
  sessionId,
  messageId,
  drilldownTarget,
  drilldownUnavailableReason,
}: AnswerCardProps) {
  const { t } = useTranslation();

  // 分区按「服务端有没有给」出现：没有就不占位（不显示一堆「—」）。
  const hasScopeContent =
    Boolean(card.asOfDate) ||
    card.scope.organizationCodes.length > 0 ||
    card.scope.supplierKeys.length > 0 ||
    Boolean(card.scope.period) ||
    Boolean(card.scope.siteCode) ||
    Boolean(card.scope.unit) ||
    (card.scope.conditions?.length ?? 0) > 0;
  const hasDataContent = card.chartType !== null || card.rows.length > 0;

  const status = (() => {
    if (card.state === "UNAVAILABLE") {
      return <AnswerStatusBanner kind="unavailable" detail={card.detail ?? card.reason} />;
    }
    if (card.state === "EMPTY") {
      return <AnswerStatusBanner kind="empty" detail={card.detail} />;
    }
    return null;
  })();

  return (
    <Card
      size="small"
      data-testid="answer-card"
      title={t("answerCard.title")}
      style={{ marginTop: 8 }}
      styles={{ body: { padding: 12 } }}
    >
      <Space direction="vertical" size={10} style={{ width: "100%" }}>
        {status}
        {card.degraded ? (
          <Alert
            type="warning"
            showIcon
            data-testid="answer-degraded"
            message={t("answerCard.degraded.title")}
            description={t("answerCard.degraded.description", {
              reasons:
                card.degradationReasons.length > 0
                  ? card.degradationReasons.join(", ")
                  : t("answerCard.degraded.unknown"),
            })}
          />
        ) : null}
        {card.conclusion ? (
          <div data-testid="answer-conclusion">
            <Text strong>{t("answerCard.sections.conclusion")}：</Text>
            <Text>{card.conclusion}</Text>
          </div>
        ) : null}
        {card.metrics.length > 0 ? (
          <div>
            <Text strong>{t("answerCard.sections.metrics")}</Text>
            <AnswerMetrics metrics={card.metrics} />
          </div>
        ) : null}
        {hasScopeContent ? (
        <div>
          <Text strong>{t("answerCard.sections.scope")}</Text>
          <AnswerScopeBar
            scope={card.scope}
            asOfDate={card.asOfDate}
            canFollowUp={Boolean(onFollowUp)}
            canReset={Boolean(onReset)}
            onFollowUp={onFollowUp}
            onReset={onReset}
          />
        </div>
        ) : null}
        {card.state === "READY" && hasDataContent ? (
          <div>
            <Text strong>{t("answerCard.sections.data")}</Text>
            <AnswerDataView
              card={card}
              onSortChange={onSortChange}
              onPageChange={onPageChange}
            />
          </div>
        ) : null}
        <div>
          <Text strong>{t("answerCard.sections.evidence")}</Text>
          <AnswerEvidencePanel
            evidence={card.evidence}
            evidenceState={card.evidenceState}
            onOpen={onOpenEvidence}
          />
        </div>
        {drilldownTarget ? (
          <div>
            <Text strong>{t("chatAnalysis.title")}</Text>
            <AnswerDrilldownPanel target={drilldownTarget} />
          </div>
        ) : drilldownUnavailableReason ? (
          <div data-testid="chat-analysis-target-unavailable">
            <Text strong>{t("chatAnalysis.title")}</Text>
            <Text type="secondary" style={{ display: "block", fontSize: 12 }}>
              {t("chatAnalysis.targetUnavailable", { reason: drilldownUnavailableReason })}
            </Text>
          </div>
        ) : null}
        <Divider style={{ margin: "4px 0" }} />
        <AnswerFeedbackBar
          executionId={card.executionId}
          sessionId={sessionId}
          messageId={messageId}
          onSubmitted={onFeedbackSubmitted}
        />
      </Space>
    </Card>
  );
}

export default AnswerCard;
