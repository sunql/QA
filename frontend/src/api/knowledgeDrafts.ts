/** 知识草稿统一客户端（V1.5.2 C5 · ONT-10）。
 *
 * 后端前缀 ``/api/v1/knowledge-drafts``（C1 · INT-02 契约，统一 camelCase）：
 * - ``GET  /knowledge-drafts``                       列表（limit 默认 50 / 上限 200；offset 0；按草稿键倒序；可选 releaseId 精确过滤）
 * - ``GET  /knowledge-drafts/{draftKey}``            详情（完整键回读，禁止截断）
 * - ``POST /knowledge-drafts/preflight``             统一预检（零写入；只映射 kind/operation/targetId/payload/baseDigest）
 * - ``POST /knowledge-drafts/{draftKey}/approve``    批准（绑定候选摘要）
 * - ``POST /knowledge-drafts/{draftKey}/reject``     驳回（保留历史）
 * - ``POST /knowledge-drafts/{draftKey}/revoke``     整批撤销（保留历史）
 * - ``POST /knowledge-drafts/{draftKey}/publish``    显式发布（体 ``{version}``）
 * - ``GET  /knowledge-drafts/releases/{id}/projections``         投影状态
 * - ``POST /knowledge-drafts/releases/{id}/projections/replay``  仅重放指定目标
 *
 * ⚠️ 旧导出兼容：``ontologyModeling.getKnowledgeDraft`` 与
 * ``ontologyCanvas.getCanvasDraft`` 都委托到本模块（请求与类型收敛到一处）。
 * ⚠️ 权限由后端兜底：读/预检登录即可；写/批准/驳回/撤销/发布/重放为 admin。
 */

import { httpClient } from "./client";

const BASE = "/knowledge-drafts";

/** 投影目标（固定顺序；前端展示“缺项”时按此顺序核对）。 */
export const DRAFT_PROJECTION_TARGETS = [
  "DOCUMENT_RELATION",
  "SEMANTIC_RELATION",
  "GRAPH",
  "VECTOR",
] as const;

export interface KnowledgeDraftItem {
  id: number;
  itemOrder: number;
  kind: string;
  operation: string;
  targetId: number | null;
  payload: Record<string, unknown>;
  baseDigest?: string;
  baseReleaseId?: number | null;
  candidateDigest?: string | null;
  status: string;
  createdBy?: string;
  reviewedBy?: string | null;
  publishedAt?: string | null;
}

/** 草稿组（新增读字段均为可选 ⇒ 兼容旧响应与旧测试夹具）。 */
export interface KnowledgeDraftGroup {
  draftKey: string;
  status: string;
  baseReleaseId: number | null;
  createdBy: string;
  items: KnowledgeDraftItem[];
  /** 发布产物的真实归属（≠ baseReleaseId；历史/未发布 ⇒ null）。 */
  releaseId?: number | null;
  /** 组内发布归属不一致（多值/空值混存）⇒ 告警，不自动挑最大值。 */
  releaseIdConflict?: boolean;
  createdTime?: string | null;
  sourceType?: string | null;
  sourceRef?: string | null;
}

/** 预检输入项（只允许这五个字段；禁止回传整份读取信封）。 */
export interface DraftPreflightItem {
  kind: string;
  operation: string;
  targetId?: number | null;
  payload: Record<string, unknown>;
  baseDigest?: string | null;
}

export interface DraftPreflightIssue {
  code: string;
  message: string;
  severity: string;
  field?: string | null;
  fixHint?: string | null;
  itemOrder?: number | null;
  targetKind?: string | null;
  details?: Record<string, unknown> | null;
}

export interface DraftPreflightResult {
  protocolVersion: string;
  ok: boolean;
  issues: DraftPreflightIssue[];
}

export interface DraftProjection {
  target: string;
  status: string;
  attempts?: number;
  lastError?: string | null;
  sourceDigest?: string | null;
  objectKeys?: string[];
}

export interface DraftPublishResult {
  draftKey: string;
  releaseId: number;
  version: string;
  manifestHash: string;
  previousReleaseId: number | null;
  projections: DraftProjection[];
}

export interface DraftRequestOptions {
  signal?: AbortSignal;
  silentErrors?: boolean;
}

interface RequestConfig {
  signal?: AbortSignal;
  silentErrors?: boolean;
  params?: Record<string, string | number>;
}

function buildConfig(options?: DraftRequestOptions): RequestConfig | undefined {
  if (!options) return undefined;
  const config: RequestConfig = {};
  if (options.signal) config.signal = options.signal;
  if (options.silentErrors) config.silentErrors = true;
  return Object.keys(config).length > 0 ? config : undefined;
}

async function getJson<T>(
  url: string,
  options?: DraftRequestOptions,
): Promise<T> {
  const config = buildConfig(options);
  const res = config
    ? await httpClient.get<T>(url, config)
    : await httpClient.get<T>(url);
  return res.data;
}

