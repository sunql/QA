// 对话消息 → 回答卡片（CHAT-01 · V1.5.2 A 线）。
//
// 来源优先级（高 → 低）：
// 1. `message.answerCard` —— A1/后端直接给出的规范卡片载荷（`chat01-card/v2`）；
// 2. `message.applicationRun` —— INT-04 的运行读模型（`AiApplicationRun`），
//    经 `answerCardFromApplicationRun` 映射（含显式降级标记与范围校验）；
// 3. 旧消息的既有字段（KPI / 引用 / 查询计划 / 执行号）—— 仍可读，但缺真实
//    运行字段 ⇒ **显式降级**（`REAL_RUN_FIELDS_MISSING`），不伪装成完整回答；
// 4. 什么都没有（旧纯文本）⇒ `null`（保持可读、不套空卡）。

import { EMPTY_ANSWER_CARD, type AnswerCardModel, type AnswerEvidence } from "../types/answerCard";
import { normalizeAnswerCard } from "./answerCard";
import { answerCardFromApplicationRun } from "./answerRunCard";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

function asNumberValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** KPI 载荷收窄（与 `components/chat/KpiCard.tsx` 同形；只取展示需要的字段）。 */
function asKpiMetric(chartOption: unknown): Array<{
  key: string;
  label: string;
  value: number;
  unit: string | null;
}> {
  if (!isRecord(chartOption)) return [];
  const kpi = chartOption.kpi;
  if (!isRecord(kpi)) return [];
  const label = asString(kpi.label);
  const value = asNumberValue(kpi.value);
  if (!label || value === null) return [];
  return [{ key: "kpi", label, value, unit: asString(kpi.unit) }];
}

function legacyCitationEvidence(
  citations: Array<{
    id: number;
    document_id: string;
    document_name: string;
    pageNumber?: number | null;
    sectionName?: string | null;
    versionId?: number | string | null;
  }>,
): AnswerEvidence[] {
  return citations.map((citation) => {
    const locatorParts: string[] = [];
    if (typeof citation.pageNumber === "number") locatorParts.push(String(citation.pageNumber));
    if (citation.sectionName) locatorParts.push(citation.sectionName);
    return {
      kind: "policy" as const,
      id: `citation-${citation.id}`,
      title: citation.document_name,
      detail: null,
      versionId: citation.versionId ?? null,
      locator: locatorParts.length > 0 ? locatorParts.join(" · ") : null,
      handle: citation.document_id,
    };
  });
}

export interface AnswerCardMessageInput {
  content?: string | null;
  chartType?: string | null;
  chartOption?: unknown;
  queryPlan?: { target?: string | null; conditions?: string[] } | null;
  citations?: Array<{
    id: number;
    document_id: string;
    document_name: string;
    pageNumber?: number | null;
    sectionName?: string | null;
    versionId?: number | string | null;
  }> | null;
  executionId?: string | null;
  answerCard?: unknown;
  applicationRun?: unknown;
}

function withExecutionId(
  card: AnswerCardModel,
  executionId: string | null | undefined,
): AnswerCardModel {
  if (card.executionId || !executionId) return card;
  return { ...card, executionId };
}

function legacyCard(message: AnswerCardMessageInput): AnswerCardModel | null {
  const citations = message.citations ?? [];
  const conditions = message.queryPlan?.conditions ?? [];
  const metrics = message.chartType === "kpi" ? asKpiMetric(message.chartOption) : [];
  const evidence = legacyCitationEvidence(citations);
  const hasContent =
    metrics.length > 0 ||
    evidence.length > 0 ||
    conditions.length > 0 ||
    Boolean(message.executionId);
  if (!hasContent) return null;
  // ⚠️ 对话链路的数据来源由既有查询计划卡承载，回答卡片不重复渲染。
  return {
    ...EMPTY_ANSWER_CARD,
    state: "READY",
    degraded: true,
    degradationReasons: ["REAL_RUN_FIELDS_MISSING"],
    metrics,
    scope: {
      organizationCodes: [],
      supplierKeys: [],
      period: null,
      siteCode: null,
      unit: null,
      conditions,
    },
    evidence,
    evidenceState: evidence.length > 0 ? "PRESENT" : "MISSING",
    executionId: message.executionId ?? null,
  };
}

/**
 * 对话消息 → 回答卡片（服务端优先，缺真实字段显式降级）。
 */
export function answerCardFromChatMessage(
  message: AnswerCardMessageInput,
): AnswerCardModel | null {
  if (message.answerCard !== undefined && message.answerCard !== null) {
    const normalized = normalizeAnswerCard(message.answerCard);
    if (normalized) return withExecutionId(normalized, message.executionId);
  }
  if (message.applicationRun !== undefined && message.applicationRun !== null) {
    const mapped = answerCardFromApplicationRun(message.applicationRun, message.executionId);
    if (mapped) return withExecutionId(mapped, message.executionId);
  }
  return legacyCard(message);
}
