/** OPS-01 · V1.5.1 D 线 —— 反馈闭环 API 客户端。
 *
 * 写端点（导入 / 归因 / 裁定 / 审批 / 重放 / 关闭）**admin-only**；
 * 读端点同样限 admin（跨组织治理面）。
 */

import { httpClient } from "./client";
import type {
  OpsArbitration,
  OpsAttribution,
  OpsFeedbackCase,
  OpsFeedbackCaseDetail,
  OpsFeedbackCaseList,
  OpsFeedbackTrace,
  OpsOfficialSamples,
  OpsReplayComparison,
} from "../types/opsFeedback";

const BASE = "/ops-feedback";

/** 拉取闭环案件列表。 */
export async function fetchOpsFeedbackCases(params?: {
  state?: string;
  sampleKey?: string;
  offset?: number;
  limit?: number;
}): Promise<OpsFeedbackCaseList> {
  const res = await httpClient.get<OpsFeedbackCaseList>(`${BASE}/cases`, { params });
  return res.data;
}

/** 拉取闭环案件详情（含事件历史）。 */
export async function fetchOpsFeedbackCase(caseId: number): Promise<OpsFeedbackCaseDetail> {
  const res = await httpClient.get<OpsFeedbackCaseDetail>(`${BASE}/cases/${caseId}`);
  return res.data;
}

/** 拉取正式评分分母（唯一题数）。 */
export async function fetchOpsOfficialSamples(): Promise<OpsOfficialSamples> {
  const res = await httpClient.get<OpsOfficialSamples>(`${BASE}/official-samples`);
  return res.data;
}

/** 拉取同题目的版本对比（重放前后）。 */
export async function fetchOpsReplayComparison(
  caseId: number,
  againstCaseId?: number,
): Promise<OpsReplayComparison> {
  const res = await httpClient.get<OpsReplayComparison>(`${BASE}/cases/${caseId}/comparison`, {
    params: againstCaseId === undefined ? undefined : { againstCaseId },
  });
  return res.data;
}

/** 拉取反馈追踪标识（反馈 → 问题 → 原题；供 B4 回链）。 */
export async function fetchOpsFeedbackTrace(
  caseId: number,
): Promise<OpsFeedbackTrace> {
  const res = await httpClient.get<OpsFeedbackTrace>(`${BASE}/cases/${caseId}/trace`);
  return res.data;
}

/** 导入反馈成闭环案件（幂等）。 */
export async function ingestOpsFeedback(limit?: number): Promise<{
  scanned: number;
  created: number;
  skipped: number;
  caseIds: number[];
}> {
  const res = await httpClient.post(`${BASE}/ingest`, { limit });
  return res.data;
}

/** 归因（记责任包与首个失败）。 */
export async function attributeOpsFeedbackCase(
  caseId: number,
  body: {
    attribution: OpsAttribution;
    note?: string;
    ownerPackage?: string;
    firstFailureNote?: string;
  },
): Promise<OpsFeedbackCase> {
  const res = await httpClient.post(`${BASE}/cases/${caseId}/attribution`, body);
  return res.data;
}

/** 争议裁定。 */
export async function arbitrateOpsFeedbackCase(
  caseId: number,
  body: { arbitration: OpsArbitration; note?: string },
): Promise<OpsFeedbackCase> {
  const res = await httpClient.post(`${BASE}/cases/${caseId}/arbitration`, body);
  return res.data;
}

/** 题目审批（批准 ⇒ 进正式评分分母；驳回 ⇒ 不进）。 */
export async function approveOpsFeedbackCase(
  caseId: number,
  body: { approved: boolean; note?: string },
): Promise<OpsFeedbackCase> {
  const res = await httpClient.post(`${BASE}/cases/${caseId}/approval`, body);
  return res.data;
}

/** 登记修复重放（**新案件**，同一题目键 ⇒ 不重复入题）。 */
export async function replayOpsFeedbackCase(
  caseId: number,
  body: { executionId: string; note?: string },
): Promise<{ original: OpsFeedbackCase; replay: OpsFeedbackCase }> {
  const res = await httpClient.post(`${BASE}/cases/${caseId}/replay`, body);
  return res.data;
}

/** 关闭闭环。 */
export async function closeOpsFeedbackCase(
  caseId: number,
  body?: { note?: string },
): Promise<OpsFeedbackCase> {
  const res = await httpClient.post(`${BASE}/cases/${caseId}/close`, body ?? {});
  return res.data;
}
