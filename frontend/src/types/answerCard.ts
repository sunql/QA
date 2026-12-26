// 回答卡片（CHAT-01 · V1.5.1 A 线）——前端与「统一响应」之间的契约。
//
// ⚠️ **前端只呈现，不另写统计口径**：本文件里的每个数值都是**服务端算好的**，
//   前端不得重算、不得用当前页的行去推总量。归一化器
//   （`utils/answerCard.ts`）只做形状收窄，不做算术。
//
// 数据来源与契约关系：
// - 标准响应样本：后端 `GET /api/v1/answer-samples/*`（`ENABLE_ANSWER_SAMPLES`）；
// - 真实运行：INT-04 的 `AiApplicationRun.result`（同形：metrics / asOfDate /
//   filters / rows / total）与 INT-01 的 `UnifiedQueryOutcome`（total / unit /
//   mixedUnits / state）。两者经同一个归一化器进入前端。

import type { ChartType, TablePayload, VisualRationale } from "./chat";

/** 卡片整体状态：READY 有数据 / EMPTY 口径可用但范围内无行 / UNAVAILABLE 口径不可用。 */
export type AnswerCardState = "READY" | "EMPTY" | "UNAVAILABLE";

/** 证据区状态：证据存在 / 缺失 / 加载中 / 超时 / 失权 / 中断。 */
export type AnswerEvidenceState =
  | "PRESENT"
  | "MISSING"
  | "LOADING"
  | "TIMEOUT"
  | "FORBIDDEN"
  | "INTERRUPTED";

/** 证据种类：制度条款（原文/条款）vs 数据来源（数据集/表/口径版本）。 */
export type AnswerEvidenceKind = "policy" | "data";

/** 单个指标（值、单位都是服务端给的）。 */
export interface AnswerMetric {
  key: string;
  label: string;
  value: number | string | null;
  unit: string | null;
}

/** 筛选范围（服务端回显的本次口径，不是前端拼的）。 */
export interface AnswerScope {
  organizationCodes: string[];
  supplierKeys: string[];
  period: string | null;
  siteCode: string | null;
  unit: string | null;
  /** 自由文本筛选条件（对话链路的查询计划条件；服务端给出，逐字呈现）。 */
  conditions?: string[];
}

/** 明细列（field = 行里的键，label = 展示名）。 */
export interface AnswerColumn {
  field: string;
  label: string;
}

/** 一条证据。制度条款与数据来源分开呈现，禁止混在一段文字里。 */
export interface AnswerEvidence {
  kind: AnswerEvidenceKind;
  id: string;
  title: string;
  detail?: string | null;
  versionId?: number | string | null;
  locator?: string | null;
  /** 可打开的引用句柄（文档 id 等）；缺省 = 只展示标识，不提供打开入口。 */
  handle?: string | null;
}

/** 回答卡片载荷协议版本（V1.5.2 起显式携带）。 */
export type AnswerCardProtocolVersion = "chat01-card/v1" | "chat01-card/v2";

/** 归一化后的回答卡片。 */
export interface AnswerCardModel {
  cardVersion: string;
  /** 协议版本（旧消息/样本快照缺省 → chat01-card/v1；真实运行 → chat01-card/v2）。 */
  protocolVersion: string;
  state: AnswerCardState;
  reason: string | null;
  detail: string | null;
  dataset: string | null;
  conclusion: string | null;
  /** 显式降级标记：服务端字段缺失/模型不可用/旧消息缺真实运行字段时置 true。 */
  degraded: boolean;
  /** 降级原因码（稳定字符串，逐条列出；不拿未知状态冒充成功）。 */
  degradationReasons: string[];
  /** 应用运行号（真实运行卡片；样本/旧消息为 null）。 */
  runId: string | null;
  metrics: AnswerMetric[];
  asOfDate: string | null;
  scope: AnswerScope;
  unit: string | null;
  mixedUnits: boolean;
  otherUnitRows: Record<string, unknown>[];
  rows: Record<string, unknown>[];
  columns: AnswerColumn[];
  total: number | null;
  offset: number;
  limit: number;
  sortBy: string | null;
  sortOrder: "asc" | "desc" | null;
  chartType: ChartType | null;
  chartOption: Record<string, unknown> | null;
  tableOption: TablePayload | null;
  visualRationale: VisualRationale | null;
  evidence: AnswerEvidence[];
  evidenceState: AnswerEvidenceState;
  executionId: string | null;
}

/** 空卡片（服务端没给内容时的安全初值；不是「零值降级」）。 */
export const EMPTY_ANSWER_CARD: AnswerCardModel = Object.freeze({
  cardVersion: "v1",
  protocolVersion: "chat01-card/v1",
  state: "EMPTY",
  reason: null,
  detail: null,
  dataset: null,
  conclusion: null,
  degraded: false,
  degradationReasons: [],
  runId: null,
  metrics: [],
  asOfDate: null,
  scope: {
    organizationCodes: [],
    supplierKeys: [],
    period: null,
    siteCode: null,
    unit: null,
    conditions: [],
  },
  unit: null,
  mixedUnits: false,
  otherUnitRows: [],
  rows: [],
  columns: [],
  total: null,
  offset: 0,
  limit: 20,
  sortBy: null,
  sortOrder: null,
  chartType: null,
  chartOption: null,
  tableOption: null,
  visualRationale: null,
  evidence: [],
  evidenceState: "MISSING",
  executionId: null,
}) as AnswerCardModel;
