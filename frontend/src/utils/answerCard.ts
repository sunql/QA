// 回答卡片的**系统边界收窄**（CHAT-01 · V1.5.1 A 线）。
//
// 与 `utils/chartContract.ts` 同范式：线上契约是**系统边界**，形状可能来自
// 更早/更晚的后端 ⇒ 渲染前必须收窄，未知形状一律降级为「没有」而不是「猜」。
//
// ⚠️ **这里不做任何算术**：不重算总量、不重算比率、不由当前页行数推总量。
//   收窄后的每个数字都逐字来自服务端。
//
// 为什么单独一个模块（而不是塞进 `api/answerSamples.ts`）：三个消费者分属三层
//   —— HTTP 客户端（SSE/非流式）、组件（卡片渲染）、测试夹具；留在 api 层会让
//   组件反向依赖 HTTP 客户端。

import {
  EMPTY_ANSWER_CARD,
  type AnswerCardModel,
  type AnswerCardState,
  type AnswerColumn,
  type AnswerEvidence,
  type AnswerEvidenceKind,
  type AnswerEvidenceState,
  type AnswerMetric,
  type AnswerScope,
} from "../types/answerCard";
import { normalizeChartType, asChartOption, asTablePayload, asVisualRationale } from "./chartContract";

const CARD_STATES: readonly AnswerCardState[] = ["READY", "EMPTY", "UNAVAILABLE"];
const EVIDENCE_STATES: readonly AnswerEvidenceState[] = [
  "PRESENT",
  "MISSING",
  "LOADING",
  "TIMEOUT",
  "FORBIDDEN",
  "INTERRUPTED",
];
const EVIDENCE_KINDS: readonly AnswerEvidenceKind[] = ["policy", "data"];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function asState(value: unknown): AnswerCardState {
  return typeof value === "string" && CARD_STATES.includes(value as AnswerCardState)
    ? (value as AnswerCardState)
    : "EMPTY";
}

function asEvidenceState(value: unknown): AnswerEvidenceState {
  return typeof value === "string" &&
    EVIDENCE_STATES.includes(value as AnswerEvidenceState)
    ? (value as AnswerEvidenceState)
    : "MISSING";
}

function asMetrics(value: unknown): AnswerMetric[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    if (!isRecord(item)) return [];
    const key = asString(item.key);
    const label = asString(item.label);
    if (!key || !label) return [];
    const raw = item.value;
    const numeric = asNumber(raw);
    return [
      {
        key,
        label,
        value: numeric ?? (typeof raw === "string" ? raw : null),
        unit: asString(item.unit),
      },
    ];
  });
}

function asScope(value: unknown): AnswerScope {
  if (!isRecord(value)) {
    return {
      organizationCodes: [],
      supplierKeys: [],
      period: null,
      siteCode: null,
      unit: null,
      conditions: [],
    };
  }
  return {
    organizationCodes: asStringArray(value.organizationCodes),
    supplierKeys: asStringArray(value.supplierKeys),
    period: asString(value.period),
    siteCode: asString(value.siteCode),
    unit: asString(value.unit),
    conditions: asStringArray(value.conditions),
  };
}

function asColumns(value: unknown): AnswerColumn[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    if (!isRecord(item)) return [];
    const field = asString(item.field);
    const label = asString(item.label);
    if (!field || !label) return [];
    return [{ field, label }];
  });
}

function asRows(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is Record<string, unknown> => isRecord(item));
}

function asEvidence(value: unknown): AnswerEvidence[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    if (!isRecord(item)) return [];
    const kind = asString(item.kind);
    const id = asString(item.id);
    const title = asString(item.title);
    if (!id || !title) return [];
    if (!kind || !EVIDENCE_KINDS.includes(kind as AnswerEvidenceKind)) return [];
    return [
      {
        kind: kind as AnswerEvidenceKind,
        id,
        title,
        detail: asString(item.detail),
        versionId: asNumber(item.versionId),
        locator: asString(item.locator),
        handle: asString(item.handle),
      },
    ];
  });
}

/**
 * 把服务端负载收窄成回答卡片。
 *
 * 形状完全不符 ⇒ 返回 `null`（渲染层据此整块不渲染），而不是造一个空卡片
 * ——「没有卡片」与「卡片说范围内无数据」是两件事，不能混同。
 */
