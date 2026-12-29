/** 标准响应样本客户端（CHAT-01 · V1.5.1 A 线）。
 *
 * 后端（`app/api/v1/answer_samples.py`，前缀 `/api/v1/answer-samples`）：
 * - `GET  /answer-samples/capabilities`  样本能力探测（`enabled` 决定是否显示演示面板）
 * - `GET  /answer-samples/procurement`   采购样本回答卡（D1–D7 真值锚点）
 * - `GET  /answer-samples/production`    生产样本回答卡（110/150 = 73.33%）
 *
 * ⚠️ 样本是**演练数据**（总控 §9.1 公布的 D1–D7 / 生产双行），不是已核定的业务
 * 口径；开关 `ENABLE_ANSWER_SAMPLES` 默认关 ⇒ 未开启时样本端点 404。
 *
 * 多值参数用**逗号分隔**（axios 默认把数组序列化成 `key[]=v`，与 FastAPI 的
 * `str` 读取对不上 ⇒ 静默空过滤）。
 */

import { httpClient } from "./client";
import { normalizeAnswerCard } from "../utils/answerCard";
import type { AnswerCardModel } from "../types/answerCard";

const BASE = "/answer-samples";

export interface AnswerSampleCapabilities {
  enabled: boolean;
  datasets: string[];
}

export interface ProcurementAnswerSampleQuery {
  orgs?: string[];
  suppliers?: string[];
  groupBy?: "none" | "supplier" | "promiseDate";
  offset?: number;
  limit?: number;
  sortBy?: string;
  sortOrder?: "asc" | "desc";
  scenario?: "default" | "adjusted";
  includeOtherUnits?: boolean;
}

export interface ProductionAnswerSampleQuery {
  scenario?: "default" | "zero";
  groupBy?: string;
  offset?: number;
  limit?: number;
}

function toParams(
  query: ProcurementAnswerSampleQuery | ProductionAnswerSampleQuery,
): Record<string, string | number | boolean> {
  const out: Record<string, string | number | boolean> = {};
  const procurement = query as ProcurementAnswerSampleQuery;
  if (procurement.orgs?.length) out.orgs = procurement.orgs.join(",");
  if (procurement.suppliers?.length) out.suppliers = procurement.suppliers.join(",");
  if (procurement.groupBy !== undefined) out.groupBy = procurement.groupBy;
  if (query.offset !== undefined) out.offset = query.offset;
  if (query.limit !== undefined) out.limit = query.limit;
  if (procurement.sortBy !== undefined) out.sortBy = procurement.sortBy;
  if (procurement.sortOrder !== undefined) out.sortOrder = procurement.sortOrder;
  if (procurement.scenario !== undefined) out.scenario = procurement.scenario;
  if (procurement.includeOtherUnits !== undefined) {
    out.includeOtherUnits = procurement.includeOtherUnits;
  }
  return out;
}

/** 样本能力探测（未开启时 `enabled=false`）。 */
export async function getAnswerSampleCapabilities(): Promise<AnswerSampleCapabilities> {
  const res = await httpClient.get<AnswerSampleCapabilities>(`${BASE}/capabilities`);
  return res.data;
}

/**
 * 采购样本回答卡。
 *
 * 返回**已收窄**的卡片模型；形状不符 ⇒ `null`（渲染层整块不渲染）。
 * 404（样本未启用）由 httpClient 抛给调用方处理。
 */
export async function getProcurementAnswerSample(
  query: ProcurementAnswerSampleQuery = {},
): Promise<AnswerCardModel | null> {
  // 样本 403/失败由面板自己的状态横幅呈现；不弹全局错误 toast（进入对话页不打扰）。
  const res = await httpClient.get(`${BASE}/procurement`, {
    params: toParams(query),
    silentErrors: true,
  });
  return normalizeAnswerCard(res.data);
}

/** 生产样本回答卡（合计完成 / 合计计划，不是行比例的平均）。 */
export async function getProductionAnswerSample(
  query: ProductionAnswerSampleQuery = {},
): Promise<AnswerCardModel | null> {
  const res = await httpClient.get(`${BASE}/production`, {
    params: toParams(query),
    silentErrors: true,
  });
  return normalizeAnswerCard(res.data);
}
