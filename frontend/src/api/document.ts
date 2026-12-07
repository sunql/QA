/** Phase 5.1/5.2 Document Catalog + RAG API 客户端。
 *
 * 底层走 httpClient（client.ts 中的 axios 实例，统一带 auth headers）。
 * 文件上传走 FormData，直接用 axios 以便灵活设置 Content-Type。
 */

import axios from "axios";
import { httpClient } from "./client";
import { API_BASE_URL } from "../config";
import { authHeaders } from "./authHeaders";
import type {
  DocumentCreate,
  DocumentImageObject,
  DocumentRead,
  DocumentUpdate,
  DocEntityRelationCreate,
  DocEntityRelationRead,
  RagSearchResult,
  DocQaRequestPayload,
  DocQaSseEvent,
} from "../types/document";

// ---------------------------------------------------------------------------
// Document Catalog
// ---------------------------------------------------------------------------

const BASE = "/documents";

export interface DocumentFilters {
  documentType?: string;
  securityLevel?: string;
  status?: string;
  limit?: number;
  offset?: number;
}

export async function listDocuments(
  filters: DocumentFilters = {},
): Promise<DocumentRead[]> {
  const params = new URLSearchParams();
  if (filters.documentType) params.set("documentType", filters.documentType);
  if (filters.securityLevel) params.set("securityLevel", filters.securityLevel);
  if (filters.status) params.set("status", filters.status);
  if (filters.limit != null) params.set("limit", String(filters.limit));
  if (filters.offset != null) params.set("offset", String(filters.offset));
  const qs = params.toString();
  const res = await httpClient.get<DocumentRead[]>(BASE + (qs ? `?${qs}` : ""));
  return res.data;
}

export async function getDocument(id: number): Promise<DocumentRead> {
  const res = await httpClient.get<DocumentRead>(`${BASE}/${id}`);
  return res.data;
}

export async function createDocument(
  payload: DocumentCreate,
): Promise<DocumentRead> {
  const res = await httpClient.post<DocumentRead>(BASE, payload);
  return res.data;
}

export async function updateDocument(
  id: number,
  payload: DocumentUpdate,
): Promise<DocumentRead> {
  const res = await httpClient.put<DocumentRead>(`${BASE}/${id}`, payload);
  return res.data;
}

export async function deleteDocument(id: number): Promise<void> {
  await httpClient.delete(`${BASE}/${id}`);
}

// ---------------------------------------------------------------------------
// 原文阅览 / 向量化（0163）
// ---------------------------------------------------------------------------

/**
 * 原文 URL（浏览器直接打开）。
 *
 * 用 `window.open` 而不是 fetch：PDF 要**浏览器原生查看器**渲染（保真 100%），
 * fetch 回来的是 blob 下载不了也没法内嵌。
 *
 * ⚠️ 需要带 Authorization 头 ⇒ 不能用裸 `<a href>`（不会带 Bearer）。
 *    这里返回带 token 的 URL，token 走 query 参数会被后端拒绝 ⇒
 *    实际做法见 `openDocumentSource`：先 fetch 拿 blob 再 objectURL。
 */
export async function fetchDocumentSource(
  id: number | string,
  disposition: "inline" | "attachment" = "inline",
  versionId?: number,
): Promise<{ url: string; filename: string; revoke: () => void }> {
  const res = await httpClient.get(`${BASE}/${id}/source`, {
    params: { disposition, ...(versionId !== undefined ? { versionId } : {}) },
    responseType: "blob",
  });
  // ⚠️ 浏览器构造的 Blob **会丢掉 charset**（实测：响应头 text/plain;charset=utf-8
  // → blob.type 只剩 "text/plain"）⇒ `window.open(blobUrl)` 后 Chrome 按系统默认
  // 编码解释纯文本 ⇒ 中文乱码。用响应头重建 Blob，把 charset 带回来。
  const blob = retypeBlob(res.data as Blob, res.headers?.["content-type"]);
  const url = URL.createObjectURL(blob);
  const dispositionHeader = res.headers["content-disposition"] ?? "";
  const utf8Match = dispositionHeader.match(/filename\*=UTF-8''([^;]+)/i);
  const plainMatch = dispositionHeader.match(/filename="([^"]+)"/i);
  const filename = utf8Match
    ? decodeURIComponent(utf8Match[1])
    : (plainMatch?.[1] ?? "document");
  return { url, filename, revoke: () => URL.revokeObjectURL(url) };
}