export function normalizeAnswerCard(raw: unknown): AnswerCardModel | null {
  if (!isRecord(raw)) return null;
  if (!Array.isArray(raw.metrics) && !Array.isArray(raw.rows)) return null;

  const sortOrder = asString(raw.sortOrder);
  return {
    cardVersion: asString(raw.cardVersion) ?? "v1",
    state: asState(raw.state),
    reason: asString(raw.reason),
    detail: asString(raw.detail),
    dataset: asString(raw.dataset),
    conclusion: asString(raw.conclusion),
    metrics: asMetrics(raw.metrics),
    asOfDate: asString(raw.asOfDate),
    scope: asScope(raw.filters ?? raw.scope),
    unit: asString(raw.unit),
    mixedUnits: raw.mixedUnits === true,
    otherUnitRows: asRows(raw.otherUnitRows),
    rows: asRows(raw.rows),
    columns: asColumns(raw.columns),
    total: asNumber(raw.total),
    offset: asNumber(raw.offset) ?? 0,
    limit: asNumber(raw.limit) ?? 20,
    sortBy: asString(raw.sortBy),
    sortOrder: sortOrder === "asc" || sortOrder === "desc" ? sortOrder : null,
    chartType: normalizeChartType(raw.chartType),
    chartOption: asChartOption(raw.chartOption),
    tableOption: asTablePayload(raw.tableOption),
    visualRationale: asVisualRationale(raw.visualRationale),
    evidence: asEvidence(raw.evidence),
    evidenceState: asEvidenceState(raw.evidenceState),
    executionId: asString(raw.executionId),
  };
}

/** 卡片是否「有可呈现的数据」（图或表任一存在）。 */
export function hasAnswerContent(card: AnswerCardModel): boolean {
  if (card.state === "READY") return true;
  return card.metrics.length > 0 || card.rows.length > 0;
}

/** 卡片是否**必须**显示图表区（table = 只有表，图型区不出现）。 */
export function hasAnswerChart(card: AnswerCardModel): boolean {
  return card.chartType !== null && card.chartType !== "table";
}

/** 取「总量」——翻页时它**不随页变**（服务端算好）。 */
export function answerTotal(card: AnswerCardModel): number | null {
  return card.total;
}

/** 兜底：服务端没给卡片时的空卡片（供组件内部兜底渲染，不用于伪造结论）。 */
export function emptyAnswerCard(): AnswerCardModel {
  return EMPTY_ANSWER_CARD;
}

// ===== 对话链路（ChatPage）→ 回答卡片 =====

/** KPI 载荷收窄（与 `components/chat/KpiCard.tsx` 同形；这里只取展示需要的字段）。 */
function asKpiMetric(chartOption: unknown): AnswerMetric[] {
  if (!isRecord(chartOption)) return [];
  const kpi = chartOption.kpi;
  if (!isRecord(kpi)) return [];
  const label = asString(kpi.label);
  const value = asNumber(kpi.value);
  if (!label || value === null) return [];
  return [{ key: "kpi", label, value, unit: asString(kpi.unit) }];
}

/**
 * 对话消息 → 回答卡片（**只呈现服务端已有的东西**）。
 *
 * 映射规则（缺什么就不显示什么，**不补零、不推断**）：
 * - 指标 ← 服务端下发的 KPI 卡载荷（`chartOption.kpi`）；
 * - 筛选范围 ← 查询计划的过滤条件（`queryPlan.conditions`，逐字）；
 * - 制度条款 ← 文档引用（`citations`）；
 * - 数据来源 ← 查询计划的目标表（`queryPlan.target`）；
 * - 执行号 ← `message.executionId`（反馈入口据此关联原执行）。
 *
 * 没有任何可展示内容（无引用 / 无计划 / 无 KPI / 无执行号）⇒ 返回 `null`
 * （旧纯文本消息保持原样，不套一层空卡）。
 */
export function answerCardFromChatMessage(message: {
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
    versionId?: number | null;
  }> | null;
  executionId?: string | null;
}): AnswerCardModel | null {
  const citations = message.citations ?? [];
  const conditions = message.queryPlan?.conditions ?? [];
  const metrics = message.chartType === "kpi" ? asKpiMetric(message.chartOption) : [];
  const evidence: AnswerEvidence[] = [];

  for (const citation of citations) {
    const locatorParts: string[] = [];
    if (typeof citation.pageNumber === "number") locatorParts.push(String(citation.pageNumber));
    if (citation.sectionName) locatorParts.push(citation.sectionName);
    evidence.push({
      kind: "policy",
      id: `citation-${citation.id}`,
      title: citation.document_name,
      detail: null,
      versionId: citation.versionId ?? null,
      locator: locatorParts.length > 0 ? locatorParts.join(" · ") : null,
      handle: citation.document_id,
    });
  }
  // ⚠️ 对话链路的「数据来源」由**既有的查询计划卡**承载（目标表 / 选表 / 聚合），
  //   回答卡片**不重复渲染**它 —— 同一段文字在一张卡片里出现两次既噪音，又会让
  //   既有用例的唯一性断言失败。样本卡（服务端负载自带口径）不受此限。

  const hasContent =
    metrics.length > 0 || evidence.length > 0 || conditions.length > 0 || Boolean(message.executionId);
  if (!hasContent) return null;

  return {
    ...EMPTY_ANSWER_CARD,
    state: "READY",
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
