/** ONT-08 · 建模候选的**中文解释**（给非本体专家的一般用户看）。
 *
 * 为什么单独成文件：
 * 界面上的「目标键」「来源」「适用范围」原本直接显示内部标识
 * （`class:PurOrder`、`scope-abc123`、`table`）⇒ 一般用户看不懂。
 * 这里把内部标识**翻译成中文说明**，同时**保留原键**（原键是 API 契约里的
 * 标识，还要能反查 ⇒ 不能替换掉，只能在旁边加解释）。
 *
 * 纯函数（不依赖 React）⇒ 可直接单测。
 */

import type { ModelingRun, ModelingSourceRef } from "../../api/ontologyModeling";

export type Translate = (
  key: string,
  vars?: Record<string, string | number | boolean>,
) => string;

/** 目标键的中文解释。 */
export interface TargetKeyExplanation {
  /** 类别中文名（如「本体类」）。 */
  kindLabel: string;
  /** 去掉前缀后的内容（关系已整形为「起点 → 终点」）。 */
  detail: string;
  /** 原始键（全量，保留以便反查）。 */
  raw: string;
}

/**
 * 目标键的**前缀 ⇒ 中文类别**。
 *
 * ⚠️ 前缀取自后端 `ontology_object_key` 的同口径写法
 * （`class:` / `property:` / `relation:` / `term:` / `metric:` /
 * `description:` / `rule:`）；**未知前缀回退「其他」**，不抛错。
 */
const KEY_KINDS: readonly string[] = [
  "class",
  "object",
  "property",
  "relation",
  "term",
  "metric",
  "description",
  "rule",
];

/** 关系键的形状：`起点#关系类型#终点` ⇒ 展示成「起点 → 终点」。 */
function shapeDetail(prefix: string, rest: string): string {
  if (prefix === "relation") {
    const parts = rest.split("#");
    if (parts.length >= 3) return `${parts[0]} → ${parts[2]}`;
  }
  return rest;
}

/**
 * 解释一个**目标键**（`class:PurOrder` ⇒ 「本体类 PurOrder」）。
 *
 * @param targetKey 原始键。
 * @param t 翻译函数。
 */
export function explainTargetKey(
  targetKey: string | undefined | null,
  t: Translate,
): TargetKeyExplanation {
  const raw = typeof targetKey === "string" ? targetKey : "";
  const separatorIndex = raw.indexOf(":");
  if (separatorIndex <= 0) {
    return {
      kindLabel: t("ontologyModeling.keyKind.other"),
      detail: raw,
      raw,
    };
  }
  const prefix = raw.slice(0, separatorIndex);
  const rest = raw.slice(separatorIndex + 1);
  const kindKey = `ontologyModeling.keyKind.${prefix}`;
  const kindLabel = t(kindKey);
  if (kindLabel === kindKey || !KEY_KINDS.includes(prefix)) {
    return {
      kindLabel: t("ontologyModeling.keyKind.other"),
      detail: rest,
      raw,
    };
  }
  return { kindLabel, detail: shapeDetail(prefix, rest), raw };
}

/**
 * 来源坐标的**类别**中文名（`table` ⇒ 「表」）。
 *
 * ⚠️ **未知类别回退原值**（后端扩展了新类别时，界面至少还能看出是什么）。
 */
export function sourceKindLabel(
  kind: string | undefined | null,
  t: Translate,
): string {
  const raw = typeof kind === "string" ? kind.trim() : "";
  if (!raw) return t("ontologyModeling.source");
  const key = `ontologyModeling.sourceKind.${raw}`;
  const label = t(key);
  return label === key ? raw : label;
}

/**
 * 来源的**位置**文字（表.列 / 文档@版本）。
 *
 * ⚠️ 只带坐标、**不含原文**（与后端契约一致）⇒ 拿不到坐标时返回空串，
 * 由调用方显示「未指明位置」。
 */
export function describeSourceCoordinate(
  ref: ModelingSourceRef | undefined | null,
): string {
  if (!ref) return "";
  const parts: string[] = [];
  if (ref.tableName) parts.push(ref.tableName);
  if (ref.columnName) parts.push(ref.columnName);
  if (ref.documentId) {
    parts.push(
      ref.documentVersion
        ? `${ref.documentId}@${ref.documentVersion}`
        : ref.documentId,
    );
  }
  return parts.join(".");
}