// ---------------------------------------------------------------------------
// 预览锚点 / 可高亮判定（批 5d T2）
// ---------------------------------------------------------------------------

/** 引用块 id → 预览 HTML 的 `blk-*` 锚点（T1 锚点端点契约）。 */
export interface PreviewAnchor {
  blockId: string;
  anchorId: string;
  page: number | null;
  sectionName: string | null;
  paragraphNo: number | null;
  textExcerpt: string;
}

/** 服务端会渲染成 HTML、可带块锚点的格式（PDF/图片不走此路径）。 */
const HIGHLIGHTABLE_EXTENSIONS = new Set([
  "docx", "xlsx", "xls", "pptx",
  "txt", "text", "csv", "md", "markdown", "html", "htm", "svg",
]);

/** 服务端会渲染成 HTML 的格式 ⇒ 才值得查锚点；PDF/图片直接走原件。 */
export function isHighlightableDocument(name: string): boolean {
  const dot = name.lastIndexOf(".");
  if (dot < 0) return false;
  return HIGHLIGHTABLE_EXTENSIONS.has(name.slice(dot + 1).toLowerCase());
}

/**
 * 引用块 id → 预览 HTML 的 `blk-*` 锚点；PDF/图片端点返回空数组。
 *
 * `silentErrors: true` ⇒ 失败不弹全局错误 toast（引用点击是**增强路径**，
 * 组件会在失败时静默降级为整篇预览，不打断用户）。
 * 无块链 ⇒ 不发生请求（空 `blockIds` 的锚点查询无意义）。
 */
export async function fetchDocumentPreviewAnchors(
  key: number | string,
  versionId: number | undefined,
  blockIds: string[],
): Promise<PreviewAnchor[]> {
  if (blockIds.length === 0) return [];
  const res = await httpClient.get<PreviewAnchor[]>(`${BASE}/${key}/preview/anchor`, {
    params: {
      ...(versionId !== undefined ? { versionId } : {}),
      blockIds: blockIds.join(","),
    },
    silentErrors: true,
  });
  return res.data;
}

/**
 * 取回服务端渲染的预览 HTML（Bearer 走 httpClient）。
 *
 * `html=1` 强制 OFFICE 走服务端 HTML（跳过 LibreOffice→PDF 转换）；
 * 只对 `isHighlightableDocument` 为真的格式调用（PDF 会 302，不在此路径）。
 */
export async function fetchDocumentPreviewHtml(
  key: number | string,
  versionId?: number,
): Promise<string> {
  const res = await httpClient.get<string>(`${BASE}/${key}/preview`, {
    params: { html: 1, ...(versionId !== undefined ? { versionId } : {}) },
    responseType: "text",
    silentErrors: true,
  });
  const contentType =
    typeof res.headers["content-type"] === "string" ? res.headers["content-type"] : "";
  return contentType.includes("text/html") ? res.data : "";
}

/**
 * 预览：取回渲染好的 HTML 并**带鉴权**返回可打开的 URL。
 *
 * ⚠️ 不能用 `window.open(裸URL)`：预览端点要登录（Bearer 头），
 * 裸 URL 会被后端判「请先登录」。这里走 httpClient（带 token）取 blob，
 * 再用 objectURL 打开。
 *
 * PDF/图片由后端 302 到 `/source` ⇒ axios 会自动跟随重定向 ⇒ 拿到的
 * blob 就是原件（PDF 在浏览器里渲染效果与直接打开原件一致）。
 *
 * `key` 可以是自增 id 或**业务编号**（DOC-xxx）——采购知识证据里存的是业务
 * 编号（可读、可引用），后端两种都认。
 */
export async function fetchDocumentPreview(
  key: number | string,
): Promise<{ url: string; revoke: () => void }> {
  const res = await httpClient.get(`${BASE}/${key}/preview`, {
    responseType: "blob",
  });
  const blob = retypeBlob(res.data as Blob, res.headers?.["content-type"]);
  const url = URL.createObjectURL(blob);
  return { url, revoke: () => URL.revokeObjectURL(url) };
}

