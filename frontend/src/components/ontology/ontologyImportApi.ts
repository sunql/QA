/** ONT-09 模板导入 / 预检 / 确认（草稿）的请求封装。
 *
 * ⚠️ 为什么放在组件目录而不是 ``api/ontology.ts``：本轮约束是**不新增
 * ``api/*.ts`` 的导出函数**（避免扩大 api 模块面）；本文件只服务本体页导入
 * 弹窗与 ONT-07/08 复用同一套 REST 契约。
 *
 * 上传（xlsx）走裸 ``axios.postForm``：``httpClient`` 默认
 * ``Content-Type: application/json`` 会把 multipart boundary 吃掉 ⇒ 后端
 * 读不到 file / form 字段（422），与 ``api/ontology.parseBatchCsv`` 同修法。
 */

import axios, { type AxiosError } from "axios";
import { httpClient, normalizeError } from "../../api/client";
import { authHeaders } from "../../api/authHeaders";
import { API_BASE_URL } from "../../config";
import type { ApiResponse } from "../../types/common";
import type {
  OntologyTemplateSummary,
  TemplateApplyRequest,
  TemplateApplyResult,
  TemplatePreviewResult,
} from "../../types/ontologyImport";

const BASE = "/ontology";
const IMPORT_BASE = `${BASE}/import`;

/** 内置行业模板目录（采购 / 供应商 / 物料）。 */
export async function listImportTemplates(): Promise<OntologyTemplateSummary[]> {
  const res = await httpClient.get<OntologyTemplateSummary[]>(`${BASE}/templates`);
  return res.data;
}

/** 下载内置模板（json / xlsx）。 */
export async function downloadImportTemplate(
  code: string,
  format: "json" | "xlsx",
): Promise<Blob> {
  const res = await httpClient.get(
    `${BASE}/templates/${encodeURIComponent(code)}`,
    { params: { format }, responseType: "blob" },
  );
  return res.data as unknown as Blob;
}

/** 导出当前生效版本体（json / xlsx；脱敏 + 权限收窄由后端负责）。 */
export async function exportCurrentOntology(
  format: "json" | "xlsx",
): Promise<Blob> {
  const res = await httpClient.get(`${BASE}/export`, {
    params: { format },
    responseType: "blob",
  });
  return res.data as unknown as Blob;
}

/** JSON 模板只读预检（零写入）。 */
export async function previewImportJson(
  template: Record<string, unknown>,
): Promise<TemplatePreviewResult> {
  const res = await httpClient.post<TemplatePreviewResult>(
    `${IMPORT_BASE}/preview`,
    template,
    { silentErrors: true },
  );
  return res.data;
}

/** Excel 模板只读预检（multipart，5MB 上限由后端兜底）。 */
export async function previewImportXlsx(file: File): Promise<TemplatePreviewResult> {
  const form = new FormData();
  form.append("file", file);
  try {
    const res = await axios.postForm<TemplatePreviewResult>(
      `${API_BASE_URL}${IMPORT_BASE}/preview-xlsx`,
      form,
      { headers: authHeaders() },
    );
    return res.data;
  } catch (error) {
    throw normalizeError(error as AxiosError<ApiResponse<unknown>>);
  }
}

/** JSON 模板批量确认（admin；**只生成草稿**）。 */
export async function applyImportJson(
  payload: TemplateApplyRequest,
): Promise<TemplateApplyResult> {
  const res = await httpClient.post<TemplateApplyResult>(
    `${IMPORT_BASE}/apply`,
    payload,
    { silentErrors: true },
  );
  return res.data;
}

/** Excel 模板批量确认（admin；**只生成草稿**）。 */
export async function applyImportXlsx(
  file: File,
  expect: Pick<TemplateApplyRequest, "inputDigest" | "previewDigest" | "baseReleaseId" | "draftKey">,
): Promise<TemplateApplyResult> {
  const form = new FormData();
  form.append("file", file);
  form.append("inputDigest", expect.inputDigest);
  form.append("previewDigest", expect.previewDigest);
  if (expect.baseReleaseId !== null && expect.baseReleaseId !== undefined) {
    form.append("baseReleaseId", String(expect.baseReleaseId));
  }
  if (expect.draftKey) {
    form.append("draftKey", expect.draftKey);
  }
  try {
    const res = await axios.postForm<TemplateApplyResult>(
      `${API_BASE_URL}${IMPORT_BASE}/apply-xlsx`,
      form,
      { headers: authHeaders() },
    );
    return res.data;
  } catch (error) {
    throw normalizeError(error as AxiosError<ApiResponse<unknown>>);
  }
}

/** 从任意错误对象提取可展示文案（AppError.message / Error.message / 兜底）。 */
export function importErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  if (typeof error === "string" && error) return error;
  return fallback;
}
