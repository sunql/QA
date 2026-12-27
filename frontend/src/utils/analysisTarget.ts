/**
 * CHAT-02 V1.5.2 · 分析目标（`analysisTarget`）归一化（`chat02-target/v1`）。
 *
 * 来源优先级（高 → 低）：
 * 1. 服务端 `message.analysisTarget`（同步响应 / SSE done / 历史恢复同一形状）；
 * 2. A1 `applicationRun` / A2 `answerCard` 的运行契约（`result.runContract`：
 *    `objectCode` / `metricKey` / `authorizationScope`）——**消费端契约**
 *    （真实运行结果带运行号时也能下钻，不依赖后端另发字段）；
 * 3. 没有可解析对象 / 指标 ⇒ `null`（**不猜默认对象**，不渲染空壳面板）。
 *
 * 缺目标可诊断：服务端给出 `unavailableReason` 时原样透传（如
 * `NO_METRIC_EVIDENCE` / `LEGACY_MESSAGE_NO_EXECUTION` / `METRIC_NOT_MOUNTED`），
 * 由上层呈现原因而不是静默消失。
 */

import type { ChatFilterDefinition } from "../api/chatAnalysis";

export const ANALYSIS_TARGET_PROTOCOL = "chat02-target/v1";

/** 默认筛选（与 api/chatAnalysis 的 EMPTY_CHAT_FILTER 同值；本地常量避免
 *  本纯函数模块依赖 API 模块的运行时导出——页面测试整体 mock API 时仍可用）。 */
const DEFAULT_CHAT_FILTER: Readonly<ChatFilterDefinition> = Object.freeze({
  orgCodes: [],
  supplierKeys: [],
  materialKeys: [],
  dateFrom: null,
  dateTo: null,
  monthsBack: 12,
  minOverdueDays: null,
  overdueOnly: false,
});

/** 下钻 / 收藏 / 导出目标（panel 与 AnswerCard 共用）。 */
export interface ChatDrilldownTarget {
  /** 业务对象码；可省略（服务端由指标键反查）。 */
  objectCode?: string | null;
  metricCode?: string | null;
  question?: string | null;
  executionId?: string | null;
  /** A1 运行号：带它请求 ⇒ 服务端据运行号重建筛选与授权快照。 */
  runId?: string | null;
  /** 初始筛选（来自服务端目标快照）。 */
  filters?: ChatFilterDefinition;
}

/** 归一化结果：可下钻目标 + 缺目标原因 + 协议版本。 */
export interface ResolvedAnalysisTarget {
  protocolVersion: string;
  source: string | null;
  target: ChatDrilldownTarget | null;
  unavailableReason: string | null;
}