/**
 * 用响应头的完整 `Content-Type`（**含 charset**）重建 Blob。
 *
 * 为什么必须重建：浏览器从 XHR/fetch 得到的 Blob 其 `type` 会**丢掉 charset**
 * （实测 `text/plain; charset=utf-8` → `"text/plain"`）。`window.open(blobUrl)`
 * 时浏览器按 blob 的 type 决定编码，没有 charset 就按系统默认解释
 * ⇒ 纯文本里的中文变乱码（HTML 靠页面内 `<meta charset>` 自证，所以没暴露）。
 */
function retypeBlob(blob: Blob, contentType: unknown): Blob {
  // axios 的 headers 值类型是 AxiosHeaderValue（string | number | ...）⇒ 先归一成字符串
  const type = typeof contentType === "string" ? contentType : "";
  if (!type) return blob;
  if (blob.type === type) return blob;
  return new Blob([blob], { type });
}

/**
 * 预览 URL（**仅用于展示链接**，不能直接 window.open）——
 * 直接打开不带 Authorization ⇒ 后端判「请先登录」。
 * 真正打开请用 `fetchDocumentPreview`。
 */
export function documentPreviewUrl(key: number | string): string {
  return `${API_BASE_URL}${BASE}/${key}/preview`;
}

/** 向量化：把已入库文档的原文灌进向量库（wiki 导入的文件靠它才能被检索到）。 */
export async function vectorizeDocument(
  id: number | string,
): Promise<{ documentId: string; chunks: number; replaced: boolean }> {
  const res = await httpClient.post(`${BASE}/${id}/vectorize`);
  return res.data;
}

// ---------------------------------------------------------------------------
// 图片对象（批 4b T6：引用卡片「含图」）
// ---------------------------------------------------------------------------

/**
 * 按版本（+ 可选块链）取图片对象。
 *
 * 后端 ACL 与 `/source` 同口径（无密级权限 ⇒ 403）；`versionId` 缺省 =
 * 当前发布版本。`blockIds` 未命中 ⇒ 空数组。
 */
export async function fetchDocumentImages(
  documentKey: string,
  versionId?: number,
  blockIds?: string[],
): Promise<DocumentImageObject[]> {
  const res = await httpClient.get<{ images: DocumentImageObject[] }>(
    `${BASE}/${documentKey}/images`,
    {
      params: {
        ...(versionId !== undefined ? { versionId } : {}),
        ...(blockIds?.length ? { blockIds: blockIds.join(",") } : {}),
      },
    },
  );
  return res.data.images;
}

/**
 * 把后端给的绝对路径（``/api/v1/documents/...``）归一成 httpClient 的
 * base-relative 路径。
 *
 * ⚠️ httpClient 的 baseURL 已是 ``/api/v1``；axios 会把 ``/api/v1/...`` 当
 * 根相对路径再拼一次 ⇒ 实际请求 ``/api/v1/api/v1/documents/...``（必 404）。
 */
function toBaseRelativeUrl(url: string): string {
  const base = API_BASE_URL.replace(/\/+$/, "");
  if (base && (url === base || url.startsWith(`${base}/`))) {
    return url.slice(base.length) || "/";
  }
  // 后端 media_url 契约固定 /api/v1 前缀（VITE_API_BASE_URL 配成完整域名时同理）
  if (url.startsWith("/api/v1/")) return url.slice("/api/v1".length);
  return url;
}

/**
 * 取原图并转成可打开的 object URL。
 *
 * ⚠️ 图片端点要 Bearer ⇒ 不能裸 `<img src={mediaUrl}>` / `window.open(mediaUrl)`
 * （浏览器不会带 Authorization 头）。必须经 httpClient 取 blob。
 */
export async function fetchImageBlob(url: string): Promise<string> {
  const res = await httpClient.get(toBaseRelativeUrl(url), {
    responseType: "blob",
  });
  return URL.createObjectURL(res.data as Blob);
}

// ---------------------------------------------------------------------------
// Document-Entity Relations
// ---------------------------------------------------------------------------

export async function listRelations(filters: {
  documentId?: string;
  entityType?: string;
  entityKey?: number;
} = {}): Promise<DocEntityRelationRead[]> {
  const params = new URLSearchParams();
  if (filters.documentId) params.set("documentId", filters.documentId);
  if (filters.entityType) params.set("entityType", filters.entityType);
  if (filters.entityKey != null) params.set("entityKey", String(filters.entityKey));
  const qs = params.toString();
  const res = await httpClient.get<DocEntityRelationRead[]>(
    `${BASE}/relations${qs ? `?${qs}` : ""}`,
  );
  return res.data;
}

