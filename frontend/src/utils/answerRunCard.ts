// 真实运行结果 → 回答卡片（CHAT-01 · V1.5.2 A 线）。
//
// 输入：A1（INT-04）约定的 `applicationRun`（形如 `AiApplicationRun` 读模型：
// `{ runId, executionId, status, result }`），或聊天响应里同形的运行负载。
// 输出：回答卡片原始载荷 → 交给 `normalizeAnswerCard` 走**同一道系统边界收窄**。
//
// 铁律：
// - **不重算**：行数 / 合计 / 达成率全部取服务端字段，不由 rows 求和或求平均；
// - **授权范围从服务端派生**：只认 `result.organizationCodes`（服务端有效范围），
//   缺范围 ⇒ UNAVAILABLE（不展示行/合计/图）；行里出现范围外组织 ⇒ 整体隐藏
//   （SCOPE_VIOLATION，fail-closed）；
// - **缺数据给明确状态 + 显式降级标记**（`degraded` / `degradationReasons`），
//   旧消息缺真实运行字段标 `REAL_RUN_FIELDS_MISSING`，不把未知当成功。

import { normalizeAnswerCard } from "./answerCard";
import { i18n } from "../i18n";
import type {
  AnswerCardModel,
  AnswerColumn,
  AnswerEvidence,
  AnswerMetric,
  AnswerScope,
} from "../types/answerCard";

export const RUN_CARD_PROTOCOL_VERSION = "chat01-card/v2";

const OVERDUE_COLUMNS: readonly AnswerColumn[] = [
  { field: "orgCode", label: "组织" },
  { field: "poNo", label: "订单号" },
  { field: "poLine", label: "行号" },
  { field: "supplierCode", label: "供应商" },
  { field: "expectedDate", label: "承诺日" },
  { field: "orderQty", label: "订购量" },
  { field: "receivedQty", label: "净收货" },
  { field: "openQty", label: "未交量" },
  { field: "unit", label: "单位" },
];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string" && item.length > 0);
}

function asVersionId(value: unknown): number | string | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim().length > 0) return value;
  return null;
}

function asRows(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  return value.filter(isRecord);
}

function collectServerReasons(run: Record<string, unknown>, result: Record<string, unknown>): string[] {
  const reasons = new Set<string>();
  for (const source of [run, result]) {
    for (const key of ["degradationReasons", "degradedReasons"]) {
      for (const reason of asStringArray(source[key])) reasons.add(reason);
    }
    if (source.degraded === true && reasons.size === 0) reasons.add("SERVER_DEGRADED");
  }
  const answer = isRecord(result.answer) ? result.answer : null;
  const answerStatus = answer ? asString(answer.answerStatus) : null;
  if (answerStatus && answerStatus !== "OK") reasons.add(answerStatus);
  return [...reasons];
}

function buildScope(result: Record<string, unknown>, authorizedOrgs: string[]): AnswerScope {
  const filters = isRecord(result.filters) ? result.filters : {};
  return {
    organizationCodes: authorizedOrgs,
    supplierKeys: asStringArray(filters.supplierKeys),
    period: asString(filters.period) ?? asString(result.period),
    siteCode: asString(filters.siteCode) ?? asString(result.siteCode),
    unit: asString(result.unit) ?? asString(filters.unit),
    conditions: [],
  };
}

function mapEvidence(result: Record<string, unknown>): AnswerEvidence[] {
  const evidence: AnswerEvidence[] = [];
  const citations = Array.isArray(result.citations) ? result.citations : [];
  citations.forEach((raw, index) => {
    if (!isRecord(raw)) return;
    const citationId = asString(raw.citationId) ?? `item-${index}`;
    const documentId = asString(raw.documentId);
    evidence.push({
      kind: "policy",
      id: `citation-${citationId}`,
      title: documentId ?? asString(raw.snapshotId) ?? citationId,
      detail: null,
      versionId: asVersionId(raw.versionId),
      locator: asString(raw.locator),
      handle: documentId,
    });
  });
  const dataset = asString(result.dataset);
  if (dataset) {
    const parts = [asString(result.appKey), asNumber(result.versionNo) !== null ? `v${result.versionNo}` : null]
      .filter((part): part is string => Boolean(part));
    evidence.push({
      kind: "data",
      id: `dataset-${dataset}`,
      title: dataset,
      detail: parts.length > 0 ? parts.join(" · ") : null,
      versionId: null,
      locator: null,
      handle: null,
    });
  }
  return evidence;
}

function metric(key: string, label: string, value: number | null, unit: string | null): AnswerMetric {
  return { key, label, value, unit };
}

