/** APP-02 · 应用模式运行结果映射与错误分类（纯函数，便于单测）。
 *
 * 边界：
 * - 只映射服务端 `RunRead` 的**可展示内容**（answer 文本 / 明确状态），
 *   不自行计算数字、不制造可点击的下钻目标（统一映射由 A3 接管）；
 * - **受权卡片**（指标 / 证据 / 明细下钻 / 收藏 / 报告 / 反馈）由消费端从
 *   `applicationRun`（RunRead 原样透传）派生 ⇒ 数字**逐字来自服务端**，
 *   前端不重算；缺目标给**显式原因**（不猜默认对象）；
 * - 错误分类区分「权限/版本受限（清屏、明确失效）」与「系统/网络错误（可重试）」，
 *   应用模式失败**不自动改走通用问答**。
 */

import type {
  AiApplicationCitation,
  AiApplicationRun,
  AiApplicationRunEvidence,
} from "../types/aiApplications";
import type { AnalysisTargetPayload } from "../types/chat";
import { messagePatchFromRunRead } from "./runReadMessage";

export interface AiAppMessageView {
  id: string;
  role: "user" | "assistant";
  content: string;
  question?: string | null;
  runId?: string | null;
  executionId?: string | null;
  versionNo?: number | null;
  manifestDigest?: string | null;
  status?: string | null;
  answerStatus?: string | null;
  degradedReasons?: string[];
  evidenceLocator?: Record<string, unknown> | null;
  citations?: AiApplicationCitation[];
  errorCode?: string | null;
  errorMessage?: string | null;
  isStreaming?: boolean;
  isError?: boolean;
  restored?: boolean;
  questionMissing?: boolean;
  /** 会话号（反馈关联用；同一运行的三类入口据此对齐）。 */
  sessionId?: string | null;
  /** RunRead 原样透传（受权卡片 / 下钻目标的**唯一**输入来源）。 */
  applicationRun?: Record<string, unknown> | null;
  /** `chat02-target/v1` 目标（缺目标时给 unavailableReason）。 */
  analysisTarget?: AnalysisTargetPayload | null;
}

const RESTRICTED_CODES = new Set([
  "APPLICATION_NOT_AUTHORIZED",
  "ORGANIZATION_OUT_OF_SCOPE",
  "IDENTITY_UNTRUSTED",
]);

const VERSION_UNAVAILABLE_CODES = new Set([
  "APP_DISABLED",
  "APP_RETIRED",
  "NO_ACTIVE_VERSION",
  "VERSION_RETIRED",
  "VERSION_RESOURCES_UNAVAILABLE",
]);

export interface ClassifiedAppError {
  status?: number;
  code?: string;
  message: string;
  isAbort: boolean;
  isRestricted: boolean;
  isVersionUnavailable: boolean;
  isFeatureUnavailable: boolean;
}

interface ErrorShape {
  status?: unknown;
  code?: unknown;
  message?: unknown;
  name?: unknown;
  details?: { code?: unknown } | null;
  response?: { status?: unknown; data?: { details?: { code?: unknown } } } | null;
}

/** 从归一化 AppError / 原始 axios 错误提取状态与业务码。 */
export function classifyAppError(error: unknown): ClassifiedAppError {
  const shape = (typeof error === "object" && error !== null ? error : {}) as ErrorShape;
  const rawStatus = shape.response?.status ?? shape.status;
  const status = typeof rawStatus === "number" ? rawStatus : undefined;
  const codeCandidate =
    shape.details?.code ??
    shape.response?.data?.details?.code ??
    (typeof shape.code === "string" ? shape.code : undefined);
  const code = typeof codeCandidate === "string" && codeCandidate ? codeCandidate : undefined;
  const message =
    typeof shape.message === "string" && shape.message
      ? shape.message
      : status
        ? `HTTP ${status}`
        : "";
  const isAbort =
    shape.name === "AbortError" ||
    shape.code === "ERR_CANCELED" ||
    shape.code === "ABORT_ERR";
  const isRestricted =
    status === 403 ||
    status === 404 ||
    (code !== undefined && RESTRICTED_CODES.has(code));
  const isVersionUnavailable = code !== undefined && VERSION_UNAVAILABLE_CODES.has(code);
  return {
    status,
    code,
    message,
    isAbort,
    isRestricted,
    isVersionUnavailable,
    isFeatureUnavailable: status === 404,
  };
}

export function isAuthOrVersionFailure(error: unknown): boolean {
  const classified = classifyAppError(error);
  return classified.isRestricted || classified.isVersionUnavailable;
}

function answerObjectOf(run: AiApplicationRun): Record<string, unknown> | null {
  const answer = run.result?.answer;
  return typeof answer === "object" && answer !== null
    ? (answer as Record<string, unknown>)
    : null;
}

function degradedReasonsOf(run: AiApplicationRun): string[] {
  const reasons = run.result?.runContract?.degradation?.reasons;
  if (!Array.isArray(reasons)) return [];
  return reasons.filter((item): item is string => typeof item === "string");
}

/** `RunRead` → 助手消息字段（仅保留服务端可展示内容，不造数字）。 */
export function mapRunToAssistantFields(
  run: AiApplicationRun,
): Partial<AiAppMessageView> {
  const answer = answerObjectOf(run);
  const rawAnswer = answer?.answer;
  const content = typeof rawAnswer === "string" && rawAnswer.trim() ? rawAnswer.trim() : "";
  const rawStatus = answer?.answerStatus;
  const answerStatus = typeof rawStatus === "string" ? rawStatus : null;
  const failed = run.status !== "SUCCEEDED" && content === "";
  // 受权卡片的**唯一**输入：RunRead 原样透传（A3 的映射口径，不另立一套）。
  const patch = messagePatchFromRunRead(run);
  return {
    content,
    question: run.question ?? null,
    runId: run.runId,
    executionId: run.executionId,
    versionNo: run.versionNo,
    manifestDigest: run.manifestDigest,
    status: run.status,
    answerStatus,
    degradedReasons: degradedReasonsOf(run),
    evidenceLocator: run.evidenceLocator ?? null,
    errorCode: run.errorCode ?? null,
    errorMessage: run.errorMessage ?? null,
    isStreaming: false,
    isError: failed,
    applicationRun: patch?.applicationRun ?? null,
    analysisTarget: patch?.analysisTarget ?? null,
  };
}

export function citationsOf(evidence: AiApplicationRunEvidence | null): AiApplicationCitation[] {
  if (!evidence || !Array.isArray(evidence.citations)) return [];
  return evidence.citations;
}
