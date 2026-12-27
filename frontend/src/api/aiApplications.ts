/** P1-08 · AI 应用管理 API（/api/v1/ai-applications）。 */
import { httpClient } from "./client";
import type {
  AiAppDesignerCatalog,
  AiAppDesignerManifest,
  AiAppDesignerSelections,
  AiApplication,
  AiApplicationAuditEntry,
  AiApplicationGrayAudience,
  AiApplicationQueryPayload,
  AiApplicationResolve,
  AiApplicationRun,
  AiApplicationRunEvidence,
  AiApplicationRunIndex,
  AiApplicationSession,
  AiApplicationSessionIndex,
  AiApplicationSummary,
  AiApplicationValidationResult,
  AiApplicationVersion,
  AiApplicationVersionDiff,
  MyAiApplicationList,
} from "../types/aiApplications";

const BASE = "/ai-applications";

export function aiApplicationErrorStatus(error: unknown): number | undefined {
  const candidate = error as
    | { response?: { status?: number }; status?: number }
    | undefined;
  return candidate?.response?.status ?? candidate?.status;
}

export function aiApplicationErrorCode(error: unknown): string | undefined {
  const candidate = error as
    | {
        details?: { code?: unknown };
        detail?: { code?: unknown };
        response?: { data?: { details?: { code?: unknown } } };
      }
    | undefined;
  // ⚠️ 领域异常（DomainError）的业务码在 **`details.code`**（`detail` 恒为 null）
  // ⇒ 只读 `detail.code` 会把 REVISION_CONFLICT 之类的码整个丢掉。
  const codes = [
    candidate?.details?.code,
    candidate?.detail?.code,
    candidate?.response?.data?.details?.code,
  ];
  for (const code of codes) {
    if (typeof code === "string" && code) return code;
  }
  return undefined;
}

/** 字段级问题（与后端 `DesignerProblem` / `ValidationIssueRead` 同形）。 */
export interface AiApplicationErrorIssue {
  field: string;
  reason: string;
  message: string;
  fixEntry: string;
  /** `INCOMPLETE` = 待维护（还没填）；`INVALID` = 硬错误。 */
  severity: string;
}

/**
 * 从错误里取**字段级问题清单**。
 *
 * ⚠️ 后端领域异常的清单在 `details.errors[]`（`detail` 恒为 null）⇒
 * 早前只读 `detail` ⇒ 422 的「哪个字段、为什么、怎么修」全部丢失。
 */
export function aiApplicationErrorIssues(
  error: unknown,
): AiApplicationErrorIssue[] {
  const candidate = error as
    | {
        details?: { errors?: unknown };
        response?: { data?: { details?: { errors?: unknown } } };
      }
    | undefined;
  const raw =
    candidate?.details?.errors ?? candidate?.response?.data?.details?.errors;
  if (!Array.isArray(raw)) return [];
  const issues: AiApplicationErrorIssue[] = [];
  for (const item of raw) {
    if (typeof item !== "object" || item === null) continue;
    const entry = item as {
      field?: unknown;
      reason?: unknown;
      message?: unknown;
      fixEntry?: unknown;
      severity?: unknown;
    };
    const field = typeof entry.field === "string" ? entry.field : "";
    const message = typeof entry.message === "string" ? entry.message : "";
    if (!field && !message) continue;
    issues.push({
      field,
      reason: typeof entry.reason === "string" ? entry.reason : "",
      message,
      fixEntry: typeof entry.fixEntry === "string" ? entry.fixEntry : "",
      severity: typeof entry.severity === "string" ? entry.severity : "INVALID",
    });
  }
  return issues;
}

/** 422 校验详情（FastAPI 默认 pydantic 形状：`detail: [{loc, msg, type}]`）。
 *
 * ⚠️ 之前 422 只显示「HTTP 422」⇒ **校验原因（哪个字段、为什么）被整体丢弃**，
 * 用户只看到「Failed to load resource」，无法定位。
 * ⇒ 这里把 `loc`（字段路径）+ `msg`（原因）提取成一行可读文本。
 */
