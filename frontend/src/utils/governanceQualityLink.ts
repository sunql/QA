/**
 * GOV-01 · V1.5.2 —— 回链参数（``gov01-quality-link/v1``）的前端**安全校验**。
 *
 * 为什么集中在这里
 * ----------------
 * 反馈页（``OpsFeedbackPanel``）↔ 质量页（``GovernanceQualityPanel`` /
 * ``GovernanceQualityIssueDetail``）双向导航只允许**站内质量路由**与**契约参数**：
 *
 * - 质量路由固定 ``/data-quality``，``tab`` 固定 ``governanceQuality``；
 * - 参数白名单：``objectKey`` / ``versionKey`` / ``executionId`` / ``caseId`` /
 *   ``issueId``（``gov01-quality-link/v1``）；``caseId`` / ``issueId`` 只接受正整数；
 * - 拒绝外域、协议相对（``//evil``）、其它协议、反斜杠、控制字符、片段（``#``）、
 *   百分号编码路径（编码绕过）、重复键、未知参数、伪造对象键（kind 不在已知集合）；
 * - 缺链接 / 非法链接 ⇒ 返回 ``null``，调用方给**安全退路**（静态质量台账入口，
 *   不带任何回链参数）⇒ 不推测 URL、不转发任意查询串。
 */

import type { GovBackLink } from "../types/governanceQuality";

/** 质量联查页**安全退路**（静态站内路由；不带任何回链参数）。 */
export const QUALITY_FALLBACK_PATH = "/data-quality?tab=governanceQuality";

/** 反馈页静态路由。 */
export const FEEDBACK_PATH = "/retrieval-evals";

const QUALITY_PATHNAME = "/data-quality";
const QUALITY_TAB = "governanceQuality";

const ALLOWED_CONTRACT_KEYS = [
  "objectKey",
  "versionKey",
  "executionId",
  "caseId",
  "issueId",
] as const;

type ContractKey = (typeof ALLOWED_CONTRACT_KEYS)[number];

/** 对象键 kind 前缀（与后端 ``ontology_object_key`` + GOV-01 扩展同口径）。 */
const KNOWN_OBJECT_KINDS = new Set([
  "class",
  "object",
  "property",
  "join",
  "relation",
  "inheritance",
  "binding",
  "document",
  "metric",
  "answer",
]);

const MAX_RAW_PATH_LENGTH = 2048;
const MAX_LENGTHS: Record<ContractKey, number> = {
  objectKey: 200,
  versionKey: 64,
  executionId: 64,
  caseId: 18,
  issueId: 18,
};

