import axios from "axios";
import { httpClient, showMessageError } from "./client";
import { API_BASE_URL, LONG_RUNNING_TIMEOUT_MS } from "../config";
import { authHeaders } from "./authHeaders";
import { i18n } from "../i18n";
import type {
  BatchRelationRequest,
  BatchRelationResult,
  BatchTemplateKind,
  OntologyClass,
  OntologyClassCreate,
  OntologyClassUpdate,
  OntologyProperty,
  OntologyPropertyCreate,
  OntologyPropertyUpdate,
  OntologyMetric,
  OntologyMetricCreate,
  OntologyMetricUpdate,
  OntologyJoin,
  OntologyJoinCreate,
  OntologySemanticRelation,
  OntologySemanticRelationCreate,
  OntologyCsvParseResult,
  RelationBackfillResult,
  OntologySearchHit,
  EmbeddingSyncMissingResult,
  GraphSyncMissingResult,
} from "../types/ontology";
import type {
  ClassGroupingDimension,
  OntologyClassGrouping,
} from "../types/ontologyClassGrouping";

const BASE = "/ontology";

// ===== Class =====

/**
 * 同一参数的**在途请求单飞**（single-flight）。
 *
 * 为什么：本体页上多个组件（父列表 / ClassTab / 对象工作台）会在同一时刻要
 * 「活类列表」⇒ 并发打出**完全相同**的 GET /ontology/classes?includeExpired=false
 * ⇒ 命中后端 30 次/分钟的 IP 限额 ⇒ 前端报「请求过于频繁」。
 * 这里把并发的同参请求合并成一次 ⇒ 后端只看到一个请求。
 */
const _listClassesInflight = new Map<boolean, Promise<OntologyClass[]>>();

/**
 * 本体类**卡片视图**分组（V1.2 计划 §3.1）。
 *
 * ⚠️ 路径必须在 `/classes/{id}` 之前命中 —— 后端已按声明顺序把
 * `/classes/grouping` 放在前面（否则 `grouping` 会被当成 `{id}` 解析）。
 */
export async function getClassGrouping(
  dimension: ClassGroupingDimension = "type",
): Promise<OntologyClassGrouping> {
  const res = await httpClient.get<OntologyClassGrouping>(
    `${BASE}/classes/grouping`,
    { params: { dimension } },
  );
  return res.data;
}

export async function listClasses(options?: { includeExpired?: boolean }): Promise<OntologyClass[]> {
  const includeExpired = options?.includeExpired ?? false;
  const inflight = _listClassesInflight.get(includeExpired);
  if (inflight) return inflight;
  const request = httpClient
    .get<OntologyClass[]>(`${BASE}/classes`, {
      params: { includeExpired },
    })
    .then((res) => res.data)
    .finally(() => {
      _listClassesInflight.delete(includeExpired);
    });
  _listClassesInflight.set(includeExpired, request);
  return request;
}

export async function listClassVersions(className: string): Promise<OntologyClass[]> {
  const res = await httpClient.get<OntologyClass[]>(
    `${BASE}/classes/${encodeURIComponent(className)}/versions`
  );
  return res.data;
}

export async function getClass(id: number): Promise<OntologyClass> {
  const res = await httpClient.get<OntologyClass>(`${BASE}/classes/${id}`);
  return res.data;
}

export async function createClass(payload: OntologyClassCreate): Promise<OntologyClass> {
  const res = await httpClient.post<OntologyClass>(`${BASE}/classes`, payload);
  return res.data;
}

export async function updateClass(
  id: number,
  payload: OntologyClassUpdate
): Promise<OntologyClass> {
  const res = await httpClient.put<OntologyClass>(`${BASE}/classes/${id}`, payload);
  return res.data;
}

export async function deleteClass(id: number): Promise<void> {
  await httpClient.delete(`${BASE}/classes/${id}`);
}

export async function restoreClass(id: number): Promise<void> {
  await httpClient.post(`${BASE}/classes/${id}/restore`);
}

// ===== Property =====

export async function listPropertiesByClass(
  classId: number
): Promise<OntologyProperty[]> {
  const res = await httpClient.get<OntologyProperty[]>(
    `${BASE}/classes/${classId}/properties`
  );
  return res.data;
}

/** 跨类列出全部本体属性（本体属性管理页 /ontology-properties 专用）。
 *  不带任何过滤条件；管理页自己做 className 过滤。 */
export async function listAllProperties(): Promise<OntologyProperty[]> {
  const res = await httpClient.get<OntologyProperty[]>(`${BASE}/properties`);
  return res.data;
}

