/** 默认首页（工作台）响应类型（批 6 T7）。
 *
 * 字段 SSOT：后端 `app/domain/home_schemas.py`（CamelModel ⇒ JSON 为 camelCase）
 * 与设计稿 `docs/superpowers/specs/2026-12-07-home-dashboard-design.md` §2.1/§2.2
 * 的 JSON 示例，逐字段对齐。
 *
 * 口径提醒（写页面时勿踩）：
 * - `HomeMetrics.ontologyAssetTotal` = **全局合计**（`ontologyAssets.totals.classCount`），
 *   **不是**「各数据源之和 + 未归属桶」——同名物理表跨数据源时一类会被多行计，
 *   三者相加会 > 合计。
 * - `HomeApprovals.available=false` 表示待办块降级（用户未实名），不是「没有待办」。
 * - `HomeCopilotCard.error` 非空时该卡降级，其余卡不受影响。
 */

/** 问候条（显示名 / 角色码 / 日期）。 */
export interface HomeGreeting {
  displayName: string;
  roleCodes: string[];
  date: string;
}

/** 顶部指标行。 */
export interface HomeMetrics {
  documentCount: number;
  pendingApprovalCount: number;
  qualityIssueCount: number;
  dqViolationCount: number;
  workbookIssueCount: number;
  ontologyAssetTotal: number;
  datasourceCount: number;
}

/** 单条流程待办。 */
export interface HomeApprovalItem {
  id: number;
  title: string;
  dueAt: string | null;
  linkUrl: string;
  type: string;
}

/** 待办块（最多若干条明细 + 总数 + 可用性）。 */
export interface HomeApprovals {
  items: HomeApprovalItem[];
  total: number;
  available: boolean;
}

/** 近期提问（Copilot / chat 两源合并，按提问时间倒序）。 */
export interface HomeRecentQuestion {
  source: string;
  question: string;
  askedAt: string;
  conversationId: string | null;
  linkUrl: string;
}

/** 本体资产行（按可见数据源）。 */
export interface HomeOntologyAssetRow {
  datasourceId: number;
  datasourceName: string;
  classCount: number;
  propertyCount: number;
  metricCount: number;
  kpiCount: number;
  joinCount: number;
  relationCount: number;
  attribution: string;
}

/** 本体资产计数（未归属桶 / 合计行共用同一组列）。 */
export interface HomeOntologyAssetCounts {
  classCount: number;
  propertyCount: number;
  metricCount: number;
  kpiCount: number;
  joinCount: number;
  relationCount: number;
}

/** 本体资产块。 */
export interface HomeOntologyAssets {
  datasourceCount: number;
  rows: HomeOntologyAssetRow[];
  unbound: HomeOntologyAssetCounts;
  totals: HomeOntologyAssetCounts;
}

/** 首页汇总（`GET /home/overview`）。 */
export interface HomeOverview {
  greeting: HomeGreeting;
  metrics: HomeMetrics;
  approvals: HomeApprovals;
  recentQuestions: HomeRecentQuestion[];
  ontologyAssets: HomeOntologyAssets;
  favorites: string[];
}

/** 到货跟踪卡里的单个供应商汇总。 */
export interface HomeCopilotSupplier {
  supplierCode: string;
  supplierName: string | null;
  /** 到货率，**百分数**（82.5 = 82.5%）—— 展示时直接用，不得再 ×100。 */
  arrivalRate: number | null;
  overdueCount: number;
}

/** 到货跟踪卡的合计行。 */
export interface HomeCopilotTotals {
  overdueCount: number;
  /** 到货率，**百分数**（82.5 = 82.5%）—— 展示时直接用，不得再 ×100。 */
  arrivalRate: number | null;
}

/** 单张常用智能体卡（批 6 T6 的到货跟踪卡是其中一种 type）。 */
export interface HomeCopilotCard {
  type: string;
  title: string;
  scope: string;
  scopeLabel: string;
  summary: HomeCopilotSupplier[];
  total: HomeCopilotTotals;
  asOf: string;
  error: string | null;
}

/** 常用智能体卡集合（`GET /home/copilot-cards`）。 */
export interface HomeCopilotCards {
  cards: HomeCopilotCard[];
}
