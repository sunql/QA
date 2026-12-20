/** 本体治理面板类型（ONT-03 · V1.4）。
 *
 * ⚠️ 与服务端 DTO 一一对应（`backend/app/schemas/ontology_governance.py`）。
 * ⚠️ 面板**不含**备注 / 提交人 / 内部检查结论 —— 服务端根本不下发，
 *    前端也就无从展示（不是「隐藏」，是「没有」）。
 */

/** 待办种类（机器可读）。 */
export type GovernanceTodoKind =
  | "DISCOVERY_CANDIDATE"
  | "RELATION_REVIEW"
  | "PROPOSAL_REVIEW"
  | "RELEASE_VALIDATION";

/** 责任人状态（身份本身只有管理员能拿到）。 */
export type GovernanceOwnerState = "ASSIGNED" | "PENDING_MAINTAINANCE";

export interface GovernanceTodo {
  kind: GovernanceTodoKind;
  /** 稳定键 = `kind:id` ⇒ 同来源同记录只出现一次。 */
  stableKey: string;
  recordId: number;
  title: string;
  status: string;
  source: string;
  /** 跳回原审批页的路径。 */
  href: string;
  ownerState: GovernanceOwnerState;
  /** 责任人身份 —— 仅管理员可见（非管理员为 null）。 */
  owner: string | null;
  updatedTime?: string | null;
}

export interface GovernanceChange {
  kind: string;
  severity: string;
  riskLevel: string;
  section: string;
  target: string;
  field?: string | null;
  before?: unknown;
  after?: unknown;
}

export interface GovernanceDiff {
  baselineReleaseId?: number | null;
  baselineVersion?: string | null;
  candidateReleaseId?: number | null;
  candidateVersion?: string | null;
  candidateStatus?: string | null;
  changeCount: number;
  breakingCount: number;
  additiveCount: number;
  cosmeticCount: number;
  hasBreakingChanges: boolean;
  overallRiskLevel: string;
  coveredSections: string[];
  uncoveredSections: string[];
  /** 部分覆盖 ⇒ 「无破坏性变更」只在覆盖范围内成立。 */
  partial: boolean;
  changes: GovernanceChange[];
  note: string;
}

export interface GovernanceImpactItem {
  kind: string;
  key: string;
  label: string;
  path: string;
  classNames: string[];
}

export interface GovernanceImpact {
  state: string;
  /** 服务端判据：影响未知 / 不完整 / 截断 ⇒ 不得激活。 */
  blocksActivation: boolean;
  coveredDimensions: string[];
  pendingDimensions: string[];
  items: GovernanceImpactItem[];
  /** 被服务端裁剪掉的条目数（**不是**「没有影响」）。 */
  redactedCount: number;
  detail: string;
}

export interface GovernancePanel {
  code: string;
  canMaintain: boolean;
  enabled: boolean;
  todos: GovernanceTodo[];
  diff: GovernanceDiff | null;
  impact: GovernanceImpact | null;
  coverageNote: string;
}
