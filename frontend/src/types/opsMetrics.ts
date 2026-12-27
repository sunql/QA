// OPS-01 · V1.5.1 D 线 —— AI 运营指标（与后端 ops_metrics_schemas 对齐）

/** 维度：应用 / 版本 / 模型 / 期间 / 不分组。 */
export type OpsMetricDimension = "none" | "application" | "version" | "model" | "period";

/** 指标状态：OK = 有分母且已算出；NO_DATA = 零分母 ⇒ 无数据（value 必为 null）。 */
export type OpsMetricState = "OK" | "NO_DATA";

/** 执行分类（互斥；与后端 vocabulary SSOT 一致）。 */
export type OpsExecutionClassification =
  | "ANSWERED"
  | "CANCELLED"
  | "NO_ANSWER"
  | "REJECTED"
  | "DEGRADED"
  | "UNKNOWN";

export interface OpsMetricEntry {
  key: string;
  label: string;
  numerator: number | null;
  denominator: number | null;
  /** 零分母时为 null（**不是 0**）。 */
  value: number | null;
  unit: string | null;
  state: OpsMetricState;
}

export interface OpsMetricsGroup {
  dimension: string;
  dimensionValue: string | null;
  executionCount: number;
  metrics: OpsMetricEntry[];
}

export interface OpsMetricDefinition {
  key: string;
  label: string;
  numerator: string;
  denominator: string;
  unit: string | null;
  kind: string;
  definition: string;
}

export interface OpsMetricsSummary {
  dimension: string;
  generatedAt: string;
  state: OpsMetricState;
  reason: string | null;
  executionCount: number;
  groups: OpsMetricsGroup[];
  metricDictionary: OpsMetricDefinition[];
}

/** 执行明细（**脱敏**：服务端不下发任何正文）。 */
export interface OpsExecutionDetail {
  executionId: string;
  runId?: string | null;
  sessionId: string | null;
  userId: string | null;
  occurredAt: string | null;
  classification: OpsExecutionClassification;
  latencyMs: number | null;
  hasSql: boolean;
  hasCitations: boolean;
  routingLayer: string | null;
  semanticReleaseId: number | null;
  applicationId: number | null;
  appKey: string | null;
  versionNo: number | null;
  runStatus: string | null;
  errorCode: string | null;
  modelCallCount: number;
  primaryModel: string;
  totalTokens: number;
  totalCost: string;
  /** 显式降级契约：缺契约（历史未知）时 degraded 为 null、degradationKnown=false。 */
  degraded?: boolean | null;
  degradationKnown?: boolean;
  degradationReasons?: string[];
}

export interface OpsExecutionList {
  generatedAt: string;
  state: OpsMetricState;
  reason: string | null;
  total: number;
  offset: number;
  limit: number;
  rows: OpsExecutionDetail[];
}

export interface OpsMetricDictionary {
  metrics: OpsMetricDefinition[];
  granularities: string[];
  dimensions: string[];
  classes: string[];
  notes: string[];
}

/** 汇总查询参数（全部可空 ⇒ 不筛选）。 */
export interface OpsMetricsQuery {
  dimension?: OpsMetricDimension;
  periodFrom?: string;
  periodTo?: string;
  applicationIds?: string;
  versionNos?: string;
  models?: string;
}
