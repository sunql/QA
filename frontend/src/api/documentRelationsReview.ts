/** 文档↔本体自动关联待复核 API 客户端（后端 `document_relations_review.py`）。
 *
 * - `GET  /document-relations-review?status=`  候选列表（admin-only）
 * - `POST /document-relations-review/{id}/review`  复核（accept=true 转正）
 *
 * 列表直接返回数组（不是分页信封）——与后端 `response_model=list[Read]` 一致。
 */

import { httpClient } from "./client";

const BASE = "/document-relations-review";

export type DocumentRelationCandidateStatus = "PENDING" | "ACCEPTED" | "REJECTED";

/** 候选行（后端 `DocEntityRelationCandidateRead` 的 camelCase 别名）。 */
export interface DocumentRelationCandidate {
  id: number;
  documentId: string;
  entityType: string;
  entityKey: string;
  relationType: string;
  confidence: number;
  reason: string | null;
  status: DocumentRelationCandidateStatus;
  extractedBy: string | null;
  reviewedBy: string | null;
  reviewedTime: string | null;
}

/** 候选列表（省略 status = 全量）。 */
export async function listDocumentRelationCandidates(
  status?: DocumentRelationCandidateStatus,
): Promise<DocumentRelationCandidate[]> {
  const res = await httpClient.get<DocumentRelationCandidate[]>(BASE, {
    params: { status: status || undefined },
    // 403 是「非 admin 正常访问」的业务信号：由页面显示行内提示，不弹全局 toast。
    silentErrors: true,
  });
  return res.data;
}

/** 复核：accept=true ⇒ 写生效关联并转正；false ⇒ 否决。 */
export async function reviewDocumentRelationCandidate(
  id: number,
  accept: boolean,
): Promise<DocumentRelationCandidate> {
  const res = await httpClient.post<DocumentRelationCandidate>(
    `${BASE}/${id}/review`,
    { accept },
  );
  return res.data;
}
