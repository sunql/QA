/** CHAT-02 分析面 API（明细下钻 / 收藏 / 分析报告）。
 *
 * ⚠️ 前端**只呈现**：合计、单位、行数全部来自服务端（`/api/v1/chat-analysis`），
 *   本文件不做任何算术、不从当前页行数推算总量。
 *
 * 判权语义（服务端负责，前端只如实呈现结果）：
 * - 收藏**只存查询定义**（问题 + 筛选），**不含结果**；
 * - 重新打开收藏 / 下载 / 分享解析 ⇒ 服务端**按当前权限重新查询并重新生成**；
 * - 撤权后旧链接拿不到旧汇总（要么按新范围重建，要么被拒绝）。
 */

import { httpClient } from "./client";

const BASE = "/chat-analysis";

/** 筛选定义（与后端 `ChatFilterDefinition` 同形；字段名 camelCase）。 */
export interface ChatFilterDefinition {
  orgCodes: string[];
  supplierKeys: string[];
  materialKeys: string[];
  dateFrom: string | null;
  dateTo: string | null;
  monthsBack: number;
  minOverdueDays: number | null;
  overdueOnly: boolean;
}

/** 空筛选（不做隐式默认，避免把「没选」和「选了空集」混同）。 */
export const EMPTY_CHAT_FILTER: ChatFilterDefinition = Object.freeze({
  orgCodes: [],
  supplierKeys: [],
  materialKeys: [],
  dateFrom: null,
  dateTo: null,
  monthsBack: 12,
  minOverdueDays: null,
  overdueOnly: false,
});

/** 下钻请求。 */
export interface ChatDrilldownRequest {
  /** 业务对象码；可省略（服务端由指标键反查挂载对象）。 */
  objectCode?: string | null;
  metricCode?: string | null;
  question?: string | null;
  executionId?: string | null;
  /** V1.5.2：A1 运行号 —— 服务端据此重建对象 / 筛选 / 授权快照（拒绝改写）。 */
  runId?: string | null;
  filters: ChatFilterDefinition;
  offset?: number;
  limit?: number;
}

/** 下钻响应（`state` 三态分离：READY / EMPTY / UNAVAILABLE）。 */
export interface ChatDrilldownRead {
  state: "READY" | "EMPTY" | "UNAVAILABLE";
  reason: string | null;
  detail: string | null;
  objectCode: string;
  metricCode: string | null;
  executionId: string | null;
  total: number | null;
  offset: number;
  limit: number;
  nextOffset: number | null;
  rows: Record<string, unknown>[];
  summary: Record<string, unknown> | null;
  excludedRows: Record<string, unknown>[];
  filters: ChatFilterDefinition | null;
  unit: string | null;
  mixedUnits: boolean;
  semanticVersion: string | null;
  semanticReleaseId: number | null;
  queryHash: string | null;
  warnings: string[];
}

/** 收藏条目（**只有定义**，没有结果字段）。 */
export interface ChatFavoriteRead {
  id: number;
  title: string;
  question: string;
  objectCode: string;
  metricCode: string | null;
  filters: ChatFilterDefinition;
  createdAt: string | null;
  updatedAt: string | null;
}

/** 重新打开收藏的结果（服务端按当前权限重查）。 */
export interface ChatFavoriteOpenRead {
  favorite: ChatFavoriteRead;
  drilldown: ChatDrilldownRead;
}

/** 分析件快照（口径 / 版本 / 来源 / 缺口）。 */
export interface ChatExportSnapshot {
  generatedAt: string;
  objectCode: string;
  metricCode: string | null;
  caliber: string;
  source: string;
  semanticVersion: string | null;
  semanticReleaseId: number | null;
  queryHash: string | null;
  unit: string | null;
  mixedUnits: boolean;
  totalRows: number | null;
  exportedRows: number;
  truncated: boolean;
  gaps: string[];
}

/** 分析件元信息（**不含字节**）。 */
export interface ChatExportRead {
  id: number;
  title: string;
  question: string;
  format: "excel" | "report";
  downloadPath: string;
  sharePath: string | null;
  revoked: boolean;
  snapshot: ChatExportSnapshot;
  createdAt: string | null;
}

export async function drilldownChat(
  request: ChatDrilldownRequest,
): Promise<ChatDrilldownRead> {
  const res = await httpClient.post<ChatDrilldownRead>(
    `${BASE}/drilldown`,
    request,
  );
  return res.data;
}

export async function createChatFavorite(input: {
  title: string;
  question: string;
  objectCode?: string | null;
  metricCode?: string | null;
  runId?: string | null;
  filters: ChatFilterDefinition;
}): Promise<ChatFavoriteRead> {
  const res = await httpClient.post<ChatFavoriteRead>(`${BASE}/favorites`, input);
  return res.data;
}

export async function listChatFavorites(): Promise<ChatFavoriteRead[]> {
  const res = await httpClient.get<ChatFavoriteRead[]>(`${BASE}/favorites`);
  return res.data;
}

export async function openChatFavorite(
  favoriteId: number,
): Promise<ChatFavoriteOpenRead> {
  const res = await httpClient.post<ChatFavoriteOpenRead>(
    `${BASE}/favorites/${favoriteId}/open`,
    {},
  );
  return res.data;
}

export async function deleteChatFavorite(favoriteId: number): Promise<void> {
  await httpClient.delete(`${BASE}/favorites/${favoriteId}`);
}

export async function createChatExport(input: {
  title?: string | null;
  question: string;
  objectCode?: string | null;
  metricCode?: string | null;
  runId?: string | null;
  filters: ChatFilterDefinition;
  format: "excel" | "report";
}): Promise<ChatExportRead> {
  const res = await httpClient.post<ChatExportRead>(`${BASE}/exports`, input);
  return res.data;
}

export async function listChatExports(): Promise<ChatExportRead[]> {
  const res = await httpClient.get<ChatExportRead[]>(`${BASE}/exports`);
  return res.data;
}

/** 下载分析件（服务端**按当前权限重新生成**字节；返回 blob）。 */
export async function downloadChatExport(exportId: number): Promise<Blob> {
  const res = await httpClient.get(`${BASE}/exports/${exportId}/download`, {
    responseType: "blob",
  });
  return res.data as Blob;
}

/** 分享令牌（**不是**公开地址：接收人仍须带自己的身份重新判权）。 */
export async function shareChatExport(exportId: number): Promise<string> {
  const res = await httpClient.post<{ sharePath: string }>(
    `${BASE}/exports/${exportId}/share`,
    {},
  );
  return res.data.sharePath;
}
