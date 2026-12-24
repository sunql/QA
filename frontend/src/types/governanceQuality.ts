/** GOV-01 · 数据 / 本体 / 知识质量联查的前端类型。
 *
 * ⚠️ **只暴露标识级信息**：对象键 / 规则键 / 版本键 / 计数 / 状态码 ——
 * **不含任何受限正文**（文档正文 / 回答正文 / 指标公式）。
 *
 * ⚠️ **响应是 camelCase**（后端 `CamelModel` 的 alias 口径）⇒ 这里全部用
 * camelCase 字段名（`totalVisible` / `byCategory` / `categoryStates` …）。
 */

/** 逐类**检查状态**（四态）。
 *
 * ⚠️ **`NOT_RUN` ≠ `OK`** —— `OK` 是「跑了且零问题」，`NOT_RUN` 是「根本没跑」，
 * `ERROR` 是「跑了但出错」⇒ 三者在前端必须**分开显示**，绝不能都显示成「0」。
 */
export type GovCheckState = "OK" | "FINDINGS" | "NOT_RUN" | "ERROR";

/** 逐类检查状态明细（`categoryStates[category]`）。 */
export interface GovQualityCategoryState {
  state: GovCheckState;
  /** 本类发现数 —— `NOT_RUN` / `ERROR` 时**不代表零问题**。 */
  issueCount: number;
  detail: string;
}

/** 问题状态（台账状态机）。 */
export type GovIssueStatus = "OPEN" | "IN_PROGRESS" | "RESOLVED" | "CLOSED";

/** 严重度。 */
export type GovSeverity = "HIGH" | "MEDIUM" | "LOW" | "INFO";

/** 一条规则（规则清单条目）。 */
export interface GovQualityRule {
  key: string;
  category: string;
  categoryTitle: string;
  title: string;
  severity: GovSeverity;
  objectKind: string;
  versionOf: string;
  evidenceFields: string[];
  ownerFrom: string;
  remediation: string;
  /** 「跳回有权维护页」的**前端页面路由**（不是 REST 接口路径）。 */
  maintenancePath: string;
}

/** 一条质量问题（对象 × 规则 × 版本）。 */
export interface GovQualityIssue {
  id: number;
  objectKey: string;
  objectKind: string;
  ruleKey: string;
  category: string;
  categoryTitle: string;
  versionKey: string;
  severity: GovSeverity;
  title: string;
  status: GovIssueStatus;
  /** 责任归属（部门 code）—— 非空 ⇒ 该部门成员可见。 */
  owner: string | null;
  /** 责任人（可空 = 待认领）。 */
  responsibleUser: string | null;
  firstSeenAt: string;
  lastSeenAt: string;
  /** 命中次数（重复扫描只 +1，**不新建行**）。 */
  occurrenceCount: number;
  firstBatchNo: string;
  lastBatchNo: string;
  closedAt: string | null;
  /** 关闭证据（标识级：复检结论 / 批次号 / 对象键 / 规则键）。 */
  closeEvidence: Record<string, unknown> | null;
  /** 命中证据（标识级）。 */
  evidence: Record<string, unknown> | null;
  maintenancePath: string;
}

/** 问题状态流水（追加写）。 */
export interface GovQualityIssueEvent {
  id: number;
  issueId: number;
  eventType: string;
  batchNo: string | null;
  actor: string;
  detail: Record<string, unknown> | null;
  createdTime: string;
}

/** 汇总（**计数按可见范围裁剪**）。 */
export interface GovQualitySummary {
  /**
   * **可见**问题总数（不是全库总数）。
   *
   * ⚠️ 后端**只**给这一个口径 ⇒ 失权用户拿不到「总数 vs 可见数」的差分
   * ⇒ 无法反推隐藏对象。前端**不得**自行拼装任何全量计数。
   */
  totalVisible: number;
  byCategory: Record<string, number>;
  byStatus: Record<string, number>;
  /** 逐类检查状态 —— 「未运行」与「零问题」在此分开显示。 */
  categoryStates: Record<string, GovQualityCategoryState>;
  categories: {
    category: string;
    title: string;
    ruleCount: number;
    ruleKeys: string[];
  }[];
}

/** 趋势（按天的可见问题数）。 */
export interface GovQualityTrend {
  days: string[];
  opened: number[];
  closed: number[];
}

/** 一次扫描批次（admin 可见）。 */
export interface GovQualityScanBatch {
  batchNo: string;
  actor: string;
  startedAt: string;
  finishedAt: string | null;
  status: string;
  categoryStates: Record<string, GovQualityCategoryState>;
  issueCounts: Record<string, number>;
}

/** 一次扫描的返回值。 */
export interface GovQualityScanResult {
  batchNo: string;
  status: string;
  categoryStates: Record<string, GovQualityCategoryState>;
  counts: Record<string, number>;
  created: number;
  refreshed: number;
  closed: number;
  reopened: number;
}

/** 问题列表查询参数。 */
export interface GovQualityIssueParams {
  category?: string;
  status?: string;
  limit?: number;
  offset?: number;
}
