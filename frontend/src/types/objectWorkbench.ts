/** 对象工作台类型定义 —— 对应后端 `app/schemas/object_workbench.py`（camelCase JSON）。 */

/** 作用域内类的角色。 */
export type WorkbenchClassRole = "HEADER" | "RELATED";

export interface WorkbenchClass {
  id: number;
  className: string;
  classAlias: string | null;
  role: WorkbenchClassRole;
  sourceTable: string | null;
  objectType: string | null;
  objectOwner: string | null;
  version: number;
  updatedTime: string | null;
  /** 该类被多少个业务对象引用（≥2 ⇒ 共享类 ⇒ 禁写）。 */
  sharedWithCount: number;
  shared: boolean;
  /** 共享时列出受影响对象 code。 */
  impactObjectCodes: string[];
}

export interface WorkbenchField {
  id: number;
  classId: number;
  className: string;
  /** 业务名（property_alias）。 */
  businessName: string | null;
  /** 技术标识（property_name）—— 与旧页签读同一个字段标识。 */
  technicalName: string;
  dataType: string;
  unit: string | null;
  allowedValues: string[] | null;
  /** 来源：物理表 + 源列。 */
  source: string | null;
  sourceColumn: string | null;
  isNullable: boolean;
  isPrimaryKey: boolean;
  isForeignKey: boolean;
  refClassId: number | null;
  description: string | null;
  /** 字段内容摘要（乐观并发比较条件）。 */
  revision: string;
  /** 是否可在本工作台写入（独占类 + 维护权限）。 */
  editable: boolean;
  /** 共享字段 ⇒ 受影响对象 code。 */
  impactObjectCodes: string[];
}

/** 工作台读模型里的**业务指标**（KPI 目录口径）。 */
export interface WorkbenchKpi {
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

/** @deprecated 旧的本��指标口径（已切 KPI 目录）。 */
export interface WorkbenchMetric {
  id: number;
  metricName: string;
  metricAlias: string | null;
  formula: string;
  aggFunction: string;
  targetClassId: number | null;
  status: string | null;
  owner: string | null;
}

export interface WorkbenchJoin {
  /** 源类名（服务端解析；另一侧常在对象作用域之外） */
  sourceClassName?: string | null;
  id: number;
  sourceClassId: number;
  sourceColumns: string[];
  targetClassId: number;
  targetColumns: string[];
  joinType: string;
  relationType: string;
  description: string | null;
}

export interface WorkbenchRelation {
  sourceClassName?: string | null;
  targetClassName?: string | null;
  id: number;
  sourceClassId: number;
  targetClassId: number;
  relationType: string;
  description: string | null;
  /** 是否有对应的可执行 Join；false ⇒ 未验证关系，不产生 SQL。 */
  hasExecutableJoin: boolean;
}

export interface WorkbenchSibling {
  code: string;
  name: string;
  headerClassId: number | null;
  relation: "SELF" | "RELATED";
}

export interface WorkbenchCapabilities {
  canEditFields: boolean;
  canQueryInstances: boolean;
  canPublish: boolean;
  /** 不可用原因（服务端判定，直接进 UI）。 */
  reasons: string[];
}

export interface ObjectWorkbench {
  code: string;
  name: string;
  description: string | null;
  primaryDomainId: string;
  attachedDomainIds: string[];
  graphLabel: string | null;
  headerClassId: number | null;
  /** 是否已绑定主类（false ⇒ 禁查实例 / 禁发布）。 */
  bound: boolean;
  revision: string;
  updatedTime: string | null;
  classes: WorkbenchClass[];
  fields: WorkbenchField[];
  kpis: WorkbenchKpi[];
  joins: WorkbenchJoin[];
  relations: WorkbenchRelation[];
  siblings: WorkbenchSibling[];
  capabilities: WorkbenchCapabilities;
}

/** 字段写入请求（乐观并发）。 */
export interface WorkbenchFieldUpdate {
  expectedRevision: string;
  businessName?: string | null;
  description?: string | null;
  unit?: string | null;
  allowedValues?: string[] | null;
  sourceColumn?: string | null;
  dataType?: string | null;
}

export interface WorkbenchFieldUpdateResult {
  field: WorkbenchField;
  revision: string;
}

/** 冲突详情（后端 `details` 字段）。 */
export interface WorkbenchConflictDetails {
  code: "REVISION_CONFLICT" | "SHARED_FIELD_BLOCKED";
  expectedRevision?: string;
  currentRevision?: string;
  current?: WorkbenchField;
  impactObjectCodes?: string[];
}

/** 建模向导「查重」结果。 */
export interface ObjectModelingCheck {
  duplicateCodes: string[];
  duplicateClassNames: string[];
  suggestedCode: string | null;
}

/** 可挂载指标选项（ONT-02 业务能力：把已有指标关联到业务对象）。 */
/** 可关联的业务指标（KPI 目录口径 + 是否已关联）。 */
export interface WorkbenchKpiOption {
  id: number;
  kpiCode: string;
  kpiName: string;
  businessDefinition: string | null;
  unit: string | null;
  grain: string | null;
  datasourceId: number | null;
  status: string | null;
  owner: string | null;
  attached: boolean;
}

/** @deprecated 旧的本体指标选项（已切 KPI 目录）。 */
export interface WorkbenchMetricOption {
  id: number;
  metricName: string;
  metricAlias: string | null;
  aggFunction: string;
  targetClassId: number | null;
  status: string | null;
  /** 是否已显式挂载到本对象。 */
  attached: boolean;
}
