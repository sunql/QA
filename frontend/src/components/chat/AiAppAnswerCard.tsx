/** APP-01 · APP-02 · 应用模式的**受权卡片**（L1 接线 · A3 映射 + A6 视图）。
 *
 * 职责边界：
 * - **只呈现**服务端 RunRead 里的东西（指标 / 范围 / 证据 / 行集）；
 *   卡片**不重算**总量、不由当前页行数推算（与通用 `MessageItem` 同口径）；
 * - 输入 = `AiAppMessageView.applicationRun`（RunRead 原样透传）与
 *   `analysisTarget`（`chat02-target/v1`）；
 * - 缺目标 ⇒ 给**显式原因**（`drilldownUnavailableReason`），**不猜默认对象**；
 * - 收藏 / 报告 / 反馈三个入口都在 `AnswerCard` 内 ⇒ 同一运行关联
 *   （`runId` 用于下钻与收藏/报告，`executionId` 用于反馈）。
 */

import { AnswerCard } from "./answer/AnswerCard";
import type { AiAppMessageView } from "../../utils/aiAppRuntime";
import { answerCardFromApplicationRun } from "../../utils/answerRunCard";
import { analysisTargetFromChatMessage } from "../../utils/analysisTarget";

export interface AiAppAnswerCardProps {
  message: AiAppMessageView;
}

export function AiAppAnswerCard({ message }: AiAppAnswerCardProps) {
  // 没有 RunRead ⇒ 不套空卡（保持纯文本可读）。
  const card = answerCardFromApplicationRun(
    message.applicationRun ?? null,
    message.executionId ?? null,
  );
  const target = analysisTargetFromChatMessage({
    analysisTarget: message.analysisTarget ?? null,
    applicationRun: message.applicationRun ?? null,
    executionId: message.executionId ?? null,
    question: message.question ?? null,
  });
  if (!card) return null;
  return (
    <AnswerCard
      card={card}
      drilldownTarget={target.target}
      drilldownUnavailableReason={target.unavailableReason}
      sessionId={message.sessionId ?? null}
    />
  );
}

export default AiAppAnswerCard;