/** 关联目标候选（业务对象 / 本体类 / 指标 / 属性）——新建关联的可搜索下拉。 */
export interface RelationTarget {
  key: string;
  label: string;
  hint: string;
}

export async function listRelationTargets(params: {
  entityType: string;
  q?: string;
  limit?: number;
}): Promise<RelationTarget[]> {
  const res = await httpClient.get<RelationTarget[]>(
    `${BASE}/relations/targets`,
    { params: { entityType: params.entityType, q: params.q ?? "", limit: params.limit ?? 20 } },
  );
  return res.data;
}

export async function createRelation(
  payload: DocEntityRelationCreate,
): Promise<DocEntityRelationRead> {
  const res = await httpClient.post<DocEntityRelationRead>(
    `${BASE}/relations`,
    payload,
  );
  return res.data;
}

export interface DocEntityRelationUpdate {
  entityType?: string;
  entityKey?: string;
  relationType?: DocEntityRelationCreate["relationType"];
}

export async function updateRelation(
  id: number,
  payload: DocEntityRelationUpdate,
): Promise<DocEntityRelationRead> {
  const res = await httpClient.put<DocEntityRelationRead>(
    `${BASE}/relations/${id}`,
    payload,
  );
  return res.data;
}

export async function deleteRelation(id: number): Promise<void> {
  await httpClient.delete(`${BASE}/relations/${id}`);
}

// ---------------------------------------------------------------------------
// RAG: Upload & Search
// ---------------------------------------------------------------------------

/** 上传文档并触发 RAG 向量化入库。 */
export async function uploadDocument(
  file: File,
  opts: {
    documentType?: string;
    version?: string;
    owner?: string;
    effectiveDate?: string;
    securityLevel?: string;
  } = {},
): Promise<{ documentId: string; chunks: number }> {
  // ⚠️ 后端 `/documents/upload` 的元数据是 **Query 参数**（不是 multipart 字段）；
  // 放进 FormData 会被静默忽略 ⇒ 文档类型恒 OTHER、安全级别恒 L1、owner 为空。
  const params = new URLSearchParams();
  if (opts.documentType) params.set("documentType", opts.documentType);
  if (opts.version) params.set("version", opts.version);
  if (opts.owner) params.set("owner", opts.owner);
  if (opts.effectiveDate) params.set("effectiveDate", opts.effectiveDate);
  if (opts.securityLevel) params.set("securityLevel", opts.securityLevel);

  const form = new FormData();
  form.append("file", file);
  const query = params.toString();
  const res = await axios.postForm<{ documentId: string; chunks: number }>(
    `${API_BASE_URL}${BASE}/upload${query ? `?${query}` : ""}`,
    form,
    {
      headers: authHeaders(),
    },
  );
  return res.data;
}

// ---------------------------------------------------------------------------
// 异步上传（批 0：upload-async + 处理进度 + RETRY/REINDEX）
// ---------------------------------------------------------------------------

/** 处理模式：INDEX = 归档并排队建索引；ARCHIVE_ONLY = 只归档不排队。 */
export type DocumentProcessingMode = "INDEX" | "ARCHIVE_ONLY";

/** 处理任务类型：RETRY = 重试失败任务；REINDEX = 重建索引。 */
export type DocumentJobKind = "RETRY" | "REINDEX";

/** 上传元数据（异步端点走 multipart Form 字段；旧端点走 query 参数）。 */
export interface DocumentUploadMeta {
  documentType?: string;
  version?: string;
  owner?: string;
  effectiveDate?: string;
  securityLevel?: string;
}

/** 旧同步接口的回执（回落路径的参照形状）。 */
export interface LegacyUploadReceipt {
  documentId: string;
  chunks: number;
}

/** 异步上传回执（202 INDEX / 201 ARCHIVE_ONLY）。 */
export interface UploadAsyncReceipt {
  /** 文档目录 id —— 轮询处理进度用这个 */
  id: number;
  documentId: string;
  /** 仅归档模式没有处理任务 ⇒ null */
  jobId: number | null;
  sourceStatus: string;
  processingStatus: string;
  searchStatus: string;
  /**
   * 同名文档提示（**不阻断**）：库中已有同名且 ACTIVE 的文档时非空。
   * 文档名不是唯一键，但同名会让用户分不清「更新」还是「新建」
   * ⇒ 前端据此提示「如需更新请用『换版』」。
   */
  nameConflict?: { documentId: string; documentName: string } | null;
}

