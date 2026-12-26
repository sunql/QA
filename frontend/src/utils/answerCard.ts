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

function asVersionId(value: unknown): number | string | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim().length > 0) return value;
  return null;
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
        versionId: asVersionId(item.versionId),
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
    protocolVersion: asString(raw.protocolVersion) ?? "chat01-card/v1",
    state: asState(raw.state),
    reason: asString(raw.reason),
    detail: asString(raw.detail),
    dataset: asString(raw.dataset),
    conclusion: asString(raw.conclusion),
    degraded: raw.degraded === true,
    degradationReasons: asStringArray(
      raw.degradationReasons ?? raw.degradedReasons,
    ),
    runId: asString(raw.runId),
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
