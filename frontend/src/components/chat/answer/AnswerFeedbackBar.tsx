/** 回答卡片的反馈入口（CHAT-01 · V1.5.1 A 线）。
 *
 * 契约要点：
 * - 反馈**必须关联一次执行**（`executionId`）⇒ 没有执行号时**不显示入口**
 *   （闲聊 / 零执行意图的轮次没有号，反馈挂不上去）；
 * - 提交走 `api/answerFeedback.ts`（后端落库）⇒ 消费方是 OPS-01；
 * - 失败要**说清楚**（不静默吞），成功也要回显（让用户知道挂到了哪次执行）。
 */

import { useState } from "react";
import { Button, Input, Select, Space, Tag, Typography } from "antd";
import { useTranslation } from "../../../i18n";
import {
  submitAnswerFeedback,
  type AnswerFeedbackReasonCode,
  type AnswerFeedbackRating,
} from "../../../api/answerFeedback";

const { Text } = Typography;

export interface AnswerFeedbackBarProps {
  /** 执行号（没有 ⇒ 不渲染入口）。 */
  executionId: string | null;
  sessionId?: string | null;
  messageId?: number | null;
  /** 提交成功回调（供上层刷新运营视图）。 */
  onSubmitted?: (executionId: string) => void;
}

const REASON_OPTIONS: AnswerFeedbackReasonCode[] = [
  "WRONG_METRIC",
  "MISSING_EVIDENCE",
  "SCOPE_MISMATCH",
  "STALE_RESULT",
  "OTHER",
];

export function AnswerFeedbackBar({
  executionId,
  sessionId,
  messageId,
  onSubmitted,
}: AnswerFeedbackBarProps) {
  const { t } = useTranslation();
  const [rating, setRating] = useState<AnswerFeedbackRating | null>(null);
  const [reason, setReason] = useState<AnswerFeedbackReasonCode | undefined>(undefined);
  const [comment, setComment] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!executionId) {
    return (
      <Text type="secondary" style={{ fontSize: 12 }} data-testid="answer-feedback-absent">
        {t("answerCard.feedback.noExecution")}
      </Text>
    );
  }

  const handleSubmit = async (): Promise<void> => {
    if (!rating) return;
    setSubmitting(true);
    setError(null);
    try {
      await submitAnswerFeedback({
        executionId,
        sessionId: sessionId ?? undefined,
        messageId: messageId ?? undefined,
        rating,
        reasonCode: reason ?? undefined,
        comment: comment.trim() || undefined,
      });
      setDone(true);
      onSubmitted?.(executionId);
    } catch {
      setError(t("answerCard.feedback.failed"));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div data-testid="answer-feedback">
      <Space direction="vertical" size={4} style={{ width: "100%" }}>
        <Space size={8} wrap>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {t("answerCard.feedback.title")}
          </Text>
          <Button
            size="small"
            type={rating === "up" ? "primary" : "default"}
            data-testid="answer-feedback-up"
            onClick={() => setRating("up")}
          >
            {t("answerCard.feedback.up")}
          </Button>
          <Button
            size="small"
            danger={rating === "down"}
            type={rating === "down" ? "primary" : "default"}
            data-testid="answer-feedback-down"
            onClick={() => setRating("down")}
          >
            {t("answerCard.feedback.down")}
          </Button>
          <Tag data-testid="answer-feedback-execution">{executionId}</Tag>
        </Space>
        {rating ? (
          <Space direction="vertical" size={4} style={{ width: "100%" }}>
            <Select
              size="small"
              allowClear
              placeholder={t("answerCard.feedback.reason")}
              style={{ minWidth: 200 }}
              value={reason}
              data-testid="answer-feedback-reason"
              onChange={(value) => setReason(value as AnswerFeedbackReasonCode | undefined)}
              options={REASON_OPTIONS.map((code) => ({
                value: code,
                label: t(`answerCard.feedback.reasons.${code}`),
              }))}
            />
            <Input.TextArea
              size="small"
              rows={2}
              maxLength={1000}
              placeholder={t("answerCard.feedback.comment")}
              data-testid="answer-feedback-comment"
              value={comment}
              onChange={(event) => setComment(event.target.value)}
            />
            <Button
              size="small"
              type="primary"
              loading={submitting}
              data-testid="answer-feedback-submit"
              onClick={() => void handleSubmit()}
            >
              {t("answerCard.feedback.submit")}
            </Button>
          </Space>
        ) : null}
        {done ? (
          <Text type="secondary" style={{ fontSize: 12 }} data-testid="answer-feedback-done">
            {t("answerCard.feedback.submitted")}
          </Text>
        ) : null}
        {error ? (
          <Text type="danger" style={{ fontSize: 12 }} data-testid="answer-feedback-error">
            {error}
          </Text>
        ) : null}
      </Space>
    </div>
  );
}
