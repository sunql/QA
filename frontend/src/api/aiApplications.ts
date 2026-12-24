/** P1-08 · AI 应用管理 API（/api/v1/ai-applications）。 */
import { httpClient } from "./client";
import type {
  AiAppDesignerCatalog,
  AiAppDesignerManifest,
  AiAppDesignerSelections,
  AiApplication,
  AiApplicationAuditEntry,
  AiApplicationGrayAudience,
  AiApplicationSummary,
  AiApplicationValidationResult,
  AiApplicationVersion,
  AiApplicationVersionDiff,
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
        detail?: { code?: unknown };
        response?: { data?: { details?: { code?: unknown } } };
      }
    | undefined;
  const detailCode = candidate?.detail?.code;
  if (typeof detailCode === "string") return detailCode;
  const nested = candidate?.response?.data?.details?.code;
  return typeof nested === "string" ? nested : undefined;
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

export async function getAiAppDesignerSelections(
  appKey: string,
  versionNo: number,
): Promise<AiAppDesignerSelections> {
  const res = await httpClient.get<AiAppDesignerSelections>(
    `${DESIGNER}/selections`,
    { params: { appKey, versionNo } },
  );
  return res.data;
}
