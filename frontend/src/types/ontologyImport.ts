/** ONT-09 模板导入预检 / 确认（草稿）的 DTO 契约（camelCase，与后端一致）。 */

export type TemplateIssueSeverity = "error" | "warning";

export interface TemplateIssue {
  severity: TemplateIssueSeverity;
  code: string;
  message: string;
  fixHint: string | null;
  file: string | null;
  sheet: string | null;
  row: number | null;
  column: string | null;
  field: string | null;
  path: string | null;
  value: string | null;
}

export interface TemplateDiffCounts {
  added: number;
  modified: number;
  conflict: number;
  unchanged: number;
  total: number;
}

export interface TemplateChangeField {
  field: string;
  before: unknown;
  after: unknown;
}

export type TemplateEntityType = "class" | "property" | "join" | "relation";

export type TemplateChangeStatus = "added" | "modified" | "conflict" | "unchanged";

export interface TemplateChangeItem {
  entityType: TemplateEntityType;
  code: string;
  status: TemplateChangeStatus;
  sheet: string | null;
  row: number | null;
  fields: TemplateChangeField[];
  reason: string | null;
  fixHint: string | null;
  dependsOn: string[];
}

export interface TemplateDeletionPolicy {
  policy: "none";
  wouldDelete: number;
  existingNotInTemplate: Record<string, number>;
}

export interface TemplateApplyInfo {
  available: boolean;
  target: "draft";
  blocker: string | null;
  message: string;
}

export interface TemplatePreviewResult {
  protocolVersion: string;
  schemaVersion: string | null;
  templateCode: string | null;
  templateVersion: string | null;
  dryRun: boolean;
  writesPerformed: number;
  hasErrors: boolean;
  diffSkipped: boolean;
  issues: TemplateIssue[];
  errorCount: number;
  warningCount: number;
  summary: Record<string, TemplateDiffCounts>;
  changes: TemplateChangeItem[];
  resolvedOrder: string[];
  deletion: TemplateDeletionPolicy;
  apply: TemplateApplyInfo;
  baseReleaseId: number | null;
  inputDigest: string | null;
  previewDigest: string | null;
}

export interface OntologyTemplateSummary {
  templateCode: string;
  templateName: string;
  templateVersion: string;
  schemaVersion: string;
  description: string | null;
  classCount: number;
  propertyCount: number;
  joinCount: number;
  relationCount: number;
}

export interface TemplateApplyResult {
  protocolVersion: string;
  draftKey: string | null;
  status: string;
  created: boolean;
  idempotent: boolean;
  baseReleaseId: number | null;
  inputDigest: string;
  previewDigest: string;
  itemCount: number;
  itemsByKind: Record<string, number>;
  summary: Record<string, TemplateDiffCounts>;
  releaseId: number | null;
  message: string | null;
}

export interface TemplateApplyRequest {
  template: Record<string, unknown>;
  inputDigest: string;
  previewDigest: string;
  baseReleaseId: number | null;
  draftKey?: string;
}