export async function getProperty(id: number): Promise<OntologyProperty> {
  const res = await httpClient.get<OntologyProperty>(`${BASE}/properties/${id}`);
  return res.data;
}

export async function createProperty(
  payload: OntologyPropertyCreate
): Promise<OntologyProperty> {
  const res = await httpClient.post<OntologyProperty>(`${BASE}/properties`, payload);
  return res.data;
}

export async function updateProperty(
  id: number,
  payload: OntologyPropertyUpdate
): Promise<OntologyProperty> {
  const res = await httpClient.put<OntologyProperty>(`${BASE}/properties/${id}`, payload);
  return res.data;
}

export async function deleteProperty(id: number): Promise<void> {
  await httpClient.delete(`${BASE}/properties/${id}`);
}

// ===== Metric =====

export async function listMetrics(): Promise<OntologyMetric[]> {
  const res = await httpClient.get<OntologyMetric[]>(`${BASE}/metrics`);
  return res.data;
}

export async function getMetric(id: number): Promise<OntologyMetric> {
  const res = await httpClient.get<OntologyMetric>(`${BASE}/metrics/${id}`);
  return res.data;
}

export async function createMetric(
  payload: OntologyMetricCreate
): Promise<OntologyMetric> {
  const res = await httpClient.post<OntologyMetric>(`${BASE}/metrics`, payload);
  return res.data;
}

export async function updateMetric(
  id: number,
  payload: OntologyMetricUpdate
): Promise<OntologyMetric> {
  const res = await httpClient.put<OntologyMetric>(`${BASE}/metrics/${id}`, payload);
  return res.data;
}

export async function deleteMetric(id: number): Promise<void> {
  await httpClient.delete(`${BASE}/metrics/${id}`);
}

// ===== Join =====

export async function listJoins(): Promise<OntologyJoin[]> {
  const res = await httpClient.get<OntologyJoin[]>(`${BASE}/joins`);
  return res.data;
}

export async function createJoin(payload: OntologyJoinCreate): Promise<OntologyJoin> {
  const res = await httpClient.post<OntologyJoin>(`${BASE}/joins`, payload);
  return res.data;
}

export async function deleteJoin(id: number): Promise<void> {
  await httpClient.delete(`${BASE}/joins/${id}`);
}

// ===== Semantic Relation =====

export async function listSemanticRelations(): Promise<OntologySemanticRelation[]> {
  const res = await httpClient.get<OntologySemanticRelation[]>(`${BASE}/relations`);
  return res.data;
}

export async function createSemanticRelation(
  payload: OntologySemanticRelationCreate
): Promise<OntologySemanticRelation> {
  const res = await httpClient.post<OntologySemanticRelation>(`${BASE}/relations`, payload);
  return res.data;
}

export async function deleteSemanticRelation(id: number): Promise<void> {
  await httpClient.delete(`${BASE}/relations/${id}`);
}

/** 一键补关系：join 全量入图 + X3 外键补 ref_class_id（幂等修复）。 */
export async function backfillRelations(): Promise<RelationBackfillResult> {
  const res = await httpClient.post<RelationBackfillResult>(
    `${BASE}/relations/backfill`,
    undefined,
    { timeout: LONG_RUNNING_TIMEOUT_MS }
  );
  return res.data;
}

// ===== Batch Relation Engine（通用批量关系引擎） =====

/** POST /ontology/batch 的临时等待预算（见 runOntologyBatch 注释）。 */
export const ONTOLOGY_BATCH_TIMEOUT_MS = 300_000;

/** POST /ontology/batch — 执行：syncGraph / inferJoins / applyManifest（任选其一或多个）。
 *
 * 超时 300s 是批量接口的**临时等待预算**（生产实测可贴近 nginx 300s 硬上限），
 * 不代表所有长操作都用 5 分钟——其余长操作仍走 LONG_RUNNING_TIMEOUT_MS(280s)。
 * 长期方案：202 + 后台任务 + 轮询进度（参考研究线 bg-task 架构），届时移除本预算。
 */
export async function runOntologyBatch(payload: BatchRelationRequest): Promise<BatchRelationResult> {
  const res = await httpClient.post<BatchRelationResult>(`${BASE}/batch`, payload, {
    timeout: ONTOLOGY_BATCH_TIMEOUT_MS,
  });
  return res.data;
}

