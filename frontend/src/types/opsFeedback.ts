// OPS-01 · V1.5.1 D 线 —— 反馈闭环（与后端 ops_feedback 模型对齐）

import type { GovBackLink } from "./governanceQuality";

/** 闭环状态（单向推进）。 */
export type OpsCaseState =
  | "OPEN"
  | "ATTRIBUTED"
  | "ARBITRATED"
  | "APPROVED"
  | "REJECTED"
  | "CLOSED";

/** 归因类别。 */
export type OpsAttribution =
  | "RETRIEVAL"
  | "SQL_MAPPING"
  | "PERMISSION"
  | "STALE_VERSION"
  | "DATA_QUALITY"
  | "MODEL_ANSWER"
  | "OTHER";

/** 争议裁定结果。 */
export type OpsArbitration = "UPHELD" | "PARTIAL" | "DISMISSED" | "DEFERRED";

export interface OpsFeedbackCase {
  id: number;
  /** 题目键（重放沿用同一个键 ⇒ 不重复入题）。 */
  sampleKey: string;
  executionId: string;
  sessionId: string | null;
  feedbackId: number | null;
  rating: string;
  reasonCode: string | null;
  state: OpsCaseState;
  attribution: OpsAttribution | null;
  attributionNote: string | null;
  arbitration: OpsArbitration | null;
  arbitrationNote: string | null;
  ownerPackage: string | null;
  firstFailureNote: string | null;
  replayOfCaseId: number | null;
  replayExecutionId: string | null;
  approvedAt: string | null;
  closedAt: string | null;
  actor: string;
  createdAt: string | null;
  updatedAt: string | null;
}

export interface OpsFeedbackEvent {
  id: number;
  caseId: number;
  eventType: string;
  actor: string;
  payload: Record<string, unknown> | null;
  createdAt: string | null;
}

export interface OpsFeedbackCaseDetail {
  case: OpsFeedbackCase;
  events: OpsFeedbackEvent[];
}

export interface OpsFeedbackCaseList {
  total: number;
  offset: number;
  limit: number;
  rows: OpsFeedbackCase[];
}

/** 正式评分分母（唯一题数口径）。 */
export interface OpsOfficialSamples {
  approvedCaseCount: number;
  /** 唯一题数 = DISTINCT sample_key（重放不重复入题）。 */
  officialSampleCount: number;
  pendingCaseCount: number;
}

export interface OpsReplayComparison {
  sampleKey: string;
  beforeCaseId: number;
  afterCaseId: number;
  before: OpsExecutionSnapshot;
  after: OpsExecutionSnapshot;
  delta: {
    latencyMs: number | null;
    totalTokens: number | null;
    modelCallCount: number | null;
    totalCost: string | null;
  };
  classificationChanged: boolean;
}

export interface OpsExecutionSnapshot {
  executionId: string;
  classification: string;
  latencyMs: number | null;
  primaryModel: string;
  modelCallCount: number;
  totalTokens: number;
  totalCost: string;
  routingLayer: string | null;
  semanticReleaseId: number | null;
  applicationId: number | null;
  versionNo: number | null;
  hasSql: boolean;
  hasCitations: boolean;
  runStatus: string | null;
  errorCode: string | null;
  degraded?: boolean | null;
  degradationKnown?: boolean;
  degradationReasons?: string[];
}

/** 反馈追踪里的关联质量问题（标识级 + B4 关联判定）。 */
export interface OpsFeedbackLinkedIssue {
  id: number;
  ruleKey: string;
  status: string;
  title: string;
  versionKey: string;
  owner: string | null;
  /**
   * 关联强度（``gov01-quality-link/v1`` 判定）：
   * - ``CONFIRMED``：问题证据显式回链该执行号 / 反馈案件号；
   * - ``POSSIBLE``：仅对象键相同（或仅版本相同）—— 未经确认，不得当整改关联。
   * 旧响应可能缺省 ⇒ 前端按「未经确认」保守展示。
   */
  relation?: "CONFIRMED" | "POSSIBLE" | string;
  /** 问题版本是否等于当前执行的答案版本 ``exec:<executionId>``。 */
  versionMatch?: boolean;
  /** 命中依据（``evidence.executionId`` / ``evidence.feedbackCaseId`` / ``objectKey``）。 */
  matchedBy?: string[];
}

/** 反馈追踪标识（反馈 → 问题 → 原题；协议 ops01-feedback-trace/v1）。 */
export interface OpsFeedbackTrace {
  protocolVersion: string;
  caseId: number;
  state: OpsCaseState;
  identifiers: {
    sampleKey: string;
    questionKey: string;
    feedbackId: number | null;
    executionId: string;
    sessionId: string | null;
    runId: string | null;
    answerObjectKey: string;
    replayOfCaseId?: number | null;
    replayExecutionId: string | null;
  };
  attribution: {
    attribution: OpsAttribution | null;
    ownerPackage: string | null;
    firstFailureNote: string | null;
  };
  degradation: {
    known: boolean;
    degraded: boolean | null;
    reasons: string[];
  };
  linkedIssues: OpsFeedbackLinkedIssue[];
  navigation: {
    feedbackPath: string;
    qualityPath: string;
    originalExecutionId: string;
    /** B4 受权回链参数（``gov01-quality-link/v1``）；缺省 ⇒ 给安全退路，不猜 URL。 */
    backLink?: GovBackLink | null;
  };
}
