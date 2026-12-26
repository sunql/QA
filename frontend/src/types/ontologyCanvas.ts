/** ONT-07 · 本体画布（多视图）类型。
 *
 * ⚠️ **统一对象标识**：四个视图（列表 / 卡片 / 层级树 / 画布）里的同一个对象
 * 用**同一个** ``objectKey``（``"<kind>:<code>"``，见
 * ``utils/ontologyObjectKey.ts``）⇒ 跨视图选中 / 定位 / 撤销连线都按这把键走，
 * 不靠显示名匹配（同名不同编码必须可区分）。
 *
 * 与后端契约一一对应（``backend/app/schemas/ontology_canvas.py``）。
 */

/** 节点种类：本体类 / 业务对象。 */
export type CanvasNodeKind = "CLASS" | "OBJECT";

/** 边种类：继承 / 语义关系 / 物理映射 / 业务对象绑定。 */
export type CanvasEdgeKind = "INHERITANCE" | "RELATION" | "JOIN" | "BINDING";

/** 分组维度：按类型 / 按责任部门 / 按责任人。 */
export type CanvasDimension = "type" | "department" | "user";

/** 画布节点。 */
export interface CanvasNode {
  objectKey: string;
  kind: CanvasNodeKind;
  code: string;
  name: string | null;
  sourceTable: string | null;
  objectType: string | null;
  /** 父类编码（本体类）/ 头类编码（业务对象） */
  parentCode: string | null;
  propertyCount: number;
  referenceCount: number;
  relationCount: number;
  /** 缺项清单（空值 / 空白 / 未建立关联 ⇒ 未填） */
  missingFields: string[];
  /** 待维护（缺任一项） */
  pendingMaintenance: boolean;
  /** 当前主体能否走治理写面（与后端 ``requireAdmin`` 同口径，仅作展示提示） */
  canWrite: boolean;
}

/** 画布边。 */
export interface CanvasEdge {
  objectKey: string;
  kind: CanvasEdgeKind;
  sourceKey: string;
  targetKey: string;
  label: string;
  relationType: string | null;
}

/** 画布分组。 */
export interface CanvasGroup {
  kind: string;
  /** 组键（``null`` = 待维护组，如「待维护对象类型」） */
  key: string | null;
  label: string | null;
  count: number;
  nodeKeys: string[];
}

/** 画布图（一次调用给全量：节点 + 边 + 分组 + 规模）。 */
export interface CanvasGraph {
  dimension: CanvasDimension;
  nodes: CanvasNode[];
  edges: CanvasEdge[];
  groups: CanvasGroup[];
  nodeCount: number;
  edgeCount: number;
  totalNodeCount: number;
  totalEdgeCount: number;
}

/** 列表视图（与画布**同一把对象键**）。 */
export interface CanvasList {
  nodes: CanvasNode[];
  total: number;
  pendingCount: number;
}

/** 卡片视图（分组 + 成员）。 */
export interface CanvasCards {
  dimension: CanvasDimension;
  groups: CanvasGroup[];
  total: number;
  pendingCount: number;
}

/** 层级树节点（父子链）。 */
export interface CanvasTreeNode {
  objectKey: string;
  code: string;
  name: string | null;
  pendingMaintenance: boolean;
  children: CanvasTreeNode[];
}

/** 层级树视图。 */
export interface CanvasTree {
  roots: CanvasTreeNode[];
  total: number;
}

/** 节点详情（属性 / 物理映射 / 关联知识 + 基线摘要）。 */
export interface CanvasNodeDetail {
  objectKey: string;
  code: string;
  alias: string | null;
  sourceTable: string | null;
  objectType: string | null;
  parentCode: string | null;
  /** 生效行摘要（INT-02 ``base_digest`` 口径）⇒ 提交编辑时带回做「过期修订」判定 */
  baseDigest: string | null;
  properties: CanvasPropertyRow[];
  joins: CanvasJoinRow[];
  knowledge: CanvasKnowledgeRow[];
}

/** 属性行。 */
export interface CanvasPropertyRow {
  objectKey: string;
  code: string;
  alias: string | null;
  dataType: string | null;
  isPrimaryKey: boolean;
  isForeignKey: boolean;
  sourceColumn: string | null;
  refClassCode: string | null;
  description: string | null;
  baseDigest: string | null;
}

/** 物理映射行。 */
export interface CanvasJoinRow {
  objectKey: string;
  sourceCode: string | null;
  targetCode: string | null;
  sourceColumns: string[];
  targetColumns: string[];
  joinType: string | null;
  relationType: string | null;
}

/** 关联知识行（按密级过滤后的文档）。 */
export interface CanvasKnowledgeRow {
  documentId: string;
  title: string;
  documentType: string | null;
  relationType: string;
}

/** 编辑种类。 */
export type CanvasEditKind =
  | "SET_PARENT"
  | "SET_PROPERTY_REF"
  | "CREATE_RELATION"
  | "DELETE_RELATION";

/** 一次画布编辑（写前校验的输入）。
 *
 * ⚠️ **方向语义**：``SET_PARENT`` 的 ``sourceCode`` = **被改父类关系的子类**
 * （该生效行），``targetCode`` = **新的父类**；``CREATE_RELATION`` 的
 * ``sourceCode`` / ``targetCode`` = 语义关系**起点 / 终点**。
 */
export interface CanvasEdit {
  kind: CanvasEditKind;
  sourceCode: string;
  targetCode?: string | null;
  propertyCode?: string | null;
  relationType?: string | null;
  /** 打开节点时读到的基线摘要（不一致 ⇒ 过期修订） */
  baseDigest?: string | null;
}

/** 写前校验的问题码（与 ONT-09 模板问题码**同码** ⇒ 前端一套提示文案）。 */
export type CanvasIssueCode =
  | "CYCLIC_INHERITANCE"
  | "MISSING_REFERENCE"
  | "DUPLICATE_CODE"
  | "STALE_REVISION"
  | "UNKNOWN_CLASS"
  | "UNKNOWN_PROPERTY"
  | "INVALID_RELATION_TYPE"
  | "SELF_RELATION"
  | "TARGET_NOT_FOUND"
  | "ONT07_EDIT_NOT_DRAFTABLE";

/** 写前校验的问题。 */
export interface CanvasIssue {
  code: CanvasIssueCode | string;
  message: string;
  severity: "error" | "warning";
  field: string | null;
  fixHint: string | null;
}

/** 写前校验结论（**零写入**）。 */
export interface CanvasValidation {
  ok: boolean;
  issues: CanvasIssue[];
  affectedClassCodes: string[];
  /** 受影响边集合（**画布同一把键** ⇒ 前端可直接高亮） */
  affectedEdgeKeys: string[];
}

/** 草稿项（INT-02 草稿组读模型的一条）。 */
export interface CanvasDraftItem {
  id: number;
  itemOrder: number;
  kind: string;
  operation: string;
  targetId: number | null;
  payload: Record<string, unknown>;
  baseDigest: string;
  baseReleaseId: number | null;
  candidateDigest: string | null;
  status: string;
  createdBy: string;
  reviewedBy: string | null;
  publishedAt: string | null;
}

/** 草稿提交回执（INT-02 草稿组读模型）。 */
export interface CanvasDraft {
  draftKey: string;
  status: string;
  baseReleaseId: number | null;
  createdBy: string;
  items: CanvasDraftItem[];
}
