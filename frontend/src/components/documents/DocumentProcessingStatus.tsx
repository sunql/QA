/**
 * 文档处理状态（批 0 异步上传）：列表行里的状态标签 + 失败重试按钮。
 *
 * 重试按钮（POST /documents/{id}/jobs，**admin-only**）由调用方决定是否传入
 * `onRetry` —— 非 admin 不传 ⇒ 只展示失败摘要，不给点不动的按钮。
 */

import { Button, Space, Tag } from "antd";
import type { ProcessingOutcome } from "./useDocumentProcessingPolling";

/** 处理阶段（后端 PARSE / INDEX）的中文标签。 */
const STAGE_LABEL: Record<string, string> = {
  PARSE: "解析",
  INDEX: "索引",
};

export interface DocumentProcessingStatusProps {
  /** 该行的处理状态；undefined = 尚未拉到结果。 */
  outcome: ProcessingOutcome | undefined;
  /** 重试回调（admin 才有）；不传 = 不渲染重试按钮。 */
  onRetry?: () => void;
  /** 重试请求在飞。 */
  retrying?: boolean;
}

export function DocumentProcessingStatus({
  outcome,
  onRetry,
  retrying = false,
}: DocumentProcessingStatusProps) {
  if (!outcome || outcome.kind === "none") {
    return <span style={{ color: "#888" }}>—</span>;
  }

  if (outcome.kind === "running") {
    // 批 1：有版本号就展示「vN 处理中」，让用户明确知道哪一版在跑；
    // 旧文档（无版本行）回落到阶段标签。
    const label =
      outcome.versionNo != null
        ? `v${outcome.versionNo} 处理中`
        : `${STAGE_LABEL[outcome.stage] ?? outcome.stage} · 处理中`;
    return <Tag color="processing">{label}</Tag>;
  }

  if (outcome.kind === "succeeded") {
    const stage = STAGE_LABEL[outcome.stage] ?? outcome.stage;
    return <Tag color="success">{stage} · 已完成</Tag>;
  }

  // 诊断字段仅 admin 可见：非 admin 拿到的 errorCode/errorMessage 都是 null，
  // 此时说「未知错误」既没用又让人困惑 ⇒ 引导用户找管理员（admin 有诊断就照常显示）。
  const summary = outcome.errorMessage ?? outcome.errorCode ?? "处理失败，请联系管理员";
  return (
    <Space size={4} wrap>
      <Tag color="error">处理失败</Tag>
      <span style={{ color: "#888" }}>{summary}</span>
      {onRetry && (
        <Button size="small" loading={retrying} onClick={onRetry}>
          重试
        </Button>
      )}
    </Space>
  );
}

export default DocumentProcessingStatus;
