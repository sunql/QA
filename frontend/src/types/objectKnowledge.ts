/** 对象实例 / 指标 / 知识 / 证据定位类型（ONT-04 · V1.4）。
 *
 * 与服务端 `backend/app/schemas/object_knowledge.py`（camelCase JSON）一一对应。
 * ⚠️ 不包含 SQL、凭据、数据源地址或直接存储地址（服务端根本不下发）。
 */

export type InstanceState =
  | "READY"
  | "EMPTY"
  | "NO_BINDING"
  | "FORBIDDEN"
  | "UNAVAILABLE";

export interface InstanceSummary {
  openLines: number;
  openQty: number | null;
  normalOpenLines: number;
  normalOpenQty: number | null;
  overdueLines: number;
  overdueQty: number | null;
  missingDateLines: number;
  excludedRows: number;
}

export interface InstanceRow {
  rowKey: string;
  orgCode: string | null;
  poNo: string | null;
  poLine: string | null;
  materialCode: string | null;
  materialDesc: string | null;
  supplierCode: string | null;
  supplierName: string | null;
  orderedQty: number | null;
  receivedQty: number | null;
  openQty: number | null;
  expectedDate: string | null;
  overdueDays: number | null;
  isOverdue: boolean;
  dateMissing: boolean;
  lineStatus: string | null;
  amount: number | null;
  supplierHref: string | null;
}

export interface ExcludedRow {
  rowKey: string;
  orgCode: string | null;
  poNo: string | null;
  poLine: string | null;
  orderedQty: number | null;
  openQty: number | null;
  reason: string;
}

export interface InstanceFilterState {
  orgCodes: string[];
  supplierKeys: string[];
  materialKeys: string[];
  dateFrom: string | null;
  dateTo: string | null;
  monthsBack: number;
  minOverdueDays: number | null;
  overdueOnly: boolean;
}

export interface InstanceResumePosition {
  offset: number;
  limit: number;
  nextOffset: number | null;
  total: number;
}

export interface InstanceList {
  code: string;
  state: InstanceState;
  reason: string | null;
  detail: string | null;
  total: number | null;
  offset: number;
  limit: number;
  rows: InstanceRow[];
  summary: InstanceSummary | null;
  excludedRows: ExcludedRow[];
  filters: InstanceFilterState | null;
  resume: InstanceResumePosition | null;
  warnings: string[];
}

export interface InstanceQueryParams {
  orgCodes?: string[];
  supplierKeys?: string[];
  materialKeys?: string[];
  dateFrom?: string;
  dateTo?: string;
  monthsBack?: number;
  minOverdueDays?: number;
  overdueOnly?: boolean;
  offset?: number;
  limit?: number;
}

export interface MetricDefinition {
  id: number;
  kpiCode: string;
  kpiName: string;
  businessDefinition: string | null;
  formula: string | null;
  numerator: string | null;
  denominator: string | null;
  grain: string | null;
  unit: string | null;
  dataSource: string | null;
  status: string | null;
  owner: string | null;
}

export interface C4Availability {
  available: boolean;
  provider: string;
  reason: string | null;
  requiredContract: string[];
  /** C4 已交付且被消费时填充的语义层（加性字段；未消费时为 null / 空）。 */
  contractVersion?: string | null;
  semanticReleaseId?: number | null;
  semanticManifestHash?: string | null;
  semanticSchemaVersion?: string | null;
  semanticReleaseDomain?: string | null;
  semanticReleaseStatus?: string | null;
  semanticBaseReleaseId?: number | null;
  source?: {
    sourceKey: string;
    datasourceName: string;
    bindingRole: string;
  } | null;
  grain?: { timeUnit: string; timeProperty: string | null } | null;
  unit?: string | null;
  metrics?: Array<{
    metricName: string;
    metricAlias: string | null;
    metricType: string | null;
    aggFunction: string | null;
    unit: string | null;
    grainKeys: string[];
    kpiCodes: string[];
  }>;
  filters?: Array<{
    property: string;
    operator: string;
    value: unknown;
    values: unknown[];
  }>;
  timeWindow?: {
    property: string;
    dateFrom: string;
    dateTo: string;
    boundary: string;
  } | null;
  effectiveOrgCodes?: string[] | null;
  maskedProperties?: string[];
  queryHash?: string | null;
  instanceKeyContract?: {
    orgProperty: string | null;
    keyProperties: string[];
    rowKeyFormat: string;
  } | null;
  unmappedLegacyFilters?: string[];
}

export interface MetricTimeWindow {
  today: string;
  dateFrom: string | null;
  dateTo: string | null;
  monthsBack: number;
}

export interface MetricExplanation {
  code: string;
  metricCode: string;
  state: "READY" | "UNAVAILABLE";
  metric: MetricDefinition | null;
  c4: C4Availability;
  source: string;
  semanticVersion: string | null;
  filters: InstanceFilterState | null;
  time: MetricTimeWindow | null;
  summary: InstanceSummary | null;
  excludedRows: ExcludedRow[];
  drilldownPath: string | null;
  reason: string | null;
  warnings: string[];
}

export type BasisStatus =
  | "VERIFIED"
  | "EXPIRED"
  | "NOT_YET_EFFECTIVE"
  | "CONFLICT"
  | "MISSING_BASIS"
  | "UNAVAILABLE";

export interface KnowledgeRelation {
  relationId: number;
  documentKey: string;
  documentName: string | null;
  versionId: number | null;
  versionLabel: string | null;
  effectiveAt: string | null;
  entityType: string;
  entityKey: string;
  relationType: string;
  appliesTo: string[];
  basisStatus: BasisStatus;
  basisReason: string | null;
  policyVersion: string | null;
  evidencePath: string | null;
}

export interface KnowledgeCandidate {
  candidateId: number;
  documentKey: string;
  documentName: string | null;
  entityType: string;
  entityKey: string;
  relationType: string;
  confidence: number;
  status: string;
  reason: string | null;
  reviewHref: string;
  blocksFormal: boolean;
}

export interface KnowledgeFact {
  kind: string;
  label: string;
  value: string | null;
}

export interface KnowledgePanel {
  code: string;
  state: "READY" | "EMPTY" | "UNAVAILABLE";
  degraded: boolean;
  basisState: BasisStatus;
  warnings: string[];
  verifiableFacts: KnowledgeFact[];
  formal: KnowledgeRelation[];
  candidates: KnowledgeCandidate[];
  conflicts: string[];
  coverageNote: string;
}

export interface EvidenceLocator {
  kind: string | null;
  page: number | null;
  bbox: number[] | null;
  coordSystem: string | null;
  sectionName: string | null;
  paragraphNo: number | null;
  sheet: string | null;
  cellRange: string | null;
  rowStart: number | null;
  rowEnd: number | null;
  colStart: number | null;
  colEnd: number | null;
  imageSha256: string | null;
  imageOrdinal: number | null;
  blockIds: string[];
  graphics: Array<Record<string, unknown>>;
}

export interface WorkbenchEvidence {
  evidenceId: number;
  objectCode: string;
  sourceType: string;
  status: "resolved" | "no_version" | "unknown_version";
  reason: string;
  documentKey: string | null;
  versionId: number | null;
  segmentId: string | null;
  locator: EvidenceLocator | null;
  contentHash: string | null;
  excerpt: string | null;
  sourcePath: string | null;
  previewPath: string | null;
  requiresRecheck: boolean;
}
