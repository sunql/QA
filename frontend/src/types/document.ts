/** Phase 5.1/5.2 Document Catalog + RAG 类型契约。
 *
 * 与后端 DocumentRead / DocumentCreate / DocumentUpdate / DocEntityRelationCreate /
 * DocEntityRelationRead 1:1 对齐（camelCase）。
 */

import type { EntityType } from "./entityMapping";

// ---------------------------------------------------------------------------
// Enums
// ---------------------------------------------------------------------------

/** 文档类型。 */
export type DocumentType =
  | "CONTRACT"
  | "8D_REPORT"
  | "AUDIT_REPORT"
  | "SPEC"
  | "SOP"
  | "QUALITY_AGREEMENT"
  | "INSPECTION_SPEC"
  | "REMEDIATION_REPORT"
  | "PURCHASE_SPEC"
  | "MEETING_MINUTES"
  | "SAFETY_SHEET"
  | "OTHER";

/**
 * 文档类型**降级兜底常量**（12 项）。
 *
 * ⚠️ 2026-12-02 起，运行时 SSOT 是**字典表** `system_dictionary_item`
 * （`dict_type='DOCUMENT_TYPE'`）—— 前端下拉走 `useDictionaryItems("DOCUMENT_TYPE", …)`，
 * 本常量仅在字典**读取失败**时降级使用，保证下拉不为空。
 * 与后端种子 SSOT（`backend/app/domain/dictionary_seed.py`）逐字一致
 * （守卫：`frontend/src/tests/dictionarySeedConsistency.test.ts`）。
 */
export const DOCUMENT_TYPE_FALLBACK_OPTIONS: { value: DocumentType; label: string }[] = [
  { value: "CONTRACT", label: "合同" },
  { value: "8D_REPORT", label: "8D 报告" },
  { value: "AUDIT_REPORT", label: "审计报告" },
  { value: "SPEC", label: "规格书" },
  { value: "SOP", label: "SOP" },
  { value: "QUALITY_AGREEMENT", label: "质量协议" },
  { value: "INSPECTION_SPEC", label: "检验规范" },
  { value: "REMEDIATION_REPORT", label: "整改报告" },
  { value: "PURCHASE_SPEC", label: "采购规格" },
  { value: "MEETING_MINUTES", label: "会议纪要" },
  { value: "SAFETY_SHEET", label: "安全数据表" },
  { value: "OTHER", label: "其他" },
];

/** 既有消费点的兼容别名（后续批次再统一迁移到 FALLBACK 命名）。 */
export const DOCUMENT_TYPE_OPTIONS = DOCUMENT_TYPE_FALLBACK_OPTIONS;

/** 文档状态。 */
export type DocumentStatus = "ACTIVE" | "EXPIRED";

export const DOCUMENT_STATUS_OPTIONS: { value: DocumentStatus; label: string }[] = [
  { value: "ACTIVE", label: "有效" },
  { value: "EXPIRED", label: "已失效" },
];

/** 安全级别。 */
export type DocumentSecurityLevel = "L1" | "L2" | "L3";

export const DOCUMENT_SECURITY_OPTIONS: { value: DocumentSecurityLevel; label: string }[] = [
  { value: "L1", label: "L1（公开）" },
  { value: "L2", label: "L2（内部）" },
  { value: "L3", label: "L3（机密）" },
];

/** 文档-实体关联类型。 */
export type DocEntityRelationType =
  | "CONTRACT"
  | "8D_REPORT"
  | "AUDIT_REPORT"
  | "SPEC"
  | "SOP"
  | "QUALITY_AGREEMENT"
  | "INSPECTION_SPEC"
  | "REMEDIATION_REPORT"
  | "OTHER";

export const DOC_RELATION_TYPE_OPTIONS: { value: DocEntityRelationType; label: string }[] = [
  { value: "CONTRACT", label: "合同" },
  { value: "8D_REPORT", label: "8D 报告" },
  { value: "AUDIT_REPORT", label: "审计报告" },
  { value: "SPEC", label: "规格书" },
  { value: "SOP", label: "SOP" },
  { value: "QUALITY_AGREEMENT", label: "质量协议" },
  { value: "INSPECTION_SPEC", label: "检验规范" },
  { value: "REMEDIATION_REPORT", label: "整改报告" },
  { value: "OTHER", label: "其他" },
];

// ---------------------------------------------------------------------------
// Document
// ---------------------------------------------------------------------------

