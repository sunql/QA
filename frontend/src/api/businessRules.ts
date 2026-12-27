/** V1.5.2 R13 · 规则候选转业务规则草稿（复用 B2 转换契约）。
 *
 * 后端契约（`app/api/v1/business_rules.py`，前缀 `/api/v1/business-rules`）：
 * - `POST /from-candidate/{candidateId}`（admin）
 *   ⇒ 201 `RuleCandidateReviewRead`：`{protocolVersion, candidateId, draftRef, rule}`
 *   **只生成 DRAFT 规则版本**（不审批 / 不发布 / 不写生效版 / 不写本体）。
 *
 * ⚠️ 全部带 `silentErrors`：错误由页面自己分流并给中文「怎么办」提示。
 */

import { httpClient } from "./client";

const BASE = "/business-rules";

/** 规则版本摘要（`RuleCandidateReviewRead.rule` 用到的字段）。 */
export interface RuleSetSummary {
  code: string;
  version: number;
  name: string;
  domain: string;
  status: string;
  digest?: string;
  effectiveFrom?: string | null;
  effectiveTo?: string | null;
  createdBy?: string;
  approvedBy?: string | null;
  publishedBy?: string | null;
}

/** 规则候选转审阅回执（201；只生成 DRAFT 规则版本）。 */
export interface RuleCandidateReviewResult {
  protocolVersion: string;
  candidateId: number;
  draftRef: string;
  rule: RuleSetSummary;
}

/**
 * 把 RULE 建模候选转成**业务规则草稿**（`POST /business-rules/from-candidate/{id}`）。
 *
 * 只创建 DRAFT；不写本体、不自动审批或发布。幂等由后端事务保护（重复请求 ⇒
 * 409 明确冲突 / 可回到原草稿引用）。
 */
export async function createBusinessRuleFromCandidate(
  candidateId: number,
): Promise<RuleCandidateReviewResult> {
  const res = await httpClient.post<RuleCandidateReviewResult>(
    `${BASE}/from-candidate/${candidateId}`,
    {},
    { silentErrors: true },
  );
  return res.data;
}
