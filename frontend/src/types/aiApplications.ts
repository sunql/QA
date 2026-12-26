/** P1-08 · AI 应用管理类型（与后端 ai_application_schemas 对齐）。 */

export type AiApplicationStatus = "ACTIVE" | "DISABLED" | "RETIRED";
export type AiApplicationVersionStatus =
  | "DRAFT"
  | "VALIDATED"
  | "GRAY"
  | "PUBLISHED"
  | "RETIRED";
export type AiApplicationValidationStatus = "UNVALIDATED" | "VALID" | "INVALID";

export interface AiApplicationValidationIssue {
  field: string;
  reason: string;
  message: string;
  fixEntry: string;
  /**
   * `INCOMPLETE` = 待维护（还没填，不阻断向导推进）；`INVALID` = 硬错误（当场阻断）。
   * ⚠️ 旧版本服务端不返回该字段 ⇒ 缺省按 `INVALID` 处理（保守：阻断）。
   */
  severity?: string;
}

export interface AiApplicationValidationResult {
  valid: boolean;
  manifestDigest: string;
  candidateDigest: string;
  checkedAt: string;
  errors: AiApplicationValidationIssue[];
  warnings: AiApplicationValidationIssue[];
}

export interface AiApplicationGrayAudience {
  roles: string[];
  userIds: string[];
  organizations: string[];
}

export interface AiApplicationGrant {
  id: number;
  subjectType: "ROLE" | "USER" | "ORG";
  subjectKey: string;
  permission: string;
  createdBy?: string | null;
  createdTime: string;
}

export interface AiApplicationVersion {
  id: number;
  versionNo: number;
  parentVersionId?: number | null;
  status: AiApplicationVersionStatus;
  manifest: Record<string, unknown>;
  manifestDigest: string;
  validationStatus: AiApplicationValidationStatus;
  validatedDigest?: string | null;
  validationResult?: AiApplicationValidationResult | null;
  changeReason?: string | null;
  createdBy?: string | null;
  createdTime: string;
  publishedBy?: string | null;
  publishedTime?: string | null;
  retiredBy?: string | null;
  retiredTime?: string | null;
  revision: number;
}

export interface AiApplicationSummary {
  appKey: string;
  name: string;
  description?: string | null;
  organizationScope?: string | null;
  owner?: string | null;
  status: AiApplicationStatus;
  disabledReason?: string | null;
  retiredReason?: string | null;
  revision: number;
  activeVersionNo?: number | null;
  grayVersionNo?: number | null;
  grayAudience?: Record<string, unknown> | null;
  latestVersionNo?: number | null;
  latestValidationStatus?: AiApplicationValidationStatus | null;
  createdTime: string;
  updatedTime?: string | null;
}

export interface AiApplication extends AiApplicationSummary {
  versions: AiApplicationVersion[];
  grants: AiApplicationGrant[];
}

export interface AiApplicationDiffChange {
  path: string;
  before: unknown;
  after: unknown;
}

export interface AiApplicationVersionDiff {
  fromVersionNo: number;
  toVersionNo: number;
  fromDigest: string;
  toDigest: string;
  changes: AiApplicationDiffChange[];
}

export interface AiApplicationAuditEntry {
  id: number;
  eventType: string;
  action: string;
  actor: string;
  createdAt: string;
  payload: Record<string, unknown>;
}

/* ---------------------------------------------------------------------------
 * APP-01 · 低代码应用设计器（八步向导）
 * ------------------------------------------------------------------------- */

export type AiAppDesignerStep =
  | "BASIC"
  | "OBJECTS"
  | "KNOWLEDGE_METRICS"
  | "MODEL_PROMPT"
  | "TOOLS"
  | "ROLES"
  | "TRIAL_EVAL"
  | "PUBLISH";

export interface AiAppDesignerReleaseItem {
  releaseId: number;
  version: string;
  manifestHash: string;
  status: string;
  label: string;
}

export interface AiAppDesignerObjectItem {
  objectCode: string;
  name: string;
  version: number;
  domain: string;
  label: string;
}

export interface AiAppDesignerMetricItem {
  metricCode: string;
  version: string;
  name: string;
  unit?: string | null;
  label: string;
}

export interface AiAppDesignerSnapshotItem {
  snapshotId: string;
  itemCount: number;
  snapshotDigest: string;
  expired: boolean;
  label: string;
}

export interface AiAppDesignerModelItem {
  modelConfigId: number;
  modelName: string;
  provider: string;
  capabilityType: string;
  label: string;
}

export interface AiAppDesignerToolItem {
  name: string;
  version: number;
  description?: string | null;
  label: string;
}

export interface AiAppDesignerRoleItem {
  roleCode: string;
  name: string;
  label: string;
}

export interface AiAppDesignerRuleItem {
  code: string;
  version: number;
  name: string;
  status: string;
  label: string;
}

export interface AiAppDesignerDatasetItem {
  datasetKey: string;
  label: string;
}

export interface AiAppDesignerCatalog {
  steps: string[];
  queryKinds: string[];
  semanticReleases: AiAppDesignerReleaseItem[];
  objects: AiAppDesignerObjectItem[];
  metrics: AiAppDesignerMetricItem[];
  knowledgeSnapshots: AiAppDesignerSnapshotItem[];
  modelConfigs: AiAppDesignerModelItem[];
  tools: AiAppDesignerToolItem[];
  roles: AiAppDesignerRoleItem[];
  rules: AiAppDesignerRuleItem[];
  datasets: AiAppDesignerDatasetItem[];
}

export interface AiAppDesignerMetricSelection {
  metricCode: string;
  version?: string | null;
}

export interface AiAppDesignerSelections {
  releaseId?: number | null;
  objectCodes: string[];
  metrics: AiAppDesignerMetricSelection[];
  snapshotIds: string[];
  modelConfigId?: number | null;
  promptTemplateId?: string | null;
  promptVersion?: number;
  promptContent?: string | null;
  toolNames: string[];
  allowedRoles: string[];
  ruleCode?: string | null;
  ruleVersion?: number | null;
  queryKind?: string | null;
  queryMetricCode?: string | null;
  dataset?: string | null;
  defaultAsOfDate?: string | null;
  numeratorMetric?: string | null;
  denominatorMetric?: string | null;
  evaluationReportId?: string | null;
  step?: string | null;
}

export interface AiAppDesignerManifest {
  manifest: Record<string, unknown>;
  manifestDigest: string;
  candidateDigest: string;
  validation: AiApplicationValidationResult;
}