export function aiApplicationValidationDetail(error: unknown): string | undefined {
  // ⚠️ **错误已被 `normalizeError` 归一为 `AppError`**（`client.ts` 的响应拦截器
  // ⇒ `error.response` 已丢失，pydantic 的 `detail` 数组在 **`error.detail`**，
  // 领域异常的字段级清单在 **`error.details.errors[]`**。
  const issues = aiApplicationErrorIssues(error);
  if (issues.length > 0) {
    const parts = issues
      .map((item) => (item.field ? `${item.field}: ${item.message}` : item.message))
      .filter((part) => part !== "");
    if (parts.length > 0) return parts.join("; ");
  }
  // 单字段形态（``ValidationError(details={"field": "organizationScope"})``）
  const field = (error as { details?: { field?: unknown } } | undefined)?.details?.field;
  if (typeof field === "string" && field) {
    const message = (error as { message?: unknown } | undefined)?.message;
    return typeof message === "string" && message ? `${field}: ${message}` : field;
  }
  const candidate = error as
    | {
        detail?: unknown;
        response?: { data?: { detail?: unknown } };
      }
    | undefined;
  const raw = Array.isArray(candidate?.detail)
    ? candidate.detail
    : candidate?.response?.data?.detail;
  if (!Array.isArray(raw)) return undefined;
  const parts: string[] = [];
  for (const item of raw) {
    if (typeof item !== "object" || item === null) continue;
    const entry = item as { loc?: unknown; msg?: unknown };
    const loc = Array.isArray(entry.loc)
      ? entry.loc.filter((part) => part !== "body").join(".")
      : "";
    const msg = typeof entry.msg === "string" ? entry.msg : "";
    if (!loc && !msg) continue;
    parts.push(loc ? `${loc}: ${msg}` : msg);
  }
  return parts.length > 0 ? parts.join("; ") : undefined;
}

export function isAiApplicationTimeout(error: unknown): boolean {
  const candidate = error as { code?: string } | undefined;
  return candidate?.code === "ECONNABORTED";
}

export function isAiApplicationNotFound(error: unknown): boolean {
  return aiApplicationErrorStatus(error) === 404;
}

export async function listAiApplications(): Promise<AiApplicationSummary[]> {
  const res = await httpClient.get<AiApplicationSummary[]>(BASE);
  return res.data;
}

export async function getAiApplication(
  appKey: string,
): Promise<AiApplication> {
  const res = await httpClient.get<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}`,
  );
  return res.data;
}

export async function createAiApplication(payload: {
  appKey: string;
  name: string;
  organizationScope?: string | null;
  owner?: string | null;
  description?: string | null;
}): Promise<AiApplication> {
  const res = await httpClient.post<AiApplication>(BASE, payload);
  return res.data;
}

/** 更新应用元信息（负责人 / 组织范围 / 名称 / 描述）。
 *
 * ⚠️ 未提供的字段保持原值；`organizationScope: null` 显式清空组织范围。
 */
export async function updateAiApplication(
  appKey: string,
  payload: {
    name?: string | null;
    description?: string | null;
    organizationScope?: string | null;
    owner?: string | null;
    /** 乐观锁：提供时必须与应用当前修订号一致，否则 409。 */
    expectedRevision?: number | null;
  },
): Promise<AiApplication> {
  const res = await httpClient.put<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}`,
    payload,
  );
  return res.data;
}

export async function addAiApplicationGrant(
  appKey: string,
  payload: { subjectType: "ROLE" | "USER" | "ORG"; subjectKey: string },
): Promise<AiApplication> {
  const res = await httpClient.post<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}/grants`,
    { ...payload, permission: "READ" },
  );
  return res.data;
}

export async function removeAiApplicationGrant(
  appKey: string,
  grantId: number,
): Promise<AiApplication> {
  const res = await httpClient.delete<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}/grants/${grantId}`,
  );
  return res.data;
}

export async function createAiApplicationVersion(
  appKey: string,
  payload: {
    manifest?: Record<string, unknown> | null;
    sourceVersionId?: number;
    changeReason?: string | null;
  },
): Promise<AiApplicationVersion> {
  const res = await httpClient.post<AiApplicationVersion>(
    `${BASE}/${encodeURIComponent(appKey)}/versions`,
    payload,
  );
  return res.data;
}

export async function updateAiApplicationVersion(
  appKey: string,
  versionNo: number,
  payload: {
    manifest: Record<string, unknown>;
    changeReason?: string | null;
    expectedRevision?: number;
  },
): Promise<AiApplicationVersion> {
  const res = await httpClient.put<AiApplicationVersion>(
    `${BASE}/${encodeURIComponent(appKey)}/versions/${versionNo}`,
    payload,
  );
  return res.data;
}

export async function validateAiApplicationVersion(
  appKey: string,
  versionNo: number,
): Promise<AiApplicationValidationResult> {
  const res = await httpClient.post<AiApplicationValidationResult>(
    `${BASE}/${encodeURIComponent(appKey)}/versions/${versionNo}/validate`,
  );
  return res.data;
}

export async function grayAiApplicationVersion(
  appKey: string,
  versionNo: number,
  audience: AiApplicationGrayAudience,
  expectedRevision: number,
): Promise<AiApplication> {
  const res = await httpClient.post<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}/versions/${versionNo}/gray`,
    { audience, expectedRevision },
  );
  return res.data;
}

export async function withdrawAiApplicationGray(
  appKey: string,
  expectedRevision: number,
): Promise<AiApplication> {
  const res = await httpClient.post<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}/gray/withdraw`,
    { expectedRevision },
  );
  return res.data;
}

