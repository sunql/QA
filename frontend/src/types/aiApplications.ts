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