async function postJson<T>(
  url: string,
  body?: Record<string, unknown>,
  options?: DraftRequestOptions,
  params?: Record<string, string>,
): Promise<T> {
  const config: RequestConfig = { ...(buildConfig(options) ?? {}) };
  if (params) config.params = params;
  const hasConfig = Object.keys(config).length > 0;
  const res = body === undefined
    ? hasConfig
      ? await httpClient.post<T>(url, undefined, config)
      : await httpClient.post<T>(url)
    : hasConfig
      ? await httpClient.post<T>(url, body, config)
      : await httpClient.post<T>(url, body);
  return res.data;
}

/** 列草稿组（按草稿键倒序；可选 releaseId 精确过滤 = 来源草稿反查）。 */
export async function listKnowledgeDrafts(
  params: {
    limit?: number;
    offset?: number;
    releaseId?: number;
    signal?: AbortSignal;
    silentErrors?: boolean;
  } = {},
): Promise<KnowledgeDraftGroup[]> {
  const query: Record<string, string | number> = {
    limit: params.limit ?? 50,
    offset: params.offset ?? 0,
  };
  if (params.releaseId !== undefined) query.releaseId = params.releaseId;
  const config: RequestConfig = { params: query };
  if (params.signal) config.signal = params.signal;
  if (params.silentErrors) config.silentErrors = true;
  const res = await httpClient.get<KnowledgeDraftGroup[]>(BASE, config);
  return res.data;
}

/** 读一份草稿（完整编码键；可选配置以兼容旧调用形态）。 */
export async function getDraft(
  draftKey: string,
  options?: DraftRequestOptions,
): Promise<KnowledgeDraftGroup> {
  return getJson<KnowledgeDraftGroup>(
    `${BASE}/${encodeURIComponent(draftKey)}`,
    options,
  );
}

/** 旧导出兼容：建模/画布原先的只读回读（静默错误，由调用方回显）。 */
export async function getKnowledgeDraft(
  draftKey: string,
): Promise<KnowledgeDraftGroup> {
  return getDraft(draftKey, { silentErrors: true });
}

/** 统一预检（零写入；只映射五个字段）。 */
export async function preflightDraftItems(
  items: DraftPreflightItem[],
  draftKey?: string | null,
  options?: DraftRequestOptions,
): Promise<DraftPreflightResult> {
  const sanitized = items.map((item) => ({
    kind: item.kind,
    operation: item.operation,
    targetId: item.targetId ?? null,
    payload: item.payload ?? {},
    baseDigest: item.baseDigest ?? null,
  }));
  const config: RequestConfig = { ...(buildConfig(options) ?? {}) };
  if (draftKey) config.params = { draftKey };
  const hasConfig = Object.keys(config).length > 0;
  const res = hasConfig
    ? await httpClient.post<DraftPreflightResult>(
        `${BASE}/preflight`,
        { items: sanitized },
        config,
      )
    : await httpClient.post<DraftPreflightResult>(`${BASE}/preflight`, {
        items: sanitized,
      });
  return res.data;
}

export async function approveDraft(draftKey: string): Promise<KnowledgeDraftGroup> {
  return postJson<KnowledgeDraftGroup>(
    `${BASE}/${encodeURIComponent(draftKey)}/approve`,
  );
}

export async function rejectDraft(draftKey: string): Promise<KnowledgeDraftGroup> {
  return postJson<KnowledgeDraftGroup>(
    `${BASE}/${encodeURIComponent(draftKey)}/reject`,
  );
}

export async function revokeDraft(draftKey: string): Promise<KnowledgeDraftGroup> {
  return postJson<KnowledgeDraftGroup>(
    `${BASE}/${encodeURIComponent(draftKey)}/revoke`,
  );
}

export async function publishDraft(
  draftKey: string,
  version: string,
): Promise<DraftPublishResult> {
  return postJson<DraftPublishResult>(
    `${BASE}/${encodeURIComponent(draftKey)}/publish`,
    { version },
  );
}

export async function listDraftProjections(
  releaseId: number,
  options?: DraftRequestOptions,
): Promise<DraftProjection[]> {
  return getJson<DraftProjection[]>(
    `${BASE}/releases/${releaseId}/projections`,
    options,
  );
}

/** 仅重放指定目标（**空目标直接拒绝**：后端把空/省略当“全部重放”）。 */
export async function replayDraftProjections(
  releaseId: number,
  targets: string[],
  options?: DraftRequestOptions,
): Promise<DraftProjection[]> {
  const unique = Array.from(new Set(targets));
  if (unique.length === 0) {
    throw new Error("至少选择一个投影目标后再重放（未选目标禁止提交）");
  }
  return postJson<DraftProjection[]>(
    `${BASE}/releases/${releaseId}/projections/replay`,
    { targets: unique },
    options,
  );
}
