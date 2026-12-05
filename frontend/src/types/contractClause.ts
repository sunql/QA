/** 合同条款候选（批 4a 图谱试点）前端类型。
 *
 * 字段名与后端 `ContractClauseCandidateRead` 的 camelCase JSON 别名叫法一致
 * （后端 DTO 见 `backend/app/domain/contract_clause_schemas.py`）。
 */

/** 候选五态（与后端迁移 0192 的 CHECK 一致）。 */
export type ContractClauseStatus =
  | "CANDIDATE"
  | "NEEDS_EVIDENCE"
  | "ACCEPTED"
  | "REJECTED"
  | "MERGED";

/** 复核决策（后端 `ContractClauseReviewRequest.decision` 的 Literal）。 */
export type ContractClauseDecision = "ACCEPT" | "REJECT";

/**
 * 证据锚点引用。
 *
 * ⚠️ 后端在 `evidence_refs` 里**手写**了这些 camelCase 键（不是 pydantic 别名），
 * `documentId` 才是 `/documents/{key}/source` 要的业务编号（DOC-xxx）；
 * 候选行顶层的 `catalogId` 只是自增主键（虽然 /source 也认数字，但优先用业务编号）。
 */
export interface ContractClauseEvidenceRef {
  documentId?: string;
  versionId?: number;
  parseRunId?: number;
  pageNumber?: number | null;
  blockIds?: string[];
}

/** 一行抽取候选（含锚点 / 证据 / 四眼字段）。 */
export interface ContractClauseCandidate {
  id: number;
  catalogId: number;
  versionId: number;
  status: ContractClauseStatus;
  clauseNo: string | null;
  clauseType: string;
  title: string;
  content: string;
  amount: string | null;
  effectiveDate: string | null;
  counterparty: string | null;
  pageNumber: number | null;
  /** 后端为 `list[Any]`：前端只透传、不消费，保持 unknown 数组。 */
  blockIds: unknown[];
  confidence: number | null;
  llmModel: string;
  evidenceRefs: ContractClauseEvidenceRef[];
  extractedBy: string | null;
  reviewedBy: string | null;
  reviewedTime: string | null;
  contentHash: string;
  createdTime: string;
  updatedTime: string;
}

/** 候选分页信封（与后端 `ContractClauseCandidatePage` 一致）。 */
export interface ContractClauseCandidatePage {
  rows: ContractClauseCandidate[];
  total: number;
}

/** 复核请求体（`note` 仅入审计）。 */
export interface ContractClauseReviewPayload {
  decision: ContractClauseDecision;
  note?: string | null;
}
