/** ONT-08 · AI 辅助本体建模的 API 客户端。
 *
 * 后端契约（`app/api/v1/ontology_modeling.py`，前缀 `/api/v1/ontology-modeling`）：
 * - `POST /runs`                                  发起一次建模提取（**按授权选表/文档**）
 * - `GET  /runs`                                  运行列表
 * - `GET  /candidates`                            候选列表（含**四件套溯源**）
 * - `GET  /candidates/{id}`                       候选详情
 * - `GET  /candidates/{id}/events`                处置流水（**驳回历史可查**）
 * - `POST /candidates/{id}/accept`                接受（**只生成草稿**）
 * - `POST /candidates/{id}/modify`                修改后接受（仍只生成草稿）
 * - `POST /candidates/{id}/merge`                 合并到另一个目标键
 * - `POST /candidates/{id}/reject`                驳回（**保留历史**）
 * - `GET  /baseline`                              效果基线（候选 vs **固定真值**）
 *
 * 口径（必须与后端一致，前端不得自己解释）：
 * - **接受 / 修改只生成草稿** ⇒ 生效本体在发布前**一个字都不变**；
 * - **无来源候选**（`status=INVALID`）**不可采纳** ⇒ 前端直接不给「接受」按钮；
 * - **关系候选**接 C1 的 `SEMANTIC_RELATION` 草稿类型（V1.5.2）⇒ 可落草稿；
 * - **规则候选**交 RULE-01 审阅（B2 契约未合入时 409 `ONT08_EDIT_NOT_DRAFTABLE`）。
 *
 * ⚠️ **全部端点都带 `silentErrors`**：错误**一律由页面自己分流**
 * （建模页已有「处置失败 + 你该怎么办」提示与「需要管理员权限」显式提示）
 * ⇒ 拦截器**不再弹全局 toast**（否则同一次失败弹两条、且一条只有原始码）。
 */

import { httpClient } from "./client";

const BASE = "/ontology-modeling";

/** 候选类型（与后端 `modeling_candidate.candidate_type` 同口径）。 */
export type ModelingCandidateType =
  | "OBJECT"
  | "PROPERTY"
  | "RELATION"
  | "TERM"
  | "METRIC_LINK"
  | "DESCRIPTION"
  | "RULE";

/** 候选状态。 */
export type ModelingCandidateStatus =
  | "PROPOSED"
  | "INVALID"
  | "ACCEPTED"
  | "MODIFIED"
  | "MERGED"
  | "REJECTED"
  | "VOID";

/** 来源坐标（**只有标识**，无原文）。 */
export interface ModelingSourceRef {
  kind?: string;
  sourceId?: number;
  tableName?: string;
  columnName?: string;
  documentId?: string;
  documentVersion?: string;
}

/** 冲突条目（与既有本体 / 授权边界的抵触点）。 */
export interface ModelingConflict {
  code?: string;
  message?: string;
}

/** 相似对象（可能重复的既有对象）。 */
export interface ModelingSimilarObject {
  objectKey?: string;
  name?: string;
  note?: string;
}

export interface ModelingRun {
  id: number;
  scopeKey: string;
  status: string;
  sourceIds: unknown[];
  tableNames: unknown[];
  documentIds: unknown[];
  modelVersion: string | null;
  promptVersion: string | null;
  promptTokens: number;
  completionTokens: number;
  cost: number;
  elapsedMs: number;
  errorDetail: string | null;
  createdBy: string | null;
  createdTime: string | null;
}

/** 一条候选（含**四件套溯源**）。 */
export interface ModelingCandidate {
  id: number;
  runId: number;
  scopeKey: string;
  candidateType: ModelingCandidateType;
  targetKey: string;
  payload: Record<string, unknown>;
  /** **理由**（为什么提它）。 */
  reason: string;
  /** **来源**（坐标；无原文）。 */
  sourceRefs: ModelingSourceRef[];
  /** **冲突**。 */
  conflicts: ModelingConflict[];
  /** **相似对象**。 */
  similarObjects: ModelingSimilarObject[];
  confidence: number | null;
  status: ModelingCandidateStatus;
  invalidReason: string | null;
  decisionNote: string | null;
  decidedBy: string | null;
  decidedTime: string | null;
  /** 目标草稿号（接受后 ⇒ **只生成草稿**，生效版不变）。 */
  draftRef: string | null;
  mergedInto: string | null;
  revisionCount: number;
}

/** 一条处置流水（**驳回历史可查**）。 */
export interface ModelingCandidateEvent {
  id: number;
  candidateId: number;
  action: string;
  actor: string;
  note: string | null;
  draftRef: string | null;
  snapshot: Record<string, unknown>;
  createdTime: string | null;
}

/** 一次处置的结果。 */
export interface ModelingReviewResult {
  candidateId: number;
  status: ModelingCandidateStatus;
  draftRef: string | null;
  note: string | null;
}

/** 按类型拆分的基线指标。 */
export interface ModelingBaselineByType {
  candidateType: string;
  recommended: number;
  correct: number;
  missed: number;
  falsePositive: number;
}

/** 草稿项（INT-02 草稿契约 `v152-int02/1.0`）。 */
export interface KnowledgeDraftItem {
  id: number;
  itemOrder: number;
  kind: string;
  operation: string;
  targetId: number | null;
  payload: Record<string, unknown>;
  status: string;
}

/** 草稿组（按 draftKey 成组）。 */
export interface KnowledgeDraftGroup {
  draftKey: string;
  status: string;
  baseReleaseId: number | null;
  createdBy: string;
  items: KnowledgeDraftItem[];
}

