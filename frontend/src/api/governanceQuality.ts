/** GOV-01 · 质量联查 API 客户端（数据 / 本体 / 知识三域联查）。
 *
 * ⚠️ **权限口径**：读端点登录即可（但后端按可见范围裁剪 ⇒ 计数与明细同尺）；
 * 写端点（扫描 / 认领 / 整改 / 复检 / 批次列表）**admin 专属** ⇒ 非 admin
 * 不要调用（后端一律 403）。
 *
 * ⚠️ **计数不泄露**：本模块**不**提供任何「全量计数」的入口 —— 后端只给
 * `totalVisible`（可见集合的计数）⇒ 前端拿不到差分可用的全量。
 */

import { httpClient } from "./client";
import type {
  GovQualityIssue,
  GovQualityIssueEvent,
  GovQualityIssueParams,
  GovQualityRule,
  GovQualityScanBatch,
  GovQualityScanResult,
  GovQualitySummary,
  GovQualityTrend,
} from "../types/governanceQuality";

const BASE = "/governance/quality";

/** 规则清单（七类逐条）。 */
export async function listRules(): Promise<GovQualityRule[]> {
  const res = await httpClient.get<GovQualityRule[]>(`${BASE}/rules`);
  return res.data;
}

/** 问题台账（**只返回当前用户可见的**问题）。 */
export async function listIssues(
  params?: GovQualityIssueParams,
): Promise<GovQualityIssue[]> {
  const res = await httpClient.get<GovQualityIssue[]>(`${BASE}/issues`, {
    params: params ?? {},
  });
  return res.data;
}

/** 单条问题（不可见 ⇒ 404，不泄露存在性）。 */
export async function getIssue(id: number): Promise<GovQualityIssue> {
  const res = await httpClient.get<GovQualityIssue>(`${BASE}/issues/${id}`);
  return res.data;
}

/** 问题的状态流水（关闭有证明 + 复发可追溯）。 */
export async function listIssueEvents(
  id: number,
): Promise<GovQualityIssueEvent[]> {
  const res = await httpClient.get<GovQualityIssueEvent[]>(
    `${BASE}/issues/${id}/events`,
  );
  return res.data;
}

/** 汇总（**计数按可见范围裁剪**）。 */
export async function getSummary(): Promise<GovQualitySummary> {
  const res = await httpClient.get<GovQualitySummary>(`${BASE}/summary`);
  return res.data;
}

/** 趋势（近 N 天，按可见范围）。 */
export async function getTrend(days = 14): Promise<GovQualityTrend> {
  const res = await httpClient.get<GovQualityTrend>(`${BASE}/trend`, {
    params: { days },
  });
  return res.data;
}

/** 最近扫描批次（**admin 专属**；含逐类检查状态 = 未运行 vs 零问题的载体）。 */
export async function listScanBatches(
  limit = 20,
): Promise<GovQualityScanBatch[]> {
  const res = await httpClient.get<GovQualityScanBatch[]>(`${BASE}/batches`, {
    params: { limit },
  });
  return res.data;
}

/** 发起一次扫描（**admin 专属**）。
 *
 * ⚠️ ``silentErrors: true`` —— 扫描**开关关闭**时后端返回 404（对外「没有这个
 * 面」），那是**预期业务信号**而不是故障 ⇒ 由调用方给友好提示，
 * 不让全局拦截器再弹一次「请求失败 (HTTP 404)」。
 */
export async function runScan(): Promise<GovQualityScanResult> {
  const res = await httpClient.post<GovQualityScanResult>(
    `${BASE}/scan`,
    undefined,
    { silentErrors: true },
  );
  return res.data;
}

/** 认领 / 派单（**admin 专属**）。 */
export async function acknowledgeIssue(
  id: number,
  params?: { responsibleUser?: string; owner?: string },
): Promise<GovQualityIssue> {
  const res = await httpClient.post<GovQualityIssue>(
    `${BASE}/issues/${id}/acknowledge`,
    undefined,
    { params: params ?? {} },
  );
  return res.data;
}

/** 提交整改（**admin 专属**；状态转「已整改待复检」，**不等于**关闭）。 */
export async function resolveIssue(
  id: number,
  note = "",
): Promise<GovQualityIssue> {
  const res = await httpClient.post<GovQualityIssue>(
    `${BASE}/issues/${id}/resolve`,
    undefined,
    { params: { note } },
  );
  return res.data;
}

/** 单条复检（**admin 专属**；不再命中 ⇒ 关单并写关闭证据；复发 ⇒ 重开）。 */
export async function recheckIssue(id: number): Promise<GovQualityIssue> {
  const res = await httpClient.post<GovQualityIssue>(
    `${BASE}/issues/${id}/recheck`,
  );
  return res.data;
}
