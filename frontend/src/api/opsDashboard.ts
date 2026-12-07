/** 运行看板只读 API 客户端（批 5c T6）。
 *
 * `GET /ops-dashboard/summary`（挂载于 `/api/v1/ops-dashboard`；admin-only，
 * 非 admin 返回 403，非法参数返回 422）。响应为裸 DTO（无信封），键为 camelCase。
 *
 * 返回类型见 `../types/opsDashboard`，与后端 `ops_dashboard_schemas.py` 逐字段对齐。
 */

import { httpClient } from "./client";
import type {
  OpsDashboardSummary,
  OpsDashboardSummaryParams,
} from "../types/opsDashboard";

const PREFIX = "/ops-dashboard";

/**
 * 拉取看板汇总。
 *
 * 未传的查询参数以 `undefined` 传给 axios（axios 自动从 URL 中省略），
 * 由后端套用默认值（windowHours=24、recallEngine=baseline）。
 */
export async function fetchOpsDashboardSummary(
  params?: OpsDashboardSummaryParams,
): Promise<OpsDashboardSummary> {
  const res = await httpClient.get<OpsDashboardSummary>(`${PREFIX}/summary`, {
    params: {
      windowHours: params?.windowHours,
      recallEngine: params?.recallEngine,
    },
  });
  return res.data;
}
