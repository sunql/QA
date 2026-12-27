/** ONT-07 · 本体画布 API 客户端（多视图统一对象标识）。
 *
 * 路由（后端 ``backend/app/api/v1/ontology_canvas.py``）：
 * - GET  ``/ontology/canvas``            画布图（节点 / 边 / 分组）
 * - GET  ``/ontology/canvas/list``       列表视图（**同一把 objectKey**）
 * - GET  ``/ontology/canvas/cards``      卡片视图（分组键与卡片视图同一处算出）
 * - GET  ``/ontology/canvas/tree``       层级树视图
 * - GET  ``/ontology/canvas/classes/{code}`` 节点详情（含 ``baseDigest``）
 * - POST ``/ontology/canvas/validate``   写前校验 + 影响预览（**零写入**）
 * - POST ``/ontology/canvas/drafts``     编辑提交 → **INT-02 草稿**（admin）
 *
 * ⚠️ **读开放**：本体类是共享知识资产 ⇒ 画布只读面对所有登录用户开放；
 * **写**（``POST /drafts``）由后端 ``requireAdmin`` 兜底（前端只作提示）。
 */

import { httpClient } from "./client";
import { getDraft } from "./knowledgeDrafts";
import type {
  CanvasCards,
  CanvasDimension,
  CanvasDraft,
  CanvasEdit,
  CanvasGraph,
  CanvasList,
  CanvasNodeDetail,
  CanvasTree,
  CanvasValidation,
} from "../types/ontologyCanvas";

const BASE = "/ontology/canvas";

/** 画布图查询参数。 */
export interface CanvasGraphQuery {
  dimension?: CanvasDimension;
  query?: string;
  onlyPending?: boolean;
  includeObjects?: boolean;
  /** 局部展开的聚焦对象键（空 ⇒ 全量） */
  focus?: string;
  /** 局部展开跳数（0 ⇒ 只返回焦点） */
  depth?: number;
}

/** 读画布图。 */
export async function getCanvasGraph(query: CanvasGraphQuery = {}): Promise<CanvasGraph> {
  const res = await httpClient.get<CanvasGraph>(BASE, { params: query });
  return res.data;
}

/** 读列表视图（与画布**同一把 objectKey**）。 */
export async function getCanvasList(
  query: { query?: string; includeObjects?: boolean } = {},
): Promise<CanvasList> {
  const res = await httpClient.get<CanvasList>(`${BASE}/list`, { params: query });
  return res.data;
}

/** 读卡片视图（分组）。 */
export async function getCanvasCards(
  dimension: CanvasDimension = "type",
): Promise<CanvasCards> {
  const res = await httpClient.get<CanvasCards>(`${BASE}/cards`, {
    params: { dimension },
  });
  return res.data;
}

/** 读层级树视图。 */
export async function getCanvasTree(): Promise<CanvasTree> {
  const res = await httpClient.get<CanvasTree>(`${BASE}/tree`);
  return res.data;
}

/** 读节点详情（属性 / 物理映射 / 关联知识 + 基线摘要）。 */
export async function getCanvasClassDetail(code: string): Promise<CanvasNodeDetail> {
  const res = await httpClient.get<CanvasNodeDetail>(
    `${BASE}/classes/${encodeURIComponent(code)}`,
  );
  return res.data;
}

/** 写前校验 + 影响预览（**零写入**）。 */
export async function validateCanvasEdits(
  edits: CanvasEdit[],
): Promise<CanvasValidation> {
  const res = await httpClient.post<CanvasValidation>(`${BASE}/validate`, { edits });
  return res.data;
}

/** 画布错误码（后端 409 文案约定「CODE:说明」⇒ 从错误文案前缀取码）。 */
export const CANVAS_ERROR_CODES = [
  "ONT07_DRAFT_DISABLED",
  "ONT07_EDIT_REJECTED",
  "ONT07_EDIT_NOT_DRAFTABLE",
] as const;

/** 画布错误码类型。 */
export type CanvasErrorCode = (typeof CANVAS_ERROR_CODES)[number];

/**
 * 从错误对象取画布错误码。
 *
 * ⚠️ 后端错误响应的**结构化码**在 `details.code`，但前端统一的
 * `normalizeError` 只把响应体顶层的 `error` 文案放进 `AppError.message`
 * ⇒ 这里按后端约定的「`CODE:说明`」前缀取码（取不到 ⇒ `null`）。
 */
export function canvasErrorCode(error: unknown): CanvasErrorCode | null {
  const message = error instanceof Error ? error.message : "";
  const prefix = (message.split(":")[0] ?? "").trim();
  const known = CANVAS_ERROR_CODES as readonly string[];
  return known.includes(prefix) ? (prefix as CanvasErrorCode) : null;
}

/** 提交画布编辑 → **INT-02 草稿**（生效版发布前不变）。
 *
 * ⚠️ 后端在草稿层未启用（``ENABLE_KNOWLEDGE_DRAFT`` 关闭）时返回 409
 * ``ONT07_DRAFT_DISABLED`` ⇒ 调用方据此提示「草稿层未启用」。
 * ⚠️ ``silentErrors``：本页要按错误码给**不同的业务提示** ⇒ 不弹全局 toast
 * （避免同一次失败弹两条消息），由调用方统一处理。
 */
export async function submitCanvasDraft(
  draftKey: string,
  edits: CanvasEdit[],
): Promise<CanvasDraft> {
  const res = await httpClient.post<CanvasDraft>(`${BASE}/drafts`, {
    draftKey,
    edits,
  }, { silentErrors: true });
  return res.data;
}

/** 重新打开已保存的草稿（C1 契约：``GET /api/v1/knowledge-drafts/{draftKey}``）。
 *
 * ⚠️ 只读：用于保存后离开重进时核对后端持久化结果。
 * ⚠️ 实现委托给统一草稿客户端 `knowledgeDrafts`（旧导出保持兼容）。
 */
export async function getCanvasDraft(draftKey: string): Promise<CanvasDraft> {
  // 旧调用形态：单参数 GET（保持既有客户端契约测试不变）
  return (await getDraft(draftKey)) as unknown as CanvasDraft;
}