/** 异步上传的对外结果：走了新端点还是回落旧端点。 */
export interface UploadAsyncOutcome {
  /** 新端点回执；回落旧接口时为 null */
  receipt: UploadAsyncReceipt | null;
  /** 是否回落旧同步接口（后端未部署 upload-async） */
  legacy: boolean;
  /** 旧接口回执（仅回落时非空） */
  legacyReceipt: LegacyUploadReceipt | null;
}

/** 处理任务状态（GET /documents/{id}/processing）。 */
export interface ProcessingStatus {
  catalogId: number;
  jobId: number;
  /** PARSE | INDEX */
  stage: string;
  /** QUEUED | LEASED | RUNNING | SUCCEEDED | FAILED */
  state: string;
  attempt: number;
  pageCount: number | null;
  durationMs: number | null;
  errorCode: string | null;
  errorMessage: string | null;
  /** 批 1：该任务对应的业务版本号（旧文档可能没有版本行 ⇒ null）。 */
  versionNo?: number | null;
  /** 批 1：该任务对应的版本标签（可为空）。 */
  versionLabel?: string | null;
}

/** 处理任务创建结果（POST /documents/{id}/jobs，admin-only）。 */
export interface DocumentJobResult {
  jobId: number;
  deduplicated: boolean;
  state: string;
}

/** HTTP 404：端点未部署（新端点）或该文档没有处理任务（进度查询）。 */
const HTTP_NOT_FOUND = 404;

/** HTTP 409：幂等键冲突，或降级开关关闭（DOCUMENT_ASYNC_ENABLED=false）。 */
const HTTP_CONFLICT = 409;

/**
 * 降级开关关闭时后端 409 文案里的标记（「异步上传暂未启用…」）。
 *
 * 409 有两种语义：① 幂等键冲突（同键不同内容）——**绝不能**回落，回落会重复上传；
 * ② 开关关闭——**必须**回落旧同步接口（灰发承诺：flag=false 时行为与旧版一致）。
 * 两者共用状态码，只能靠文案区分（后端文案由 `upload-async` 端点固定）。
 */
const ASYNC_DISABLED_MARKER = "暂未启用";

/**
 * 内容去重的 409 文案标记。
 *
 * 同一份字节已在库（`uq_document_catalog_content_hash`）⇒ 后端 409。
 * 这是**去重保护**、不是故障：用户再点「重试」永远不会成功。
 * 后端两条文案（`MSG_DOCUMENT_CONTENT_EXISTS` / `MSG_DOCUMENT_CONTENT_DUPLICATE`）
 * 都以「文档内容重复」开头 ⇒ 用它作标记。
 */
const CONTENT_DUPLICATE_MARKER = "文档内容重复";

/**
 * 该错误是否为「同一文件已入库」的 409（去重保护）。
 *
 * 调用方据此把该项标成**跳过**而不是失败 —— 否则会渲染出一个
 * 「可只重试失败项」的入口，而重试永远只会再拿一次 409。
 */
export function isContentDuplicateError(error: unknown): boolean {
  if (statusOf(error) !== HTTP_CONFLICT) return false;
  return (pickErrorMessage(error) ?? "").includes(CONTENT_DUPLICATE_MARKER);
}

/** 从 axios / httpClient 两种错误形状里取 HTTP 状态码。 */
export function statusOf(error: unknown): number {
  if (typeof error !== "object" || error === null) return 0;
  const err = error as { status?: unknown; response?: { status?: unknown } };
  if (typeof err.status === "number") return err.status;
  if (typeof err.response?.status === "number") return err.response.status;
  return 0;
}

/**
 * 取后端错误文案（两种包络都覆盖）。
 *
 * - httpClient 抛的 AppError：`detail` 是后端 HTTPException 的字符串 detail，
 *   或 DomainError 的结构化 detail（对象 ⇒ 退回 `message`）。
 * - 裸 axios 抛的 AxiosError：文案在 `response.data.error` / `response.data.detail`。
 */
