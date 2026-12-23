/** 回答反馈客户端（CHAT-01 · V1.5.1 A 线）。
 *
 * 后端（`app/api/v1/answer_feedback.py`，前缀 `/api/v1/answer-feedback`）：
 * - `POST /answer-feedback`  提交一条反馈（**必须带 executionId**）
 *
 * 契约要点：
 * - 反馈必须挂在**某一次执行**上 ⇒ 没有执行号的轮次前端不显示入口；
 * - 身份服务端派生 ⇒ 请求体里没有 actor 字段（后端 `extra="forbid"` ⇒ 自报即 422）；
 * - 只增不改 ⇒ 没有 update / delete 端点。
 *
 * 反馈数据的消费方是 OPS-01（D 线）；本包只负责「入口 + 关联执行号」。
 */

import { httpClient } from "./client";

const BASE = "/answer-feedback";

/** 评分（白名单，与后端 CHECK 一致）。 */
export type AnswerFeedbackRating = "up" | "down";

/** 结构化原因码（白名单，与后端 CHECK 一致）。 */
export type AnswerFeedbackReasonCode =
  | "WRONG_METRIC"
  | "MISSING_EVIDENCE"
  | "SCOPE_MISMATCH"
  | "STALE_RESULT"
  | "OTHER";

export interface AnswerFeedbackPayload {
  executionId: string;
  sessionId?: string | null;
  messageId?: number | null;
  rating: AnswerFeedbackRating;
  reasonCode?: AnswerFeedbackReasonCode | null;
  comment?: string | null;
}

export interface AnswerFeedbackResult {
  id: number;
  executionId: string;
  rating: AnswerFeedbackRating;
  reasonCode: AnswerFeedbackReasonCode | null;
  createdAt: string;
}

/** 提交一条反馈（服务端落库并回显执行号）。 */
export async function submitAnswerFeedback(
  payload: AnswerFeedbackPayload,
): Promise<AnswerFeedbackResult> {
  const res = await httpClient.post<AnswerFeedbackResult>(BASE, {
    executionId: payload.executionId,
    sessionId: payload.sessionId ?? undefined,
    messageId: payload.messageId ?? undefined,
    rating: payload.rating,
    reasonCode: payload.reasonCode ?? undefined,
    comment: payload.comment ?? undefined,
  });
  return res.data;
}