/** 读回一份草稿（INT-02：`GET /api/v1/knowledge-drafts/{draftKey}`）。
 *
 * ⚠️ 只读回读 ⇒ 不发布、不改生效本体；用于「接受候选后确认草稿内容」。
 */
export async function getKnowledgeDraft(
  draftKey: string,
): Promise<KnowledgeDraftGroup> {
  const res = await httpClient.get<KnowledgeDraftGroup>(
    `/knowledge-drafts/${encodeURIComponent(draftKey)}`,
    { silentErrors: true },
  );
  return res.data;
}

/** 效果基线（**全部数字可复算**）。 */
export interface ModelingBaseline {
  truthVersion: string;
  scopeNote: string;
  byType: ModelingBaselineByType[];
  totalRecommended: number;
  totalCorrect: number;
  totalMissed: number;
  totalFalsePositive: number;
  decided: number;
  adopted: number;
  /** 无人评审 ⇒ `null`（**未知**，不是 0）。 */
  adoptionRate: number | null;
  elapsedMs: number;
}

export async function listModelingRuns(params: {
  limit?: number;
  offset?: number;
} = {}): Promise<ModelingRun[]> {
  const res = await httpClient.get<ModelingRun[]>(`${BASE}/runs`, {
    params: { limit: params.limit ?? 50, offset: params.offset ?? 0 },
    silentErrors: true,
  });
  return res.data;
}

/** 发起一次建模提取的载荷（**按授权选表 / 文档**）。 */
export interface ModelingRunCreate {
  /** 发现源 id（决定数据源 ⇒ 表授权口径）。 */
  sourceId: number;
  /** 期望建模的表（省略 / 空 ⇒ **全部有权表**）。 */
  tableNames?: string[] | null;
  /** 期望建模的文档（省略 / 空 ⇒ 不带文档）。 */
  documentIds?: string[] | null;
  /** 钉模型（省略 ⇒ 用当前启用模型）。 */
  modelId?: number | null;
}

/**
 * 发起一次建模提取（只产出候选 ⇒ **绝不写生效表、绝不发布**）。
 *
 * ⚠️ 后端 `POST /api/v1/ontology-modeling/runs` 是 **admin-only**
 * ⇒ 非管理员会拿到 403 ⇒ 前端必须把「无权」显式说出来（不能静默空列表）。
 */
export async function createModelingRun(
  payload: ModelingRunCreate,
): Promise<ModelingRun> {
  const res = await httpClient.post<ModelingRun>(`${BASE}/runs`, payload, {
    silentErrors: true,
  });
  return res.data;
}

export async function listModelingCandidates(params: {
  scopeKey?: string;
  candidateType?: string;
  status?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<ModelingCandidate[]> {
  const res = await httpClient.get<ModelingCandidate[]>(`${BASE}/candidates`, {
    params: {
      scopeKey: params.scopeKey || undefined,
      candidateType: params.candidateType || undefined,
      status: params.status || undefined,
      limit: params.limit ?? 200,
      offset: params.offset ?? 0,
    },
    silentErrors: true,
  });
  return res.data;
}

export async function listModelingCandidateEvents(
  candidateId: number,
): Promise<ModelingCandidateEvent[]> {
  const res = await httpClient.get<ModelingCandidateEvent[]>(
    `${BASE}/candidates/${candidateId}/events`,
    { silentErrors: true },
  );
  return res.data;
}

export async function getModelingBaseline(params: {
  scopeKey?: string;
} = {}): Promise<ModelingBaseline> {
  const res = await httpClient.get<ModelingBaseline>(`${BASE}/baseline`, {
    params: { scopeKey: params.scopeKey || undefined },
    silentErrors: true,
  });
  return res.data;
}

/** 接受一条候选 ⇒ **只生成草稿**（生效版不变）。 */
export async function acceptModelingCandidate(
  candidateId: number,
  payload: { note?: string | null } = {},
): Promise<ModelingReviewResult> {
  const res = await httpClient.post<ModelingReviewResult>(
    `${BASE}/candidates/${candidateId}/accept`,
    payload,
    { silentErrors: true },
  );
  return res.data;
}

/** 修改候选载荷后接受（仍**只生成草稿**）。 */
export async function modifyModelingCandidate(
  candidateId: number,
  payload: { payloadPatch: Record<string, unknown>; note?: string | null },
): Promise<ModelingReviewResult> {
  const res = await httpClient.post<ModelingReviewResult>(
    `${BASE}/candidates/${candidateId}/modify`,
    payload,
    { silentErrors: true },
  );
  return res.data;
}

/** 把候选**合并**到另一个目标键（重复对象 ⇒ 合并，不新增）。 */
export async function mergeModelingCandidate(
  candidateId: number,
  payload: { mergedIntoKey: string; note?: string | null },
): Promise<ModelingReviewResult> {
  const res = await httpClient.post<ModelingReviewResult>(
    `${BASE}/candidates/${candidateId}/merge`,
    payload,
    { silentErrors: true },
  );
  return res.data;
}

/** 驳回一条候选（**保留历史**）。 */
export async function rejectModelingCandidate(
  candidateId: number,
  payload: { note?: string | null } = {},
): Promise<ModelingReviewResult> {
  const res = await httpClient.post<ModelingReviewResult>(
    `${BASE}/candidates/${candidateId}/reject`,
    payload,
    { silentErrors: true },
  );
  return res.data;
}
