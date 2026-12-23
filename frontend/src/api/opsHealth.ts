import { httpClient } from "./client";
import type {
  OpsHealthEpisode,
  OpsHealthMode,
  OpsHealthReport,
} from "../types/opsHealth";

const BASE = "/ops-health";

/** 拉取服务健康报告（admin-only）。 */
export async function fetchOpsHealthReport(
  mode: OpsHealthMode = "live",
): Promise<OpsHealthReport> {
  const res = await httpClient.get<OpsHealthReport>(`${BASE}/report`, { params: { mode } });
  return res.data;
}

/** 拉取告警周期与恢复记录（admin-only）。 */
export async function fetchOpsHealthAlerts(): Promise<OpsHealthEpisode[]> {
  const res = await httpClient.get<OpsHealthEpisode[]>(`${BASE}/alerts`);
  return res.data;
}