export function pickErrorMessage(error: unknown): string | null {
  if (typeof error !== "object" || error === null) return null;
  const err = error as {
    message?: unknown;
    detail?: unknown;
    response?: { data?: unknown };
  };
  if (typeof err.detail === "string" && err.detail.trim()) return err.detail;
  const data = err.response?.data;
  if (typeof data === "object" && data !== null) {
    const body = data as { error?: unknown; detail?: unknown };
    if (typeof body.error === "string" && body.error.trim()) return body.error;
    if (typeof body.detail === "string" && body.detail.trim()) return body.detail;
  }
  if (typeof err.message === "string" && err.message.trim()) return err.message;
  return null;
}

/** 幂等键：同一次上传重试复用同一键（后端按 (actor, key) 去重）。 */
export function newIdempotencyKey(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

/**
 * 异步上传：归档原件 + 登记处理任务，立即返回回执。
 *
 * ⚠️ 与旧接口的**参数载体不同**：异步端点读 multipart Form 字段，
 *    旧端点读 query 参数 ⇒ 这里元数据一律进 FormData。
 *
 * 回落旧同步接口 `uploadDocument`（保持它自己的 query 参数约定不变）的两种情形：
 * - 新端点 404：后端尚未部署该路由；
 * - 新端点 409 且文案含「暂未启用」：降级开关 `DOCUMENT_ASYNC_ENABLED=false`。
 *   ⚠️ 只认这条文案 —— 另一种 409 是幂等键冲突（同键不同内容），回落会重复上传。
 */
export async function uploadDocumentAsync(
  file: File,
  meta: DocumentUploadMeta = {},
  processingMode: DocumentProcessingMode = "INDEX",
  idempotencyKey: string = newIdempotencyKey(),
): Promise<UploadAsyncOutcome> {
  const form = new FormData();
  form.append("file", file);
  if (meta.documentType) form.append("documentType", meta.documentType);
  if (meta.version) form.append("version", meta.version);
  if (meta.owner) form.append("owner", meta.owner);
  if (meta.effectiveDate) form.append("effectiveDate", meta.effectiveDate);
  if (meta.securityLevel) form.append("securityLevel", meta.securityLevel);
  form.append("processingMode", processingMode);

  try {
    // 裸 axios + postForm：FormData 必须让浏览器自己定 multipart boundary
    //（httpClient 的实例默认 Content-Type 是 application/json，会被 axios
    //  当成 JSON 载荷序列化 ⇒ 表单字段全丢）。
    const res = await axios.postForm<UploadAsyncReceipt>(
      `${API_BASE_URL}${BASE}/upload-async`,
      form,
      { headers: authHeaders({ "Idempotency-Key": idempotencyKey }) },
    );
    return { receipt: res.data, legacy: false, legacyReceipt: null };
  } catch (error: unknown) {
    const status = statusOf(error);
    const message = pickErrorMessage(error) ?? "";
    const isToggleOff =
      status === HTTP_CONFLICT && message.includes(ASYNC_DISABLED_MARKER);
    // 404（端点未部署）与「暂未启用」409（开关关闭）都回落旧同步接口；
    // 其余错误（含幂等键冲突 409）原样抛出，绝不回落（否则会重复上传）。
    if (status !== HTTP_NOT_FOUND && !isToggleOff) throw error;
    const legacyReceipt = await uploadDocument(file, meta);
    return { receipt: null, legacy: true, legacyReceipt };
  }
}

/**
 * 处理进度查询（每行独立调用；终态由调用方停止）。
 *
 * 404 = 该文档没有处理任务（仅归档 / 旧同步上传）；403 = 无密级权限。
 * 两者都是**终态**，不是可重试错误 ⇒ 静默（silentErrors）避免刷屏。
 */
export async function getDocumentProcessing(
  catalogId: number,
): Promise<ProcessingStatus> {
  const res = await httpClient.get<ProcessingStatus>(
    `${BASE}/${catalogId}/processing`,
    { silentErrors: true },
  );
  return res.data;
}

/** 登记处理任务（RETRY / REINDEX）—— **admin-only**，非 admin 得 403。 */
export async function createDocumentJob(
  catalogId: number,
  kind: DocumentJobKind,
): Promise<DocumentJobResult> {
  const res = await httpClient.post<DocumentJobResult>(
    `${BASE}/${catalogId}/jobs`,
    { kind },
    { silentErrors: true },
  );
  return res.data;
}

// ---------------------------------------------------------------------------
// 文档业务版本（批 1：换版 + 版本历史）
// ---------------------------------------------------------------------------

/** 版本状态：待发布 / 现行 / 已被替换。 */
export type DocumentVersionStatus = "PENDING" | "PUBLISHED" | "SUPERSEDED";

/** 版本历史行（GET /documents/{catalogId}/versions，version_no 降序）。 */
export interface DocumentVersionRow {
  id: number;
  versionNo: number;
  versionLabel: string;
  status: DocumentVersionStatus;
  sha256: string | null;
  mimeType: string | null;
  fileSize: number | null;
  effectiveAt: string | null;
  createdBy: string | null;
  createdAt: string;
}

/** 换版回执（POST /documents/{catalogId}/versions，202）。 */
export interface VersionCreateReceipt {
  catalogId: number;
  versionId: number;
  versionNo: number;
  versionLabel: string;
  jobId: number;
  sourceStatus: string;
  processingStatus: string;
  publishedStatus: string;
}

/** 换版可选元数据（与 upload-async 不同：不接收 documentType/securityLevel）。 */
export interface VersionCreateOpts {
  versionLabel?: string;
  effectiveDate?: string;
}

/**
 * 换版：上传新字节并登记 PENDING 版本 + QUEUED 处理任务（**admin-only**）。
 *
 * 与 `uploadDocumentAsync` 同款 transport：裸 `axios.postForm` + `authHeaders`
 * （httpClient 的 JSON Content-Type 会毁 FormData）。端点是批 0 同批部署，
 * **不需要** 404/开关 409 的回落逻辑；409（同字节 / 活动任务）按既有错误约定
 * 原样抛出，由调用方 `pickErrorMessage` 展示后端文案。
 *
 * `idempotencyKey` 与 upload-async 一样可显式传入：同一次换版重试复用同一键。
 */
export async function createDocumentVersion(
  catalogId: number,
  file: File,
  opts: VersionCreateOpts = {},
  idempotencyKey: string = newIdempotencyKey(),
): Promise<VersionCreateReceipt> {
  const form = new FormData();
  form.append("file", file);
  if (opts.versionLabel) form.append("versionLabel", opts.versionLabel);
  if (opts.effectiveDate) form.append("effectiveDate", opts.effectiveDate);

  const res = await axios.postForm<VersionCreateReceipt>(
    `${API_BASE_URL}${BASE}/${catalogId}/versions`,
    form,
    { headers: authHeaders({ "Idempotency-Key": idempotencyKey }) },
  );
  return res.data;
}

/** 版本历史（有密级权限即可）：`version_no` 降序，含历史 SUPERSEDED。 */
export async function listDocumentVersions(
  catalogId: number,
): Promise<DocumentVersionRow[]> {
  const res = await httpClient.get<DocumentVersionRow[]>(
    `${BASE}/${catalogId}/versions`,
  );
  return res.data;
}

// ---------------------------------------------------------------------------
// 解析产物（批 2a：解析 run 清单 + 块分页 + 块复核）
// ---------------------------------------------------------------------------

/** 解析运行质量状态：就绪 / 处理中 / 失败。 */
export type ParseQualityStatus = "READY" | "PENDING" | "FAILED";

/** 块复核状态：未复核 / 已确认 / 已修正。 */
export type BlockReviewStatus = "AUTO" | "CONFIRMED" | "CORRECTED";

/** 块复核动作：确认 / 修正。 */
export type BlockReviewAction = "CONFIRM" | "CORRECT";

/** 解析运行行（GET .../runs，run_no 降序；GET .../blocks 的 `run` 字段同源）。 */
export interface ParseRunRow {
  id: number;
  runNo: number;
  parserName: string;
  schemaVersion: number;
  blockCount: number | null;
  pageCount: number | null;
  qualityStatus: ParseQualityStatus;
  supersedesId: number | null;
  createdAt: string | null;
}

/** 块定位（JSONB；各字段可空）。 */
export interface ParseBlockLocator {
  page?: number | null;
  paragraphNo?: number | null;
  sectionName?: string | null;
}

/** 解析块行（GET .../blocks）。 */
export interface ParseBlockRow {
  blockId: string;
  blockNo: number;
  blockType: string;
  text: string;
  originalText: string;
  locator: ParseBlockLocator | null;
  revision: number;
  reviewStatus: BlockReviewStatus;
}

/** 块分页响应：游标 = 本页最后一块的 block_no（null = 没有下一页）。 */
export interface ParseBlocksPage {
  run: ParseRunRow;
  blocks: ParseBlockRow[];
  nextCursor: number | null;
}

/** 块分页查询参数（undefined 的键由 axios 自动丢弃）。 */
export interface ParseBlockQuery {
  runId?: number;
  page?: number;
  blockType?: string;
  limit?: number;
  cursor?: number;
}

/** 块复核请求体（expectedRevision 必填：防 CAS 盲写）。 */
export interface ParseBlockReviewBody {
  action: BlockReviewAction;
  correctedText?: string;
  expectedRevision: number;
}

/** 解析运行清单（run_no 降序，含 FAILED / PENDING）。 */
export async function listParseRuns(
  catalogId: number,
  versionId: number,
): Promise<ParseRunRow[]> {
  const res = await httpClient.get<ParseRunRow[]>(
    `${BASE}/${catalogId}/versions/${versionId}/runs`,
  );
  return res.data;
}

/**
 * 解析块分页（block_no 升序）。
 *
 * 不传 `runId` 时后端缺省取**最新 READY run**；版本没有 READY run ⇒ 404。
 * 续传把上一页的 `nextCursor` 传回 `cursor`。
 */
export async function listParseBlocks(
  catalogId: number,
  versionId: number,
  opts: ParseBlockQuery = {},
): Promise<ParseBlocksPage> {
  const res = await httpClient.get<ParseBlocksPage>(
    `${BASE}/${catalogId}/versions/${versionId}/blocks`,
    {
      params: {
        runId: opts.runId,
        page: opts.page,
        blockType: opts.blockType,
        limit: opts.limit,
        cursor: opts.cursor,
      },
    },
  );
  return res.data;
}

/**
 * 块复核（CONFIRM / CORRECT，**admin-only**）。
 *
 * `expectedRevision` 必须带客户端读到的当前值：与服务端不符 ⇒ 409
 *（「块已被他人修订，请刷新后重试」），由调用方 `pickErrorMessage` 展示。
 */
export async function reviewParseBlock(
  catalogId: number,
  versionId: number,
  blockId: string,
  body: ParseBlockReviewBody,
): Promise<void> {
  await httpClient.post(
    `${BASE}/${catalogId}/versions/${versionId}/blocks/${blockId}/review`,
    body,
  );
}


/** 语义检索文档 chunks。 */
export async function searchDocuments(
  q: string,
  opts: {
    securityLevel?: string;
    topK?: number;
  } = {},
): Promise<RagSearchResult[]> {
  const params = new URLSearchParams({ q });
  if (opts.securityLevel) params.set("securityLevel", opts.securityLevel);
  if (opts.topK != null) params.set("topK", String(opts.topK));
  const res = await httpClient.post<RagSearchResult[]>(
    `${BASE}/search?${params.toString()}`,
    {}, // POST body required
  );
  return res.data;
}

// ---------------------------------------------------------------------------
// Doc-Qa SSE client (documents-knowledge-qa, Task 7)
// ---------------------------------------------------------------------------

function evTypeToKind(t: string | undefined): DocQaSseEvent["kind"] {
  switch (t) {
    case "qa_meta": return "meta";
    case "qa_citations": return "citations";
    case "token": return "token";
    case "qa_done": return "done";
    case "error": return "error";
    default: return "error";
  }
}

export async function searchDocumentsQa(
  payload: DocQaRequestPayload,
  onEvent: (event: DocQaSseEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  // SSE 流式 —— 走裸 fetch，不经 httpClient 拦截器，
  // 故用 authHeaders()（SSOT）手动注入 Authorization + X-Tenant-Id。
  const res = await fetch("/api/v1/documents/qa", {
    method: "POST",
    credentials: "include",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    // 按 \n\n 拆 SSE event
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";
    for (const part of parts) {
      const dataLine = part.split("\n").find((l) => l.startsWith("data: "));
      if (!dataLine) continue;
      const dataStr = dataLine.slice("data: ".length);
      try {
        const obj = JSON.parse(dataStr);
        // kind 由 event 字段推断
        const evType = part.split("\n").find((l) => l.startsWith("event: "))?.slice("event: ".length).trim();
        onEvent({ ...obj, kind: evTypeToKind(evType) });
      } catch {
        // 跳过解析失败
      }
    }
  }
}