function unavailableRaw(input: {
  executionId: string | null;
  runId: string | null;
  dataset: string | null;
  reason: string;
  detail: string;
  reasons: string[];
  state?: "UNAVAILABLE" | "EMPTY";
}): Record<string, unknown> {
  return {
    cardVersion: "v2",
    protocolVersion: RUN_CARD_PROTOCOL_VERSION,
    state: input.state ?? "UNAVAILABLE",
    reason: input.reason,
    detail: input.detail,
    degraded: true,
    degradationReasons: input.reasons,
    runId: input.runId,
    executionId: input.executionId,
    dataset: input.dataset,
    metrics: [],
    rows: [],
    columns: [],
    total: 0,
    evidence: [],
    evidenceState: "MISSING",
  };
}

function hasScopeViolation(
  rawRows: Record<string, unknown>[],
  result: Record<string, unknown>,
  authorizedOrgs: string[],
): boolean {
  const authorized = new Set(authorizedOrgs);
  const filters = isRecord(result.filters) ? result.filters : {};
  const requested = asStringArray(filters.organizationCodes);
  if (requested.some((org) => !authorized.has(org))) return true;
  return rawRows.some((row) => {
    const orgCode = asString(row.orgCode);
    return orgCode !== null && !authorized.has(orgCode);
  });
}

function overdueUnit(result: Record<string, unknown>): { unit: string | null; mixed: boolean } {
  const byUnit = asRows(result.overdueByUnit);
  const units = [
    ...new Set(
      byUnit
        .map((item) => asString(item.unit))
        .filter((unit): unit is string => Boolean(unit)),
    ),
  ];
  if (units.length === 1) return { unit: units[0], mixed: false };
  if (units.length > 1) return { unit: null, mixed: true };
  const filters = isRecord(result.filters) ? result.filters : {};
  return { unit: asString(result.unit) ?? asString(filters.unit), mixed: false };
}

interface RunBase {
  executionId: string | null;
  runId: string | null;
  dataset: string | null;
}

function normalizeUnavailable(
  base: RunBase,
  reason: string,
  detail: string,
  reasons: string[],
  state: "UNAVAILABLE" | "EMPTY" = "UNAVAILABLE",
): AnswerCardModel | null {
  return normalizeAnswerCard(
    unavailableRaw({ ...base, reason, detail, reasons, state }),
  );
}

function overdueConclusion(
  overdueLines: number,
  overdueQty: number | null,
  unit: string | null,
  mixed: boolean,
  empty: boolean,
): string {
  if (empty) return i18n.t("answerCard.conclusion.overdueEmpty");
  if (mixed || overdueQty === null) {
    return i18n.t("answerCard.conclusion.overdueMixed", { lines: overdueLines });
  }
  return i18n.t("answerCard.conclusion.overdue", {
    lines: overdueLines,
    qty: overdueQty,
    unit: unit ?? "",
  });
}

function overdueRaw(input: {
  result: Record<string, unknown>;
  base: RunBase;
  authorizedOrgs: string[];
  rawRows: Record<string, unknown>[];
  evidence: AnswerEvidence[];
  reasons: string[];
  overdueLines: number;
  overdueQty: number | null;
  unit: string | null;
  mixed: boolean;
}): Record<string, unknown> {
  const { result, base, rawRows, overdueLines, overdueQty, unit, mixed } = input;
  const empty = overdueLines <= 0 && rawRows.length === 0;
  const hasRows = rawRows.length > 0;
  return {
    cardVersion: "v2",
    protocolVersion: RUN_CARD_PROTOCOL_VERSION,
    state: empty ? "EMPTY" : "READY",
    reason: empty ? "NO_ROWS_IN_SCOPE" : null,
    detail: null,
    degraded: input.reasons.length > 0,
    degradationReasons: input.reasons,
    runId: base.runId,
    executionId: base.executionId,
    dataset: base.dataset,
    conclusion: overdueConclusion(overdueLines, overdueQty, unit, mixed, empty),
    metrics: [
      metric("overdueLines", i18n.t("answerCard.metrics.overdueLines"), overdueLines, null),
      metric("overdueQty", i18n.t("answerCard.metrics.overdueQty"), overdueQty, overdueQty === null ? null : unit),
    ],
    asOfDate: asString(result.asOfDate),
    filters: buildScope(result, input.authorizedOrgs),
    unit,
    mixedUnits: mixed,
    rows: rawRows,
    columns: OVERDUE_COLUMNS,
    total: overdueLines,
    offset: 0,
    limit: 20,
    // 图型由服务端决定；服务端未给时回退表格（前端不发明趋势/条形图）。
    // 单位混合一律强制表格（不能混加）。
    chartType: mixed ? "table" : (result.chartType ?? (hasRows ? "table" : null)),
    chartOption: mixed ? null : (result.chartOption ?? null),
    tableOption: result.tableOption ?? null,
    visualRationale: mixed
      ? null
      : (result.visualRationale ?? (hasRows ? { code: "CHAT01_DETAIL_TABLE", params: { kind: "table" } } : null)),
    evidence: input.evidence,
    evidenceState: input.evidence.length > 0 ? "PRESENT" : "MISSING",
  };
}

