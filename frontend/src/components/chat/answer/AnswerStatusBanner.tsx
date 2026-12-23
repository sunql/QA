/** 回答卡片的状态横幅（CHAT-01 · V1.5.1 A 线）。
 *
 * 六种状态**互斥**、各有各的话术（CHAT-01 §建设顺序 ④）：
 * 空结果 / 加载中 / 超时 / 失权 / 中断 / 口径不可用。
 *
 * ⚠️ **「查不到」与「查不动」必须分开**：EMPTY（范围内无行）与 UNAVAILABLE
 * （口径不可用：缺键 / 数据源不可用 / 语义版本不可用）不是同一件事；把后者
 * 显示成「没有数据」会把故障说成事实。
 *
 * ⚠️ **中断不显示最终成功**：流式中断的轮次不得呈现为「已完成」。
 */

import { Alert, Spin } from "antd";
import { useTranslation } from "../../../i18n";

export type AnswerStatusKind =
  | "empty"
  | "loading"
  | "timeout"
  | "forbidden"
  | "interrupted"
  | "unavailable";

export interface AnswerStatusBannerProps {
  kind: AnswerStatusKind;
  /** 补充说明（服务端给的 detail / reason）。 */
  detail?: string | null;
}

const ALERT_TYPE: Record<AnswerStatusKind, "info" | "warning" | "error"> = {
  empty: "info",
  loading: "info",
  timeout: "warning",
  forbidden: "warning",
  interrupted: "warning",
  unavailable: "error",
};

export function AnswerStatusBanner({ kind, detail }: AnswerStatusBannerProps) {
  const { t } = useTranslation();
  if (kind === "loading") {
    return (
      <div data-testid="answer-status-loading" role="status">
        <Spin size="small" />
        <span style={{ marginInlineStart: 8 }}>{t("answerCard.status.loading")}</span>
      </div>
    );
  }
  return (
    <Alert
      data-testid={`answer-status-${kind}`}
      type={ALERT_TYPE[kind]}
      showIcon
      message={t(`answerCard.status.${kind}`)}
      description={detail ? t(`answerCard.status.${kind}Detail`, { detail }) : undefined}
    />
  );
}