export interface DocumentRead {
  id: number;
  documentId: string;
  documentName: string;
  documentType: DocumentType;
  version: string;
  status: DocumentStatus;
  owner: string | null;
  effectiveDate: string | null;
  securityLevel: DocumentSecurityLevel;
  storageUrl: string | null;
  contentHash: string | null;
  /** 上传时的真实 MIME（0163） */
  mimeType: string | null;
  /** 字节数（0163） */
  fileSize: number | null;
  /** 预览类别（0163）：TEXT/MARKDOWN/HTML/PDF/OFFICE/IMAGE */
  previewKind: string | null;
  /** 最近一次向量化完成时间（0163）；null = 未向量化 */
  vectorizedAt: string | null;
  /** AI 上下文开关（0165，人工）：false ⇒ 不参与知识检索 / LLM 注入 */
  aiContextEnabled?: boolean;
  /** 关闭原因 */
  aiContextNote?: string | null;
  createdTime: string;
  updatedTime: string;
}

export interface DocumentCreate {
  documentId: string;
  documentName: string;
  documentType: DocumentType;
  version?: string;
  owner?: string;
  effectiveDate?: string;
  securityLevel?: DocumentSecurityLevel;
}

export interface DocumentUpdate {
  documentName?: string;
  documentType?: DocumentType;
  version?: string;
  status?: DocumentStatus;
  owner?: string;
  effectiveDate?: string;
  securityLevel?: string;
  /** AI 上下文开关（人工）：false ⇒ 不参与知识检索 / LLM 注入 */
  aiContextEnabled?: boolean;
  /** 关闭原因（给下一个人看） */
  aiContextNote?: string | null;
}

// ---------------------------------------------------------------------------
// Document-Entity Relation
// ---------------------------------------------------------------------------

export interface DocEntityRelationRead {
  id: number;
  documentId: string;
  entityType: EntityType;
  /** 关联目标的键（字符串：编码 / 类名 / 指标名 / `类名.属性名`） */
  entityKey: string;
  relationType: DocEntityRelationType;
}

export interface DocEntityRelationCreate {
  documentId: string;
  entityType: EntityType;
  /** 关联目标的键：业务对象编码（D135）/ 类名 / 指标名 / `类名.属性名` */
  entityKey: string;
  relationType?: DocEntityRelationType;
}

// ---------------------------------------------------------------------------
// RAG Search
// ---------------------------------------------------------------------------

export interface RagSearchResult {
  document_id: string;
  document_name: string;
  chunk_text: string;
  score: number;
}

export interface RagSearchResponse {
  query: string;
  results: RagSearchResult[];
}

// ---------------------------------------------------------------------------
// Doc-Qa (documents-knowledge-qa, Task 7)
// ---------------------------------------------------------------------------

export interface DocQaCitation {
  id: number;
  document_id: string;
  document_name: string;
  chunk_text: string;
  score: number;
  // ---- 引用锚点（2026-12-04 历史引用锁定版本 + 位置；后端加性字段）----
  // 全 optional：旧存量 citations JSONB / v1 检索态没有这些键（undefined 容错）；
  // v1 态时 versionId/parseRunId 为 null、blockIds 为 []，定位字段仍可用。
  // 键名是 **camelCase**（后端 buildCitationAnchor 输出），与上面 snake_case 原字段
  // 形成「混合键名契约」——JSONB 存的本体即此形状，SSE 帧逐字同源。
  versionId?: number | null;
  parseRunId?: number | null;
  pageNumber?: number | null;
  sectionName?: string | null;
  paragraphNo?: number | null;
  blockIds?: string[];
}

/** 文档图片对象（批 4b T6）：引用卡片「含图」用。
 *
 * ``mediaUrl`` 仅在图片字节可用时非 null；它要 Bearer 保护 ⇒ 不能裸用作
 * ``<img src>``，前端走 `fetchImageBlob` 取 blob 再打开。
 */
export interface DocumentImageObject {
  id: number;
  pageNumber: number;
  sourceKind: string;
  bbox: number[] | null;
  ocrText: string | null;
  mediaUrl: string | null;
}

export type DocQaSseEvent =
  | { kind: "meta"; intent: "doc_qa" }
  | { kind: "citations"; citations: DocQaCitation[] }
  | { kind: "token"; content: string }
  | { kind: "done"; tokensUsed: number; cost: number; modelName: string | null }
  | { kind: "error"; error: string; errorType: string };

export interface DocQaRequestPayload {
  sessionId: string;
  question: string;
  topK?: number;
  securityLevel?: string;
  documentType?: string;
  modelId?: number;
}
