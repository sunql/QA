/** 草稿管理页的纯逻辑辅助：枚举中文标签键、分组、错误脱敏与提取。 */

import type { KnowledgeDraftItem } from "../../../api/knowledgeDrafts";

/** 固定分组顺序（四个变更对象类型）。 */
export const DRAFT_KIND_ORDER = [
  "CLASS",
  "PROPERTY",
  "DOCUMENT_RELATION",
  "SEMANTIC_RELATION",
] as const;

/** 状态列表（页面上用于筛选与中文标签）。 */
export const DRAFT_STATUSES = [
  "DRAFT",
  "APPROVED",
  "PUBLISHING",
  "PUBLISHED",
  "REJECTED",
  "REVOKED",
] as const;

export const DRAFT_SOURCE_TYPES = ["AI_MODELING", "TEMPLATE_IMPORT"] as const;

/** 枚举 → i18n 键（未知取值由调用方回退显示原值）。 */
export function statusLabelKey(status: string): string {
  return `ontologyDrafts.status.${status}`;
}

export function statusHintKey(status: string): string {
  return `ontologyDrafts.statusHint.${status}`;
}

export function kindLabelKey(kind: string): string {
  return `ontologyDrafts.kind.${kind}`;
}

export function operationLabelKey(operation: string): string {
  return `ontologyDrafts.operation.${operation}`;
}

export function sourceLabelKey(sourceType: string | null | undefined): string {
  return sourceType
    ? `ontologyDrafts.sourceType.${sourceType}`
    : "ontologyDrafts.sourceType.UNKNOWN";
}

/** 状态 → 该状态允许的动作键（页面按钮据此启用/禁用 + 给禁用原因）。 */
export function allowedActionsFor(
  status: string,
  isAdmin: boolean,
): string[] {
  const read = ["view", "preflight"];
  if (!isAdmin) return read;
  switch (status) {
    case "DRAFT":
      return [...read, "approve", "reject", "revoke"];
    case "APPROVED":
      return [...read, "reject", "revoke", "publish"];
    case "PUBLISHING":
      return ["view", "refresh"];
    case "PUBLISHED":
      return ["view", "projections", "locateRelease"];
    case "REJECTED":
    case "REVOKED":
      return ["view"];
    default:
      return read;
  }
}

/** 列表「允许操作」列的一行说明（中文标签由调用方翻译）。 */
export function actionSummaryKeys(status: string, isAdmin: boolean): string[] {
  const actions = allowedActionsFor(status, isAdmin);
  const keyOf: Record<string, string> = {
    view: "ontologyDrafts.actions.view",
    preflight: "ontologyDrafts.actions.preflight",
    approve: "ontologyDrafts.actions.approve",
    reject: "ontologyDrafts.actions.reject",
    revoke: "ontologyDrafts.actions.revoke",
    publish: "ontologyDrafts.actions.publish",
    refresh: "ontologyDrafts.actions.refresh",
    projections: "ontologyDrafts.actions.projections",
    locateRelease: "ontologyDrafts.actions.locateRelease",
  };
  return actions.map((action) => keyOf[action] ?? action);
}

export interface DraftItemGroup {
  kind: string;
  items: KnowledgeDraftItem[];
}

/** 按 CLASS / PROPERTY / DOCUMENT_RELATION / SEMANTIC_RELATION 分组（未知类型追加在后）。 */
export function groupDraftItems(items: KnowledgeDraftItem[]): DraftItemGroup[] {
  const buckets = new Map<string, KnowledgeDraftItem[]>();
  for (const kind of DRAFT_KIND_ORDER) buckets.set(kind, []);
  for (const item of items) {
    const list = buckets.get(item.kind);
    if (list) list.push(item);
    else buckets.set(item.kind, [item]);
  }
  return Array.from(buckets.entries())
    .filter(([, list]) => list.length > 0)
    .map(([kind, list]) => ({
      kind,
      items: [...list].sort((a, b) => a.itemOrder - b.itemOrder),
    }));
}

export interface DraftErrorInfo {
  status: number;
  code: string;
  message: string;
  field: string | null;
}

/** 从 AppError / 任意异常提取状态码、业务码、文案与字段（422 定位）。 */
export function extractDraftError(error: unknown): DraftErrorInfo {
  const candidate = (error ?? {}) as {
    status?: unknown;
    code?: unknown;
    message?: unknown;
    details?: unknown;
    response?: { status?: unknown; data?: { error?: unknown; details?: unknown } };
  };
  const status =
    typeof candidate.status === "number"
      ? candidate.status
      : typeof candidate.response?.status === "number"
        ? candidate.response.status
        : 0;
  const message =
    typeof candidate.message === "string" && candidate.message
      ? candidate.message
      : "请求失败";
  const detailsObj =
    (candidate.details as { field?: unknown; errors?: unknown; code?: unknown } | undefined) ??
    (candidate.response?.data?.details as
      | { field?: unknown; errors?: unknown; code?: unknown }
      | undefined);
  const code =
    typeof candidate.code === "string" && candidate.code !== "UNKNOWN"
      ? candidate.code
      : typeof detailsObj?.code === "string"
        ? detailsObj.code
        : "";
  const field = readField(detailsObj);
  return { status, code, message, field };
}

function readField(
  details: { field?: unknown; errors?: unknown } | undefined,
): string | null {
  if (!details) return null;
  if (typeof details.field === "string" && details.field) return details.field;
  const errors = details.errors;
  if (Array.isArray(errors) && errors.length > 0) {
    const first = errors[0] as { field?: unknown; loc?: unknown };
    if (typeof first.field === "string" && first.field) return first.field;
    if (Array.isArray(first.loc) && first.loc.length > 0) {
      return String(first.loc[first.loc.length - 1]);
    }
  }
  return null;
}

/** 错误文本脱敏：截断 + 掩盖凭据片段（投影 lastError 展示前必过）。 */
export function sanitizeProjectionError(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const masked = raw
    .replace(/(password|passwd|token|secret|api[_-]?key)\s*[=:]\s*[^\s,;]+/gi, "$1=***")
    .replace(/:\/\/[^/\s:@]+:[^/\s@]+@/g, "://***:***@")
    .replace(/\s+/g, " ")
    .trim();
  return masked.length > 160 ? `${masked.slice(0, 160)}…` : masked;
}
