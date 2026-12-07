/** 运行看板响应类型（批 5c T6）。
 *
 * 字段 SSOT：后端 `backend/app/domain/ops_dashboard_schemas.py`（CamelModel
 * ⇒ JSON 为 camelCase）与设计稿 `docs/superpowers/specs/2026-12-05-batch5c-ops-dashboard-design.md`
 * 「响应 DTO」JSON 示例。逐字段对齐；比例/分位/召回指标无样本时为 `null`
 * （后端不返回 0.0 冒充），故一律 `number | null`。
 */

/** 服务端严重度等级（SSOT：`ok|warn|error|unknown`）。 */
export type OpsSeverityLevel = "ok" | "warn" | "error" | "unknown";

/** 可选的召回评测引擎。 */
export type OpsRecallEngine = "baseline" | "paddle" | "docling";

/** 数据缺口词表键（前端映射 i18n；后端不返回中文 prose）。 */
export type OpsDataNoteCode =
  | "LEGACY_QUEUE_WAIT_MISSING"
  | "NO_PUBLISHED_PARSE_RUN"
  | "CONTRACT_DOCS_WITHOUT_CANDIDATES"
  | "NO_RECALL_RUN"
  | "RECALL_SNAPSHOT_STALE";

/** 统计窗口（UTC 时间点，ISO 8601 字符串）。 */
export interface OpsDashboardWindow {
  hours: number;
  since: string;
  until: string;
}

/** 服务端严重度（队列 / 失败 / 召回）。 */
export interface OpsDashboardSeverity {
  queue: OpsSeverityLevel;
  failure: OpsSeverityLevel;
  recall: OpsSeverityLevel;
}

/** 耗时统计；`timing.*` 与 `queue.waitByStageKind[]` 共用。
 *
 * 无样本时 `sampleCount=0`、其余字段 `null`；样本不足最小值时 p50/p95 为 `null`。
 */
export interface OpsStats {
  sampleCount: number;
  avgMs: number | null;
  p50Ms: number | null;
  p95Ms: number | null;
  maxMs: number | null;
}

/** 按 stage/kind 的队列活动计数。 */
export interface OpsQueueStage {
  stage: string;
  kind: string;
  queued: number;
  leased: number;
  running: number;
  active: number;
  oldestQueuedSeconds: number | null;
}

/** 按 stage/kind 的队列等待分布。 */
export interface OpsQueueWaitStageKind extends OpsStats {
  stage: string;
  kind: string;
}

/** 队列活动与等待。 */
export interface OpsQueue {
  active: number;
  byState: Record<string, number>;
  oldestQueuedSeconds: number | null;
  byStage: OpsQueueStage[];
  waitByStageKind: OpsQueueWaitStageKind[];
}

/** 五段耗时统计。 */
export interface OpsTiming {
  queueWait: OpsStats;
  parse: OpsStats;
  index: OpsStats;
  jobTotal: OpsStats;
  endToEnd: OpsStats;
}

/** 按 stage/kind 的成功/失败与失败率。 */
export interface OpsFailureStage {
  stage: string;
  kind: string;
  succeeded: number;
  failed: number;
  total: number;
  failureRate: number | null;
}

/** 按 stage/errorCode 的失败计数。 */
export interface OpsFailureCode {
  stage: string;
  errorCode: string;
  count: number;
}

/** run 级失败诊断计数。 */
export interface OpsRunLevelItem {
  errorCode: string;
  count: number;
}

/** run 级失败诊断（parse / index 两类）。 */
export interface OpsFailureRunLevel {
  parse: OpsRunLevelItem[];
  index: OpsRunLevelItem[];
}

/** 失败率与错误码明细。 */
export interface OpsFailures {
  byStage: OpsFailureStage[];
  byErrorCode: OpsFailureCode[];
  runLevel: OpsFailureRunLevel;
}

/** 复核比例三元组（reviewed / total / rate）。 */
export interface OpsReviewRatio {
  reviewed: number;
  total: number;
  rate: number | null;
}

/** 解析块复核（附状态分布）。 */
export interface OpsBlockReview extends OpsReviewRatio {
  byStatus: Record<string, number>;
}

/** 条款候选复核（附接受率与状态分布）。 */
export interface OpsClauseReview extends OpsReviewRatio {
  accepted: number;
  acceptanceRate: number | null;
  byStatus: Record<string, number>;
}

/** 作业指导书三组复核。 */
export interface OpsWorkInstructionReview {
  graphicRelations: OpsReviewRatio;
  graphicEvidence: OpsReviewRatio;
  workbookIssues: OpsReviewRatio;
}

/** 复核概览。 */
export interface OpsReview {
  blocks: OpsBlockReview;
  clauseCandidates: OpsClauseReview;
  workInstruction: OpsWorkInstructionReview;
}

/** 文档级可用证据。 */
export interface OpsEvidenceDocuments {
  applicable: number;
  withAccepted: number;
  aiReady: number;
  rate: number | null;
}

/** 条款级可用证据。 */
export interface OpsEvidenceClauses {
  accepted: number;
  reviewed: number;
  rate: number | null;
}

/** 可用证据（文档级 / 条款级）。 */
export interface OpsEvidence {
  documents: OpsEvidenceDocuments;
  clauses: OpsEvidenceClauses;
}

/** 检索评测指标；单指标可为 `null`（如无负例）。 */
export interface OpsRecallMetrics {
  hitAt3: number | null;
  hitAt5: number | null;
  mrr: number | null;
  pageHitRate: number | null;
  negativeRejectRate: number | null;
}

/** 最近一次检索评测快照；无快照时整体为 `null`。 */
export interface OpsRecall {
  source: string;
  runId: number;
  runAt: string;
  ageHours: number;
  stale: boolean;
  engine: string | null;
  goldenVersion: number;
  gitSha: string | null;
  caseCount: number;
  corpusDocCount: number;
  sampleCount: number | null;
  metrics: OpsRecallMetrics;
  passed: boolean;
}

/** 数据缺口说明；`code` 为闭词表键（前端映射 i18n）。 */
export interface OpsDataNote {
  code: OpsDataNoteCode;
  count: number;
}

/** 运行看板汇总响应（裸 DTO，无信封）。 */
export interface OpsDashboardSummary {
  generatedAt: string;
  window: OpsDashboardWindow;
  severity: OpsDashboardSeverity;
  queue: OpsQueue;
  timing: OpsTiming;
  failures: OpsFailures;
  review: OpsReview;
  evidence: OpsEvidence;
  recall: OpsRecall | null;
  dataNotes: OpsDataNote[];
}

/** `fetchOpsDashboardSummary` 的查询参数。 */
export interface OpsDashboardSummaryParams {
  /** 统计窗口小时数；后端约束 [1, 720]，默认 24。 */
  windowHours?: number;
  /** 召回评测引擎；默认 `baseline`。 */
  recallEngine?: OpsRecallEngine;
}
