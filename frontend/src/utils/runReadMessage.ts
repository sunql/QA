/**
 * R2 · 真实运行（RunRead）⇒ 聊天消息字段映射（V1.5.2 A3 / 承接 A2 CHAT-01）。
 *
 * 供 APP-02（A6）在应用模式把 `POST /ai-applications/{appKey}/query` 返回的
 * RunRead 交给既有 `MessageItem` 渲染时使用：
 *
 * ```
 * messagePatchFromRunRead(runRead) -> {
 *   applicationRun,      // 交给 answerCardFromApplicationRun 映射卡片 + 获准引用（证据）
 *   executionId,         // 反馈 / 统一追踪键
 *   analysisTarget,      // chat02-target/v1（含 runId / question；缺目标给 unavailableReason）
 * }
 * ```
 *
 * 铁律：
 * - **只映射**服务端字段（`run.result.runContract` / `result.citations`），不解析文本
 *   数字、不自行拼查询（下钻请求带 `runId`，由服务端按当前主体重新鉴权并重建快照）；
 * - 运行未成功 / 缺契约 / 结果缺范围 ⇒ `analysisTarget=null` + 显式 `unavailableReason`，
 *   原回答仍可读（不渲染空壳面板）；
 * - 无运行号且无执行号 ⇒ 不是 RunRead，返回 `null`。
 */

import { ANALYSIS_TARGET_PROTOCOL, analysisTargetFromChatMessage } from "./analysisTarget";
import type { AnalysisTargetPayload } from "../types/chat";

export interface RunReadMessageFields {
  /** 原样透传的 RunRead（A2 卡片映射消费 result/citations）。 */
  applicationRun: Record<string, unknown>;
  executionId: string | null;
  /** `chat02-target/v1` 目标；不可下钻时为 null（配 unavailableReason）。 */
  analysisTarget: AnalysisTargetPayload | null;
  unavailableReason: string | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asNonEmptyString(value: unknown): string | null {
  return typeof value === "string" && value.trim().length > 0 ? value : null;
}

/** RunRead ⇒ `Partial<ChatMessage>` 字段（含 `analysisTarget`；不触碰通用问答）。 */
export function messagePatchFromRunRead(run: unknown): RunReadMessageFields | null {
  if (!isRecord(run)) return null;
  const runId = asNonEmptyString(run.runId);
  const executionId =
    asNonEmptyString(run.executionId) ?? asNonEmptyString(run.execution_id);
  if (!runId && !executionId) return null;

  // 触发本次运行的问题原文（下钻 / 收藏 / 报告回显用；缺省不影响目标建立）。
  const question = asNonEmptyString(run.question);
  const resolved = analysisTargetFromChatMessage({
    applicationRun: run,
    executionId,
    question,
  });
  let unavailableReason = resolved.unavailableReason;
  let analysisTarget: AnalysisTargetPayload | null = null;
  if (resolved.target) {
    analysisTarget = {
      protocolVersion: resolved.protocolVersion || ANALYSIS_TARGET_PROTOCOL,
      source: resolved.source ?? "APPLICATION_RUN_DERIVED",
      objectCode: resolved.target.objectCode ?? null,
      metricCode: resolved.target.metricCode ?? null,
      runId: resolved.target.runId ?? runId,
      executionId: resolved.target.executionId ?? executionId,
      question: resolved.target.question ?? question,
      filters: resolved.target.filters
        ? ({ ...resolved.target.filters } as unknown as Record<string, unknown>)
        : null,
    };
  } else {
    if (!unavailableReason) {
      unavailableReason = isRecord(run.result)
        ? "LEGACY_RUN_MISSING_CONTRACT"
        : "RUN_RESULT_MISSING";
    }
    analysisTarget = {
      protocolVersion: ANALYSIS_TARGET_PROTOCOL,
      source: "APPLICATION_RUN_DERIVED",
      objectCode: null,
      metricCode: null,
      runId,
      executionId,
      question,
      unavailableReason,
    };
  }
  return { applicationRun: run, executionId, analysisTarget, unavailableReason };
}