/**
 * 建模运行（范围）下拉项的**可读描述**。
 *
 * ⚠️ 此前显示内部键 `scope-abc123` ⇒ 一般用户看不懂 ⇒ 改成
 * 「#3 · 2 张表 · 1 个文档 · 已完成」；表 / 文档数取自运行记录的
 * `tableNames` / `documentIds` 长度；**拿不到就退回「范围 #3」**。
 */
export function buildScopeOptionLabel(run: ModelingRun, t: Translate): string {
  const tableCount = Array.isArray(run.tableNames) ? run.tableNames.length : 0;
  const documentCount = Array.isArray(run.documentIds)
    ? run.documentIds.length
    : 0;
  const parts: string[] = [];
  if (tableCount > 0) {
    parts.push(t("ontologyModeling.scopeTables", { count: tableCount }));
  }
  if (documentCount > 0) {
    parts.push(t("ontologyModeling.scopeDocuments", { count: documentCount }));
  }
  const head =
    parts.length > 0
      ? `#${run.id}`
      : t("ontologyModeling.scopeFallback", { id: run.id });
  const statusKey = `ontologyModeling.runStatusLabels.${run.status}`;
  const status = t(statusKey);
  return [head, ...parts, status === statusKey ? run.status : status].join(" · ");
}

/**
 * 处置流水的**动作**中文名（`ACCEPTED` ⇒ 「已接受」）。
 *
 * ⚠️ 未知动作回退原值（不吞掉信息）。
 */
export function eventActionLabel(action: string, t: Translate): string {
  const key = `ontologyModeling.eventActionLabels.${action}`;
  const label = t(key);
  return label === key ? action : label;
}

/** 处置失败时的**已知错误码** ⇒ 中文「怎么办」（保留原码，另附说明）。 */
const ERROR_HINT_CODES: Record<string, string> = {
  ONT08_EDIT_NOT_DRAFTABLE: "ontologyModeling.errorHint.notDraftable",
  ONT08_CANDIDATE_NOT_PENDING: "ontologyModeling.errorHint.notPending",
  // R13 · 规则候选转业务规则草稿（B2 契约 v152-rule01/1.0）
  RULE_REVIEW_CANDIDATE_NOT_FOUND: "ontologyModeling.errorHint.ruleCandidateNotFound",
  RULE_REVIEW_CANDIDATE_NOT_RULE: "ontologyModeling.errorHint.ruleCandidateNotRule",
  RULE_REVIEW_CANDIDATE_NOT_PENDING: "ontologyModeling.errorHint.ruleCandidateNotPending",
  RULE_REVIEW_SOURCE_REQUIRED: "ontologyModeling.errorHint.ruleSourceRequired",
  RULE_REVIEW_DEFINITION_MISSING: "ontologyModeling.errorHint.ruleDefinitionMissing",
  RULE_REVIEW_DEFINITION_INVALID: "ontologyModeling.errorHint.ruleDefinitionInvalid",
  RULE_REVIEW_CODE_MISMATCH: "ontologyModeling.errorHint.ruleCodeMismatch",
  RULE_REVIEW_CODE_TOO_LONG: "ontologyModeling.errorHint.ruleCodeTooLong",
  RULE_REVIEW_DRAFT_EXISTS: "ontologyModeling.errorHint.ruleDraftExists",
};

/**
 * 后端错误的**中文处置提示**（保留原码，但要说清"你该怎么办"）。
 *
 * ⚠️ 未知错误码返回空串（不编造原因）⇒ 只回显后端原文。
 */
export function errorHintFor(
  code: string | undefined,
  status: number | undefined,
  t: Translate,
): string {
  if (code && ERROR_HINT_CODES[code]) {
    return t(ERROR_HINT_CODES[code]);
  }
  if (status === 403) return t("ontologyModeling.errorHint.forbidden");
  if (status === 409) return t("ontologyModeling.errorHint.conflict");
  return "";
}