function mapOverdueRaw(
  result: Record<string, unknown>,
  base: RunBase,
  authorizedOrgs: string[],
): Record<string, unknown> {
  const rowsMissing = !Array.isArray(result.rows);
  const rawRows = rowsMissing ? [] : asRows(result.rows);
  if (hasScopeViolation(rawRows, result, authorizedOrgs)) {
    return unavailableRaw({ ...base, reason: "SCOPE_VIOLATION", detail: "返回数据包含授权范围外的组织，已隐藏全部内容", reasons: ["SCOPE_VIOLATION"] });
  }
  const overdueLines = asNumber(result.overdueLines);
  const { unit, mixed } = overdueUnit(result);
  const overdueQty = asNumber(result.overdueQty);
  if (overdueLines === null || (overdueQty === null && !mixed)) {
    return unavailableRaw({ ...base, reason: "METRICS_MISSING", detail: "运行结果缺少核心指标，无法给出结论", reasons: ["METRICS_MISSING"] });
  }
  const reasons = collectServerReasons({}, result);
  if (rowsMissing) reasons.push("ROWS_MISSING");
  if (authorizedOrgs.length === 0 && rawRows.length === 0) {
    return unavailableRaw({ ...base, reason: "NO_AUTHORIZED_SCOPE", detail: "当前账号没有可展示的授权组织范围", reasons: ["NO_AUTHORIZED_SCOPE"], state: "EMPTY" });
  }
  return overdueRaw({
    result, base, authorizedOrgs, rawRows, reasons,
    evidence: mapEvidence(result), overdueLines, overdueQty, unit, mixed,
  });
}

function ratioMetrics(
  numerator: number | null,
  denominator: number | null,
  rate: number | null,
  unit: string | null,
): AnswerMetric[] {
  return [
    metric("plannedQty", i18n.t("answerCard.metrics.plannedQty"), denominator, unit),
    metric("completedQty", i18n.t("answerCard.metrics.completedQty"), numerator, unit),
    metric("completionRate", i18n.t("answerCard.metrics.completionRate"), rate, rate === null ? null : "%"),
  ];
}

function ratioEmptyRaw(input: {
  result: Record<string, unknown>;
  base: RunBase;
  authorizedOrgs: string[];
  numerator: number | null;
  denominator: number | null;
  unit: string | null;
  evidence: AnswerEvidence[];
  reasons: string[];
}): Record<string, unknown> {
  const { result, base } = input;
  return {
    cardVersion: "v2",
    protocolVersion: RUN_CARD_PROTOCOL_VERSION,
    state: "EMPTY",
    reason: asString(result.reason) ?? "NO_DATA",
    detail: asString(result.displayText),
    degraded: input.reasons.length > 0,
    degradationReasons: input.reasons,
    runId: base.runId,
    executionId: base.executionId,
    dataset: base.dataset,
    conclusion: asString(result.displayText) ?? i18n.t("answerCard.conclusion.ratioEmpty"),
    metrics: ratioMetrics(input.numerator, input.denominator, null, input.unit),
    asOfDate: asString(result.asOfDate) ?? null,
    filters: buildScope(result, input.authorizedOrgs),
    unit: input.unit,
    rows: [],
    columns: [],
    total: null,
    evidence: input.evidence,
    evidenceState: input.evidence.length > 0 ? "PRESENT" : "MISSING",
  };
}

