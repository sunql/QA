/** 对象实例 / 指标 / 知识 / 证据定位 API（ONT-04 · V1.4）。
 *
 * 服务端开关 `ENABLE_OBJECT_KNOWLEDGE` 关闭时整组 404 ⇒ 调用方视为「新入口未启用」。
 */
import { httpClient } from "./client";
import type {
  InstanceList,
  InstanceQueryParams,
  KnowledgePanel,
  MetricExplanation,
  WorkbenchEvidence,
} from "../types/objectKnowledge";

const BASE = "/object-knowledge/workbench";

function toParams(query: InstanceQueryParams): Record<string, string | number> {
  const out: Record<string, string | number> = {};
  if (query.orgCodes?.length) out.orgCodes = query.orgCodes.join(",");
  if (query.supplierKeys?.length) out.supplierKeys = query.supplierKeys.join(",");
  if (query.materialKeys?.length) out.materialKeys = query.materialKeys.join(",");
  if (query.dateFrom) out.dateFrom = query.dateFrom;
  if (query.dateTo) out.dateTo = query.dateTo;
  if (query.monthsBack !== undefined) out.monthsBack = query.monthsBack;
  if (query.minOverdueDays !== undefined) out.minOverdueDays = query.minOverdueDays;
  if (query.overdueOnly !== undefined) out.overdueOnly = String(query.overdueOnly);
  if (query.offset !== undefined) out.offset = query.offset;
  if (query.limit !== undefined) out.limit = query.limit;
  return out;
}

export async function listObjectInstances(
  code: string,
  query: InstanceQueryParams = {},
): Promise<InstanceList> {
  const res = await httpClient.get<InstanceList>(
    `${BASE}/${encodeURIComponent(code)}/instances`,
    { params: toParams(query) },
  );
  return res.data;
}

export async function getObjectMetricExplanation(
  code: string,
  metricCode: string,
  query: InstanceQueryParams = {},
): Promise<MetricExplanation> {
  const res = await httpClient.get<MetricExplanation>(
    `${BASE}/${encodeURIComponent(code)}/metrics/${encodeURIComponent(metricCode)}`,
    { params: toParams(query) },
  );
  return res.data;
}

export async function getObjectKnowledge(
  code: string,
  options?: { silentErrors?: boolean },
): Promise<KnowledgePanel> {
  const url = `${BASE}/${encodeURIComponent(code)}/knowledge`;
  const res = options?.silentErrors
    ? await httpClient.get<KnowledgePanel>(url, { silentErrors: true })
    : await httpClient.get<KnowledgePanel>(url);
  return res.data;
}

export async function getObjectEvidence(
  code: string,
  evidenceId: number,
): Promise<WorkbenchEvidence> {
  const res = await httpClient.get<WorkbenchEvidence>(
    `${BASE}/${encodeURIComponent(code)}/evidence/${evidenceId}`,
  );
  return res.data;
}

/** 404 ⇒ 新入口未启用（服务端开关关闭）；其它错误是真错误。 */
export function isObjectKnowledgeNotEnabled(error: unknown): boolean {
  const status = (error as { response?: { status?: number } } | undefined)
    ?.response?.status;
  return status === 404;
}

export function isObjectKnowledgeForbidden(error: unknown): boolean {
  const status = (error as { response?: { status?: number } } | undefined)
    ?.response?.status;
  return status === 403;
}