/** 安全值字符集：字母 / 数字（含中文）/ 下划线 / 点 / 冒号 / 连字符，按参数再细分。 */
const SAFE_OBJECT_KEY = /^[\p{L}\p{N}_.:/\-#]+$/u;
const SAFE_VERSION_KEY = /^[\p{L}\p{N}_.:\-#]+$/u;
const SAFE_EXECUTION_ID = /^[\p{L}\p{N}_.:\-]+$/u;
const POSITIVE_INT = /^\d{1,18}$/;
const CONTROL_OR_SPACE = /[\u0000-\u001f\u007f\s]/;
const SCHEME_PREFIX = /^[A-Za-z][A-Za-z0-9+.-]*:/;

/** 质量页 URL 里允许出现的键（``tab`` + 契约参数）。 */
const ALLOWED_PAGE_KEYS = new Set<string>(["tab", ...ALLOWED_CONTRACT_KEYS]);

export interface QualityBackLinkParams {
  objectKey?: string;
  versionKey?: string;
  caseId?: string;
  issueId?: number;
  /** 出现非法 / 未知参数 ⇒ 整组回链参数作废（不转发任意查询串）。 */
  rejected: boolean;
}

function decodeValue(rawValue: string): string | null {
  try {
    return decodeURIComponent(rawValue.replace(/\+/g, " "));
  } catch {
    return null;
  }
}

function parseQuery(rawQuery: string): Map<string, string> | null {
  const parsed = new Map<string, string>();
  for (const segment of rawQuery.split("&")) {
    if (!segment) return null;
    const eq = segment.indexOf("=");
    if (eq <= 0) return null;
    const rawKey = segment.slice(0, eq);
    // 键不接受百分号编码 / 非字母（防编码绕过与重复键歧义）。
    if (!/^[A-Za-z]+$/.test(rawKey)) return null;
    if (parsed.has(rawKey)) return null;
    const value = decodeValue(segment.slice(eq + 1));
    if (value === null) return null;
    parsed.set(rawKey, value);
  }
  return parsed;
}

function isValidPositiveInt(value: string): boolean {
  return POSITIVE_INT.test(value) && Number(value) > 0 && Number.isSafeInteger(Number(value));
}

function isValidContractValue(key: ContractKey, value: string): boolean {
  if (!value || value.length > MAX_LENGTHS[key]) return false;
  if (CONTROL_OR_SPACE.test(value)) return false;
  // 编码绕过 / 路径注入：解码后不得再含百分号或协议相对片段。
  if (value.includes("%") || value.includes("//") || value.includes("\\")) return false;
  switch (key) {
    case "caseId":
    case "issueId":
      return isValidPositiveInt(value);
    case "objectKey": {
      if (!SAFE_OBJECT_KEY.test(value)) return false;
      const separator = value.indexOf(":");
      if (separator <= 0) return false;
      return KNOWN_OBJECT_KINDS.has(value.slice(0, separator));
    }
    case "versionKey":
      return SAFE_VERSION_KEY.test(value);
    case "executionId":
      return SAFE_EXECUTION_ID.test(value);
  }
}

/**
 * 校验并重建 ``gov01-quality-link/v1`` 的 ``path``。
 *
 * @returns 规范化后的站内路径；任何越界 / 非法 ⇒ ``null``（不导航、不猜 URL）。
 */
export function buildSafeQualityLink(rawPath: string | null | undefined): string | null {
  if (typeof rawPath !== "string") return null;
  const raw = rawPath.trim();
  if (!raw || raw.length > MAX_RAW_PATH_LENGTH) return null;
  if (raw.startsWith("//") || raw.includes("\\")) return null;
  if (CONTROL_OR_SPACE.test(raw)) return null;
  if (SCHEME_PREFIX.test(raw)) return null;
  if (raw.includes("#")) return null;
  const queryIndex = raw.indexOf("?");
  if (queryIndex <= 0) return null;
  const pathname = raw.slice(0, queryIndex);
  const rawQuery = raw.slice(queryIndex + 1);
  // 路径必须逐字相同，且不接受百分号编码（防 /%2e%2e/、%2f%2f 之类的编码绕过）。
  if (pathname !== QUALITY_PATHNAME || pathname.includes("%")) return null;
  if (rawQuery.includes("?")) return null;
  const parsed = parseQuery(rawQuery);
  if (!parsed) return null;
  if (parsed.get("tab") !== QUALITY_TAB) return null;
  for (const key of parsed.keys()) {
    if (!ALLOWED_PAGE_KEYS.has(key)) return null;
  }
  const sanitized = new URLSearchParams();
  sanitized.set("tab", QUALITY_TAB);
  for (const key of ALLOWED_CONTRACT_KEYS) {
    const value = parsed.get(key);
    if (value === undefined) continue;
    if (!isValidContractValue(key, value)) return null;
    sanitized.set(key, value);
  }
  return `${QUALITY_PATHNAME}?${sanitized.toString()}`;
}

/**
 * 在**已授权**回链的基础上附加 ``issueId``（仍仅允许契约参数；无回链 ⇒ ``null``，不推断）。
 */
export function buildIssueDetailLink(
  backLink: GovBackLink | null | undefined,
  issueId: number,
): string | null {
  if (!Number.isSafeInteger(issueId) || issueId <= 0) return null;
  const safePath = buildSafeQualityLink(backLink?.path);
  if (!safePath) return null;
  const params = new URLSearchParams(safePath.slice(safePath.indexOf("?") + 1));
  params.set("issueId", String(issueId));
  return `${QUALITY_PATHNAME}?${params.toString()}`;
}

/** 反馈页返回路径（只接受正整数案件号；否则 ``null``）。 */
export function buildFeedbackReturnPath(
  caseId: number | string | null | undefined,
): string | null {
  if (caseId === null || caseId === undefined) return null;
  const raw = String(caseId).trim();
  if (!isValidPositiveInt(raw)) return null;
  return `${FEEDBACK_PATH}?caseId=${Number(raw)}`;
}

/** 解析 ``?caseId=`` 深链参数（非正整数 ⇒ ``null``）。 */
export function parseCaseIdParam(raw: string | null | undefined): number | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!isValidPositiveInt(trimmed)) return null;
  return Number(trimmed);
}

/**
 * 清洗质量页 URL 上的回链参数（只认白名单键；任一非法 / 未知键 ⇒ 整组作废）。
 */
export function sanitizeQualityBackLinkParams(
  searchParams: URLSearchParams,
): QualityBackLinkParams {
  const result: QualityBackLinkParams = { rejected: false };
  const keys = Array.from(searchParams.keys());
  const hasUnknown = keys.some((key) => !ALLOWED_PAGE_KEYS.has(key));
  const hasDuplicate = keys.length !== new Set(keys).size;
  const rawObjectKey = searchParams.get("objectKey");
  const rawVersionKey = searchParams.get("versionKey");
  const rawCaseId = searchParams.get("caseId");
  const rawIssueId = searchParams.get("issueId");
  if (hasUnknown || hasDuplicate) {
    return { rejected: true };
  }
  if (rawObjectKey !== null) {
    if (!isValidContractValue("objectKey", rawObjectKey)) {
      return { rejected: true };
    }
    result.objectKey = rawObjectKey;
  }
  if (rawVersionKey !== null) {
    if (!isValidContractValue("versionKey", rawVersionKey)) {
      return { rejected: true };
    }
    result.versionKey = rawVersionKey;
  }
  if (rawCaseId !== null) {
    if (!isValidContractValue("caseId", rawCaseId)) {
      return { rejected: true };
    }
    result.caseId = String(Number(rawCaseId));
  }
  if (rawIssueId !== null) {
    if (!isValidContractValue("issueId", rawIssueId)) {
      return { rejected: true };
    }
    result.issueId = Number(rawIssueId);
  }
  return result;
}

/** 判定关联是否**已确认**（POSSIBLE 或未过 versionMatch 一律不算）。 */
export function isConfirmedFeedbackLink(link: {
  relation?: string | null;
  versionMatch?: boolean | null;
}): boolean {
  return link.relation === "CONFIRMED" && link.versionMatch === true;
}