function ratioReadyRaw(input: {
  result: Record<string, unknown>;
  base: RunBase;
  authorizedOrgs: string[];
  numerator: number;
  denominator: number;
  value: number;
  unit: string | null;
  evidence: AnswerEvidence[];
  reasons: string[];
}): Record<string, unknown> {
  const { result, base, numerator, denominator, value } = input;
  const display = asString(result.displayText) ?? `${value}%`;
  return {
    cardVersion: "v2",
    protocolVersion: RUN_CARD_PROTOCOL_VERSION,
    state: "READY",
    reason: null,
    detail: null,
    degraded: input.reasons.length > 0,
    degradationReasons: input.reasons,
    runId: base.runId,
    executionId: base.executionId,
    dataset: base.dataset,
    conclusion: i18n.t("answerCard.conclusion.ratio", { completed: numerator, planned: denominator, display }),
    metrics: ratioMetrics(numerator, denominator, value, input.unit),
    asOfDate: asString(result.asOfDate) ?? null,
    filters: buildScope(result, input.authorizedOrgs),
    unit: input.unit,
    rows: [],
    columns: [],
    total: null,
    evidence: input.evidence,
    evidenceState: input.evidence.length > 0 ? "PRESENT" : "MISSING",
  };
}

function mapRatioRaw(
  result: Record<string, unknown>,
  base: RunBase,
  authorizedOrgs: string[],
): Record<string, unknown> {
  if (hasScopeViolation([], result, authorizedOrgs)) {
    return unavailableRaw({ ...base, reason: "SCOPE_VIOLATION", detail: "运行结果范围超出授权范围，已隐藏全部内容", reasons: ["SCOPE_VIOLATION"] });
  }
  const status = asString(result.status);
  const numerator = asNumber(result.numerator);
  const denominator = asNumber(result.denominator);
  const value = asNumber(result.value);
  const unit = asString(result.unit);
  const evidence = mapEvidence(result);
  const reasons = collectServerReasons({}, result);
  const common = { result, base, authorizedOrgs, numerator, denominator, unit, evidence, reasons };
  if (status === "NO_DATA") return ratioEmptyRaw(common);
  if (status !== "OK" || numerator === null || denominator === null || value === null) {
    return unavailableRaw({
      ...base,
      reason: status && status !== "OK" ? `RESULT_${status}` : "METRICS_MISSING",
      detail: "运行结果缺少核心指标，无法给出结论",
      reasons: arrayOr(reasons, ["METRICS_MISSING"]),
    });
  }
  return ratioReadyRaw({ ...common, numerator, denominator, value });
}

function arrayOr(values: string[], fallback: string[]): string[] {
  return values.length > 0 ? values : fallback;
}

/**
 * A1 运行结果 → 回答卡片（`normalizeAnswerCard` 收窄后的模型）。
 *
 * `applicationRun` 形状不合法（非对象）⇒ `null`（渲染层不套卡）；形状合法但
 * 缺关键字段 ⇒ 返回带**明确状态 + 降级原因**的卡片（不伪造成功）。
 */
export function answerCardFromApplicationRun(
  run: unknown,
  fallbackExecutionId?: string | null,
): AnswerCardModel | null {
  if (!isRecord(run)) return null;
  const result = isRecord(run.result) ? run.result : null;
  const base: RunBase = {
    executionId: asString(run.executionId) ?? asString(fallbackExecutionId),
    runId: asString(run.runId),
    dataset: result ? asString(result.dataset) : null,
  };
  const runStatus = asString(run.status);
  if (runStatus && runStatus !== "SUCCEEDED" && runStatus !== "OK") {
    return normalizeUnavailable(
      base,
      `RUN_${runStatus}`,
      "本次运行未成功完成，不展示数据结论",
      arrayOr(collectServerReasons(run, result ?? {}), [`RUN_${runStatus}`]),
    );
  }
  if (result === null) {
    return normalizeUnavailable(base, "RUN_RESULT_MISSING", "运行结果尚未返回或格式不可识别", ["RUN_RESULT_MISSING"]);
  }
  if (!Array.isArray(result.organizationCodes)) {
    return normalizeUnavailable(
      base,
      "SCOPE_MISSING",
      "服务端未提供授权范围，无法确认可见数据",
      arrayOr(collectServerReasons(run, result), ["SCOPE_MISSING"]),
    );
  }
  const authorizedOrgs = [...new Set(asStringArray(result.organizationCodes))];
  const kind = asString(result.kind);
  if (kind === "OVERDUE_OPEN_LINES") {
    return normalizeAnswerCard(mapOverdueRaw(result, base, authorizedOrgs));
  }
  if (kind === "RATIO_AGGREGATE") {
    return normalizeAnswerCard(mapRatioRaw(result, base, authorizedOrgs));
  }
  return normalizeUnavailable(
    base,
    "UNSUPPORTED_RESULT_KIND",
    `未识别的运行结果类型：${kind ?? "未知"}`,
    ["UNSUPPORTED_RESULT_KIND"],
  );
}
