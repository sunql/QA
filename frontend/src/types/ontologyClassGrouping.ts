/** 本体类**卡片视图**（分组）类型（V1.2 计划 §3.1）。 */

/** 分组维度：按对象类型 / 按责任部门+责任人。 */
export type ClassGroupingDimension = "type" | "owner";

/** 缺项标记（与后端 `MISSING_*` 常量一一对应）。 */
export type ClassMissingField = "objectType" | "department" | "user";

/** 组 kind：类型组 / 待维护类型 / 部门组 / 待维护部门 / 责任人组 / 待维护责任人。 */
export type ClassGroupKind =
  | "type"
  | "pendingType"
  | "department"
  | "pendingDepartment"
  | "user"
  | "pendingUser";

/** 一个类一张卡片。 */
export interface OntologyClassCard {
  id: number;
  className: string;
  classAlias: string | null;
  /** 与列表视图同一套筛选字段（类名/别名/源表/描述） */
  sourceTable: string | null;
  description: string | null;
  objectType: string | null;
  /** 责任部门标识（organizations.code） */
  responsibleDepartment: string | null;
  /** 责任部门显示名（服务端解析） */
  responsibleDepartmentName: string | null;
  /** 责任人标识（users.username） */
  responsibleUser: string | null;
  /** 责任人显示名（服务端解析） */
  responsibleUserName: string | null;
  /** 缺项清单（空值 / 空白 / 未建立关联 ⇒ 未填） */
  missingFields: ClassMissingField[];
}

/** 二级组（责任维度：部门内按责任人分组）。 */
export interface OntologyClassSubGroup {
  kind: ClassGroupKind;
  key: string | null;
  label: string | null;
  count: number;
  classIds: number[];
}

/** 一级组（类型组 / 部门组）。 */
export interface OntologyClassGroup {
  kind: ClassGroupKind;
  key: string | null;
  label: string | null;
  count: number;
  classIds: number[];
  subgroups: OntologyClassSubGroup[];
}

/** 分组结果（一次调用给全量：分组 + 计数 + 卡片数据）。 */
export interface OntologyClassGrouping {
  dimension: ClassGroupingDimension;
  /** 授权范围内可见的类总数 */
  total: number;
  /** 去重后的待维护类数（同一类缺多项只计一次） */
  pendingCount: number;
  groups: OntologyClassGroup[];
  classes: OntologyClassCard[];
}