/** POST /ontology/batch/preview — 只读预览：推断候选 + 冲突预判计数，不写库。 */
export async function previewOntologyBatch(
  payload: BatchRelationRequest
): Promise<BatchRelationResult> {
  const res = await httpClient.post<BatchRelationResult>(`${BASE}/batch/preview`, payload, {
    timeout: LONG_RUNNING_TIMEOUT_MS,
  });
  return res.data;
}

/**
 * GET /ontology/batch/template?kind=joins|relations
 * 下载 CSV 模板（UTF-8 BOM，Excel 友好）。
 */
export async function downloadBatchTemplate(kind: BatchTemplateKind): Promise<Blob> {
  const res = await httpClient.get(`${BASE}/batch/template`, {
    params: { kind },
    responseType: "blob",
  });
  return res.data as unknown as Blob;
}

/** POST /ontology/batch/parse-csv — 上传 CSV 清单 → 按类名反解为 manifest JSON。
 *
 * 走 axios.postForm 而非 httpClient：httpClient 实例默认 `Content-Type: application/json`，
 * 会让 axios 不自动补 multipart boundary，后端 `request.form()` 读不到 kind/file → 422
 * missing field（与 document.ts 上传一致绕开 httpClient）。显式携带 auth 头，失败 toast
 * 文案镜像 httpClient 拦截器，再 rethrow 供调用方兜底。
 */
export async function parseBatchCsv(
  file: File,
  kind: BatchTemplateKind = "relations"
): Promise<OntologyCsvParseResult> {
  const form = new FormData();
  form.append("kind", kind);
  form.append("file", file);
  try {
    const res = await axios.postForm<OntologyCsvParseResult>(
      `${API_BASE_URL}${BASE}/batch/parse-csv`,
      form,
      {
        headers: authHeaders(),
      }
    );
    return res.data;
  } catch (error) {
    // 走裸 axios 的请求不经过拦截器 —— 用 client.ts 暴露的出口弹错，
    // 避免静态 ``message`` 调用脱离 React 上下文触发 antd 警告。
    showMessageError(_describeUploadError(error));
    throw error;
  }
}

/** 镜像 httpClient 拦截器的错误文案：后端 error/detail 优先，再按 status 兜底。 */
function _describeUploadError(error: unknown): string {
  const response = (error as { response?: { status?: number; data?: unknown } }).response;
  const status = response?.status;
  const data = response?.data as { error?: string; detail?: unknown } | undefined;
  if (typeof data?.error === "string" && data.error !== "") return data.error;
  if (typeof data?.detail === "string") return data.detail;
  if (typeof status === "number") return i18n.t("errors.requestFailedHttp", { status: String(status) });
  return i18n.t("errors.networkError");
}

// ===== Semantic Search =====

export async function searchOntology(
  q: string,
  options?: { topK?: number; type?: OntologySearchHit["type"] }
): Promise<OntologySearchHit[]> {
  const res = await httpClient.get<OntologySearchHit[]>(`${BASE}/search`, {
    params: { q, topK: options?.topK, type: options?.type },
  });
  return res.data;
}

// ===== Embedding 手动同步（向量对账） =====

/** 手动同步单个类向量：服务端重新生成 embedding 并覆盖 Milvus。 */
export async function syncClassEmbedding(id: number): Promise<void> {
  await httpClient.post(`${BASE}/classes/${id}/embedding`);
}

/** 向量对账：为 PG 有而 Milvus 缺失的类与属性补生成向量，返回摘要。 */
export async function syncMissingEmbeddings(): Promise<EmbeddingSyncMissingResult> {
  const res = await httpClient.post<EmbeddingSyncMissingResult>(
    `${BASE}/embeddings/sync-missing`,
    undefined,
    // 逐实体调 embedding（网络调用）+ Milvus 批量 flush ⇒ 耗时量级与
    // syncMissingGraph 同档，必须走长超时；漏传 ⇒ 30s 掐断 ⇒ 按钮必报错，
    // 而后端 handler 不随客户端断开被取消 ⇒ 「看起来失败其实已写入」。
    { timeout: LONG_RUNNING_TIMEOUT_MS }
  );
  return res.data;
}

/** 图谱对账：以 PG 为真源补齐 Neo4j 缺失的类/属性节点与边，返回摘要。 */
export async function syncMissingGraph(): Promise<GraphSyncMissingResult> {
  const res = await httpClient.post<GraphSyncMissingResult>(
    `${BASE}/graph/sync-missing`,
    undefined,
    { timeout: LONG_RUNNING_TIMEOUT_MS }
  );
  return res.data;
}
