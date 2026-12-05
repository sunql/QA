/** 合同条款候选复核 API 客户端（批 4a Task 5 后端契约）。
 *
 * 后端（`app/api/v1/contract_clauses.py`，前缀 `/api/v1/contract-clauses`）：
 * - `GET  /contract-clauses`              候选分页（admin-only）
 * - `POST /contract-clauses/{id}/review`  复核决策（admin-only）
 *
 * 整组 **admin-only**：非 admin 的 GET 直接 403（页面据此显示无权限提示）。
 */

import { httpClient } from "./client";
import type {
  ContractClauseCandidate,
  ContractClauseCandidatePage,
  ContractClauseReviewPayload,
  ContractClauseStatus,
} from "../types/contractClause";

const BASE = "/contract-clauses";

export interface ListContractClausesParams {
  status?: ContractClauseStatus;
  catalogId?: number;
  versionId?: number;
  limit?: number;
  offset?: number;
}

/** 候选分页（服务端分页；`status` 省略 = 全部五态）。 */
export async function listContractClauses(
  params: ListContractClausesParams = {},
): Promise<ContractClauseCandidatePage> {
  const res = await httpClient.get<ContractClauseCandidatePage>(BASE, {
    params: {
      status: params.status || undefined,
      catalogId: params.catalogId,
      versionId: params.versionId,
      limit: params.limit ?? 20,
      offset: params.offset ?? 0,
    },
    // 403 是「非 admin 正常访问」的业务信号：由页面显示行内提示，不弹全局 toast。
    silentErrors: true,
  });
  return res.data;
}

/** 复核决策（ACCEPT 发布入图 / REJECT 不入图），返回更新后的候选行。 */
export async function reviewContractClause(
  id: number,
  payload: ContractClauseReviewPayload,
): Promise<ContractClauseCandidate> {
  const res = await httpClient.post<ContractClauseCandidate>(
    `${BASE}/${id}/review`,
    payload,
  );
  return res.data;
}
