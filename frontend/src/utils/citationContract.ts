import type { DocQaCitation } from "../types/document";

/**
 * 引用契约收窄（2026-12-04 历史引用锁定版本 + 位置）。
 *
 * 历史端点 `GET /sessions/{sessionId}/messages` 返回的 ``citations`` 是 JSONB
 * 落库的原始 JSON（后端 DTO 为 ``list[dict] | None``，逐字透传）——落库可能来自
 * 更早版本的后端，键可能缺失。与 chartContract / agentTrace 同一哲学：**系统
 * 边界不做硬 cast**，逐项校验必填字段，不合法的项丢弃，整体不合法返回 null
 * （= 「这轮没有引用卡片」）。
 *
 * 必填字段对齐 DocQaCitation 的 v1 五字段（id/document_id/document_name/
 * chunk_text/score）；锚点字段（versionId 等）按类型收窄，缺失/形状不对时
 * 归一为 null/undefined（渲染层按 optional 容错）。
 */

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** 整数或 null（含 undefined 归 null）：bool 不算整数（typeof bool === "boolean"）。 */
function asIntOrNull(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isInteger(value)) return null;
  return value;
}

function asStringOrNull(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

function asBlockIds(value: unknown): string[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const ids = value.filter((id): id is string => typeof id === "string" && id.length > 0);
  return ids;
}

/** 单条引用收窄：必填五字段缺一即丢（wiki 形状的引用没有 document_id，天然被滤掉）。 */
function asDocQaCitation(value: unknown): DocQaCitation | null {
  if (!isRecord(value)) return null;
  if (typeof value.id !== "number") return null;
  if (typeof value.document_id !== "string" || value.document_id.length === 0) return null;
  if (typeof value.document_name !== "string") return null;
  if (typeof value.chunk_text !== "string") return null;
  if (typeof value.score !== "number") return null;
  const citation: DocQaCitation = {
    id: value.id,
    document_id: value.document_id,
    document_name: value.document_name,
    chunk_text: value.chunk_text,
    score: value.score,
  };
  // 锚点字段全部加性：缺失（旧数据）= undefined，渲染层不显示对应元素
  const versionId = asIntOrNull(value.versionId);
  if (value.versionId !== undefined && value.versionId !== null) {
    citation.versionId = versionId;
  }
  const parseRunId = asIntOrNull(value.parseRunId);
  if (value.parseRunId !== undefined && value.parseRunId !== null) {
    citation.parseRunId = parseRunId;
  }
  const pageNumber = asIntOrNull(value.pageNumber);
  if (value.pageNumber !== undefined && value.pageNumber !== null) {
    citation.pageNumber = pageNumber;
  }
  const sectionName = asStringOrNull(value.sectionName);
  if (sectionName !== null) {
    citation.sectionName = sectionName;
  }
  const paragraphNo = asIntOrNull(value.paragraphNo);
  if (value.paragraphNo !== undefined && value.paragraphNo !== null) {
    citation.paragraphNo = paragraphNo;
  }
  const blockIds = asBlockIds(value.blockIds);
  if (blockIds !== undefined) {
    citation.blockIds = blockIds;
  }
  return citation;
}

/** 引用列表收窄：非数组 ⇒ null；合法项为空 ⇒ null（按「无引用」渲染）。 */
export function asDocQaCitations(value: unknown): DocQaCitation[] | null {
  if (!Array.isArray(value)) return null;
  const citations: DocQaCitation[] = [];
  for (const raw of value) {
    const citation = asDocQaCitation(raw);
    if (citation !== null) citations.push(citation);
  }
  return citations.length > 0 ? citations : null;
}