/** 结构化输入（避免 util 依赖组件 / 消息全量类型）。 */
export interface AnalysisTargetMessageInput {
  analysisTarget?: unknown;
  applicationRun?: unknown;
  answerCard?: unknown;
  executionId?: string | null;
  question?: string | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asNonEmptyString(value: unknown): string | null {
  return typeof value === "string" && value.trim().length > 0 ? value : null;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string" && item.length > 0);
}

/** 筛选定义收窄（系统边界；缺省回落空筛选而不是编造范围）。 */
export function normalizeChatFilters(raw: unknown): ChatFilterDefinition | null {
  if (!isRecord(raw)) return null;
  const monthsBackRaw = raw.monthsBack;
  const monthsBack =
    typeof monthsBackRaw === "number" && Number.isInteger(monthsBackRaw) && monthsBackRaw >= 1
      ? monthsBackRaw
      : DEFAULT_CHAT_FILTER.monthsBack;
  const minOverdueDaysRaw = raw.minOverdueDays;
  return {
    orgCodes: asStringArray(raw.orgCodes),
    supplierKeys: asStringArray(raw.supplierKeys),
    materialKeys: asStringArray(raw.materialKeys),
    dateFrom: asNonEmptyString(raw.dateFrom),
    dateTo: asNonEmptyString(raw.dateTo),
    monthsBack,
    minOverdueDays:
      typeof minOverdueDaysRaw === "number" && Number.isFinite(minOverdueDaysRaw)
        ? minOverdueDaysRaw
        : null,
    overdueOnly: raw.overdueOnly === true,
  };
}

function buildFromObject(
  raw: Record<string, unknown>,
  fallbackExecutionId?: string | null,
): ResolvedAnalysisTarget {
  const protocolVersion = asNonEmptyString(raw.protocolVersion) ?? ANALYSIS_TARGET_PROTOCOL;
  const source = asNonEmptyString(raw.source);
  const unavailableReason = asNonEmptyString(raw.unavailableReason);
  const objectCode = asNonEmptyString(raw.objectCode);
  const metricCode = asNonEmptyString(raw.metricCode);
  const runId = asNonEmptyString(raw.runId);
  const executionId = asNonEmptyString(raw.executionId) ?? asNonEmptyString(fallbackExecutionId);
  const question = asNonEmptyString(raw.question);
  const filters = normalizeChatFilters(raw.filters) ?? undefined;
  if (unavailableReason || (!objectCode && !metricCode)) {
    return { protocolVersion, source, target: null, unavailableReason };
  }
  return {
    protocolVersion,
    source,
    target: {
      objectCode,
      metricCode,
      executionId,
      runId,
      question,
      filters,
    },
    unavailableReason: null,
  };
}

function missingRunTarget(reason: string): ResolvedAnalysisTarget {
  return {
    protocolVersion: ANALYSIS_TARGET_PROTOCOL,
    source: "APPLICATION_RUN_DERIVED",
    target: null,
    unavailableReason: reason,
  };
}

/** A1 运行结果 / A2 卡片的运行契约 ⇒ 目标（消费端契约，不重算数字）。 */
function deriveFromRunContract(message: AnalysisTargetMessageInput): ResolvedAnalysisTarget | null {
  const run = isRecord(message.applicationRun) ? message.applicationRun : null;
  const card = isRecord(message.answerCard) ? message.answerCard : null;
  if (!run && !card) return null;
  const runStatus = asNonEmptyString(run?.status);
  if (run && runStatus && runStatus !== "SUCCEEDED" && runStatus !== "OK") {
    // 运行未成功：不建立目标（显式诊断，不暴露半成品）。
    return missingRunTarget(`RUN_${runStatus}`);
  }
  const runResult = run && isRecord(run.result) ? run.result : null;
  const cardResult = card && isRecord(card.result) ? card.result : null;
  const contractCandidate =
    (runResult && isRecord(runResult.runContract) ? runResult.runContract : null) ??
    (card && isRecord(card.runContract) ? card.runContract : null) ??
    (cardResult && isRecord(cardResult.runContract) ? cardResult.runContract : null);
  if (!runResult && !cardResult) {
    // 运行存在但缺结果（或卡片缺少可映射载荷）：保持可读 + 显式原因。
    return run ? missingRunTarget("RUN_RESULT_MISSING") : null;
  }
  if (!contractCandidate) {
    return missingRunTarget("LEGACY_RUN_MISSING_CONTRACT");
  }
  const objectCode = asNonEmptyString(contractCandidate.objectCode);
  const metricCode =
    asNonEmptyString(contractCandidate.metricKey) ??
    asNonEmptyString(contractCandidate.metricCode);
  if (contractCandidate.unknown === true || (!objectCode && !metricCode)) {
    return missingRunTarget("LEGACY_RUN_MISSING_CONTRACT");
  }

  const result = runResult ?? cardResult;
  const filtersRaw = result && isRecord(result.filters) ? result.filters : null;
  const cardScope = card && isRecord(card.scope) ? card.scope : null;
  const organizations = asStringArray(
    result?.organizationCodes ??
      run?.organizationCodes ??
      cardScope?.organizationCodes ??
      null,
  );
  const requestedOrgs = filtersRaw ? asStringArray(filtersRaw.organizationCodes) : [];
  // 范围校验（与 A2 卡片同口径）：请求组织越界 ⇒ 不建立目标（不暴露越界目标）。
  if (organizations.length > 0 && requestedOrgs.some((org) => !organizations.includes(org))) {
    return {
      protocolVersion: ANALYSIS_TARGET_PROTOCOL,
      source: "APPLICATION_RUN_DERIVED",
      target: null,
      unavailableReason: "SCOPE_VIOLATION",
    };
  }
  const filters: ChatFilterDefinition = {
    ...DEFAULT_CHAT_FILTER,
    orgCodes: requestedOrgs,
    supplierKeys: filtersRaw ? asStringArray(filtersRaw.supplierKeys) : [],
    overdueOnly: result ? asNonEmptyString(result.kind) === "OVERDUE_OPEN_LINES" : false,
  };
  return {
    protocolVersion: ANALYSIS_TARGET_PROTOCOL,
    source: "APPLICATION_RUN_DERIVED",
    target: {
      objectCode,
      metricCode,
      executionId:
        asNonEmptyString(run?.executionId) ??
        asNonEmptyString(card?.executionId) ??
        asNonEmptyString(message.executionId),
      runId: asNonEmptyString(run?.runId) ?? asNonEmptyString(card?.runId),
      question: asNonEmptyString(message.question),
      filters,
    },
    unavailableReason: null,
  };
}

/**
 * 消息 ⇒ 分析目标（唯一入口；MessageItem 据此决定是否渲染下钻面板）。
 */
export function analysisTargetFromChatMessage(
  message: AnalysisTargetMessageInput,
): ResolvedAnalysisTarget {
  if (isRecord(message.analysisTarget)) {
    return buildFromObject(message.analysisTarget, message.executionId);
  }
  const derived = deriveFromRunContract(message);
  if (derived) return derived;
  return {
    protocolVersion: ANALYSIS_TARGET_PROTOCOL,
    source: null,
    target: null,
    unavailableReason: null,
  };
}
