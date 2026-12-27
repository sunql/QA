/** OPS-01 · V1.5.1 D 线 —— AI 运营指标 API 客户端。
 *
 * 端点（`ENABLE_OPS_METRICS` 关闭时服务端 404）：
 * - `GET /ops-metrics/summary`    按维度分组的运营指标汇总；
 * - `GET /ops-metrics/executions`  执行明细（脱敏；与汇总同源 ⇒ 可复算）；
 * - `GET /ops-metrics/dictionary`  指标字典（口径 SSOT）。
 */

import { httpClient } from "./client";
import type {
  OpsExecutionList,
  OpsMetricDictionary,
  OpsMetricsQuery,
  OpsMetricsSummary,
} from "../types/opsMetrics";

const BASE = "/ops-metrics";

/** 拉取运营指标汇总。 */
export async function fetchOpsMetricsSummary(
  params?: OpsMetricsQuery,
): Promise<OpsMetricsSummary> {
  const res = await httpClient.get<OpsMetricsSummary>(`${BASE}/summary`, { params });
  return res.data;
}

/** 拉取执行明细（脱敏）。 */
export async function fetchOpsMetricExecutions(
  params?: OpsMetricsQuery & { offset?: number; limit?: number },
): Promise<OpsExecutionList> {
  const res = await httpClient.get<OpsExecutionList>(`${BASE}/executions`, { params });
  return res.data;
}

/** 拉取指标字典（口径说明）。 */
export async function fetchOpsMetricDictionary(): Promise<OpsMetricDictionary> {
  const res = await httpClient.get<OpsMetricDictionary>(`${BASE}/dictionary`);
  return res.data;
}

/** 同权限导出（CSV；服务端按当前身份重验范围后返回 blob）。 */
export async function fetchOpsMetricsExport(
  params?: OpsMetricsQuery,
): Promise<Blob> {
  const res = await httpClient.get(`${BASE}/export`, {
    params,
    responseType: "blob",
  });
  return res.data as Blob;
}