export async function publishAiApplicationVersion(
  appKey: string,
  versionNo: number,
  expectedRevision: number,
): Promise<AiApplication> {
  const res = await httpClient.post<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}/versions/${versionNo}/publish`,
    { expectedRevision },
  );
  return res.data;
}

export async function retireAiApplicationVersion(
  appKey: string,
  versionNo: number,
  expectedRevision: number,
  reason?: string,
): Promise<AiApplication> {
  const res = await httpClient.post<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}/versions/${versionNo}/retire`,
    { expectedRevision, reason: reason ?? null },
  );
  return res.data;
}

export async function disableAiApplication(
  appKey: string,
  expectedRevision: number,
  reason?: string,
): Promise<AiApplication> {
  const res = await httpClient.post<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}/disable`,
    { expectedRevision, reason: reason ?? null },
  );
  return res.data;
}

export async function enableAiApplication(
  appKey: string,
  expectedRevision: number,
): Promise<AiApplication> {
  const res = await httpClient.post<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}/enable`,
    { expectedRevision },
  );
  return res.data;
}

export async function retireAiApplication(
  appKey: string,
  expectedRevision: number,
  reason?: string,
): Promise<AiApplication> {
  const res = await httpClient.post<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}/retire`,
    { expectedRevision, reason: reason ?? null },
  );
  return res.data;
}

export async function rollbackAiApplication(
  appKey: string,
  targetVersionNo: number,
  expectedRevision: number,
): Promise<AiApplication> {
  const res = await httpClient.post<AiApplication>(
    `${BASE}/${encodeURIComponent(appKey)}/rollback`,
    { targetVersionNo, expectedRevision },
  );
  return res.data;
}

export async function getAiApplicationDiff(
  appKey: string,
  fromVersionNo: number,
  toVersionNo: number,
): Promise<AiApplicationVersionDiff> {
  const res = await httpClient.get<AiApplicationVersionDiff>(
    `${BASE}/${encodeURIComponent(appKey)}/diff`,
    { params: { fromVersionNo, toVersionNo } },
  );
  return res.data;
}

export async function getAiApplicationHistory(
  appKey: string,
  limit = 50,
  offset = 0,
): Promise<AiApplicationAuditEntry[]> {
  const res = await httpClient.get<AiApplicationAuditEntry[]>(
    `${BASE}/${encodeURIComponent(appKey)}/history`,
    { params: { limit, offset } },
  );
  return res.data;
}

/* ---------------------------------------------------------------------------
 * APP-01 · 低代码应用设计器（八步向导）
 * ------------------------------------------------------------------------- */

const DESIGNER = `${BASE}/designer`;

export async function getAiAppDesignerCatalog(): Promise<AiAppDesignerCatalog> {
  const res = await httpClient.get<AiAppDesignerCatalog>(`${DESIGNER}/catalog`);
  return res.data;
}

export async function previewAiAppDesignerManifest(
  appKey: string,
  selections: AiAppDesignerSelections,
): Promise<AiAppDesignerManifest> {
  const res = await httpClient.post<AiAppDesignerManifest>(`${DESIGNER}/preview`, {
    appKey,
    selections,
  });
  return res.data;
}

export async function saveAiAppDesignerDraft(
  appKey: string,
  selections: AiAppDesignerSelections,
  changeReason?: string,
): Promise<AiApplicationVersion> {
  const res = await httpClient.post<AiApplicationVersion>(`${DESIGNER}/drafts`, {
    appKey,
    selections,
    changeReason: changeReason ?? null,
  });
  return res.data;
}

/** 恢复草稿的**响应信封**（后端 `AiAppDesignerSelectionsRead`）。 */
export interface AiAppDesignerSelectionsRead {
  appKey: string;
  versionNo: number;
  selections: AiAppDesignerSelections;
}

/**
 * 恢复草稿：读**选择键**。
 *
 * ⚠️ **响应是信封不是选择键**：后端 `AiAppDesignerSelectionsRead` = 
 * `{ appKey, versionNo, selections }` ⇒ 必须**取 `.selections`**。
 * 此前直接返回 `res.data` ⇒ 信封的三个键被当成选择键 ⇒ 回传后端时
 * `AiAppDesignerSelections`（`extra="forbid"`）⇒ **422「Extra inputs are not permitted」**
 * （2026-12-26 用户实测）。
 */
export async function getAiAppDesignerSelections(
  appKey: string,
  versionNo: number,
): Promise<AiAppDesignerSelections> {
  const res = await httpClient.get<AiAppDesignerSelectionsRead>(
    `${DESIGNER}/selections`,
    { params: { appKey, versionNo } },
  );
  return res.data.selections;
}

/* ---------------------------------------------------------------------------
 * APP-02 · 普通用户应用入口 / 应用模式调度（R6–R9）
 *
 * ⚠️ 应用模式独立调度：`GET resolve → POST sessions → POST query`，
 * 不伪造通用数据源、不强行复用通用 SSE。所有运行时读接口同样重验身份/权限。
 * ------------------------------------------------------------------------- */

const ME_BASE = "/me/ai-applications";

function appPath(appKey: string, suffix: string): string {
  return `${BASE}/${encodeURIComponent(appKey)}${suffix}`;
}

/** 我的已发布应用目录（分页与总数只基于获准结果）。 */
export async function listMyAiApplications(
  params: { limit?: number; offset?: number } = {},
  options: { signal?: AbortSignal } = {},
): Promise<MyAiApplicationList> {
  const res = await httpClient.get<MyAiApplicationList>(ME_BASE, {
    params,
    signal: options.signal,
  });
  return res.data;
}

/** 打开应用时重新解析授权与命中版本（不信任目录卡片的旧版本号）。 */
export async function resolveMyAiApplication(
  appKey: string,
  options: { signal?: AbortSignal } = {},
): Promise<AiApplicationResolve> {
  const res = await httpClient.get<AiApplicationResolve>(
    appPath(appKey, "/resolve"),
    { signal: options.signal },
  );
  return res.data;
}

/** 创建应用会话（仅在用户实际发起会话时调用，固定版本快照）。 */
export async function createMyAiApplicationSession(
  appKey: string,
  options: { signal?: AbortSignal } = {},
): Promise<AiApplicationSession> {
  const res = await httpClient.post<AiApplicationSession>(
    appPath(appKey, "/sessions"),
    undefined,
    { signal: options.signal },
  );
  return res.data;
}

/** 读取应用会话（重验当前权限与资源，沿用原版本快照）。 */
export async function getMyAiApplicationSession(
  appKey: string,
  sessionId: string,
  options: { signal?: AbortSignal } = {},
): Promise<AiApplicationSession> {
  const res = await httpClient.get<AiApplicationSession>(
    appPath(appKey, `/sessions/${encodeURIComponent(sessionId)}`),
    { signal: options.signal },
  );
  return res.data;
}

/** 应用只读查询（提交 sessionId / question / 允许的 filters 与 parameters）。 */
export async function queryMyAiApplication(
  appKey: string,
  payload: AiApplicationQueryPayload,
  options: { signal?: AbortSignal } = {},
): Promise<AiApplicationRun> {
  const res = await httpClient.post<AiApplicationRun>(
    appPath(appKey, "/query"),
    payload,
    { signal: options.signal },
  );
  return res.data;
}

/** 本人当前应用范围内的会话分页索引（仅必要标识与时间）。 */
export async function listMyAiApplicationSessions(
  appKey: string,
  params: { limit?: number; offset?: number } = {},
  options: { signal?: AbortSignal } = {},
): Promise<AiApplicationSessionIndex> {
  const res = await httpClient.get<AiApplicationSessionIndex>(
    appPath(appKey, "/sessions"),
    { params, signal: options.signal },
  );
  return res.data;
}

/** 本人会话内的运行分页索引（仅必要标识与时间）。 */
export async function listMyAiApplicationRuns(
  appKey: string,
  sessionId: string,
  params: { limit?: number; offset?: number } = {},
  options: { signal?: AbortSignal } = {},
): Promise<AiApplicationRunIndex> {
  const res = await httpClient.get<AiApplicationRunIndex>(
    appPath(appKey, `/sessions/${encodeURIComponent(sessionId)}/runs`),
    { params, signal: options.signal },
  );
  return res.data;
}

/** 读取运行快照（重验权限与资源，按原版本快照返回）。 */
export async function getMyAiApplicationRun(
  appKey: string,
  runId: string,
  options: { signal?: AbortSignal } = {},
): Promise<AiApplicationRun> {
  const res = await httpClient.get<AiApplicationRun>(
    appPath(appKey, `/runs/${encodeURIComponent(runId)}`),
    { signal: options.signal },
  );
  return res.data;
}

/** 运行证据与引用定位（重验权限）。 */
export async function getMyAiApplicationRunEvidence(
  appKey: string,
  runId: string,
  options: { signal?: AbortSignal } = {},
): Promise<AiApplicationRunEvidence> {
  const res = await httpClient.get<AiApplicationRunEvidence>(
    appPath(appKey, `/runs/${encodeURIComponent(runId)}/evidence`),
    { signal: options.signal },
  );
  return res.data;
}
