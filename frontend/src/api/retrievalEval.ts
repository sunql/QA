/** A5 检索评估只读 API 客户端。
 *
 * 三个端点（后端 `app/api/v1/retrieval_eval.py`，挂载于 `/api/v1/retrieval-evals`）：
 * - `GET /retrieval-evals?limit=`              列表（run_at 倒序，不含 failures）
 * - `GET /retrieval-evals/{id}`                详情（含 failures）
 * - `GET /retrieval-evals/compare?a=&b=`       对比（`deltas`，delta = b − a）
 *
 * 只读：不写库、不触发评估。响应键为 camelCase（后端 `_runToDict` 投影）。
 */

import { httpClient } from "./client";

const BASE = "/retrieval-evals";

/** 列表默认条数（与后端 `_DEFAULT_LIMIT` 一致；上限 200 由后端校验）。 */
const DEFAULT_LIST_LIMIT = 50;

/** 五项指标键（与 `scripts/eval/metrics.py` 的 `METRIC_KEYS` 一致）。 */
export type RetrievalEvalMetricKey =
  | "hitAt3"
  | "hitAt5"
  | "mrr"
  | "pageHitRate"
  | "negativeRejectRate";

/** 一次运行的指标快照；`sampleCount` = 正例数（不含负例）。 */
export interface RetrievalEvalMetrics {
  hitAt3: number;
  hitAt5: number;
  mrr: number;
  /** 无「已命中且 expectedPages 非空」样本时为 null（不是 0）。 */
  pageHitRate: number | null;
  /** 无负例时为 null（不是 0）。 */
  negativeRejectRate: number | null;
  sampleCount: number;
}

/** 未达标指标：实际值 vs 门槛（`failures.metrics` 的值）。 */
export interface RetrievalEvalFailedMetric {
  value: number;
  threshold: number;
}

/** 失败用例明细（正例未命中 / 负例未拒绝）。 */
export interface RetrievalEvalFailureCase {
  id: string;
  type: string | null;
  question: string | null;
  negative: boolean;
  /** 仅正例失败时存在 */
  expectedDocuments?: string[];
  /** 仅正例失败时存在 */
  returnedDocuments?: string[];
  /** 仅负例失败时存在 */
  topScore?: number | null;
  /** 仅负例失败时存在 */
  topDocumentId?: string | null;
}

/** 失败明细（仅详情/对比响应携带）。 */
export interface RetrievalEvalFailures {
  metrics: Record<string, RetrievalEvalFailedMetric>;
  cases: RetrievalEvalFailureCase[];
}

/** 运行行（列表 / 详情共用字段集）。 */
export interface RetrievalEvalRow {
  id: number;
  /** ISO 8601（时区原样保留） */
  runAt: string;
  /** golden.json 的整数 version（后端 Integer，恒非空）。 */
  goldenVersion: number;
  gitSha: string | null;
  caseCount: number;
  corpusDocCount: number;
  metrics: RetrievalEvalMetrics;
  passed: boolean;
  durationMs: number;
  /** 列表接口不返回；详情/对比返回（可能为 null） */
  failures?: RetrievalEvalFailures | null;
}

/** 对比单行：`delta = b − a`（正 = 相对 a 改善；任一侧 null ⇒ null）。 */
export interface RetrievalEvalDeltaRow {
  metric: string;
  a: number | null;
  b: number | null;
  delta: number | null;
}

/** 两次运行对比（`deltas` 固定五项指标顺序）。 */
export interface RetrievalEvalCompare {
  a: RetrievalEvalRow;
  b: RetrievalEvalRow;
  deltas: RetrievalEvalDeltaRow[];
}

/** 最近 N 次运行（`run_at` 倒序；不含 failures）。 */
export async function listRetrievalEvals(
  limit: number = DEFAULT_LIST_LIMIT,
): Promise<RetrievalEvalRow[]> {
  const res = await httpClient.get<RetrievalEvalRow[]>(BASE, {
    params: { limit },
  });
  return res.data;
}

/** 单次运行完整快照（含 failures）。 */
export async function getRetrievalEval(id: number): Promise<RetrievalEvalRow> {
  const res = await httpClient.get<RetrievalEvalRow>(`${BASE}/${id}`);
  return res.data;
}

/** 两次运行对比；任一 id 不存在 ⇒ 后端 404。 */
export async function compareRetrievalEvals(
  a: number,
  b: number,
): Promise<RetrievalEvalCompare> {
  const res = await httpClient.get<RetrievalEvalCompare>(`${BASE}/compare`, {
    params: { a, b },
  });
  return res.data;
}
