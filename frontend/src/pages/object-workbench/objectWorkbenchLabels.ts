/**
 * 对象工作台的**中文标签**（枚举值 / 契约标识符 ⇒ 人能读的说明）。
 *
 * 为什么单独成文件：
 * 界面此前大量直出内部枚举（`BREAKING` / `VERIFIED_NO_IMPACT` / `STRING` …），
 * 一般用户（非本体专家）看不懂 ⇒ 按《界面可用性与可理解性规范》1.1 一律走 i18n。
 *
 * 三条硬约定：
 * 1. **枚举值一律有中文标签**（`objectWorkbench.enums.<组>.<值>`）；
 * 2. **未知值回退显示原值**（绝不显示 `undefined` / 空白，也不丢原值）；
 * 3. **契约标识符保留原键**（对象代码 / 技术标识 / 类名 / 源表…）——
 *    用户要能拿它反查接口或日志 ⇒ 只在旁边加中文解释，不替换。
 *
 * 纯函数（不依赖 React）⇒ 可直接单测。
 */

/** 翻译函数签名（与 `i18n/useTranslation` 的 `t` 一致）。 */
export type Translate = (
  key: string,
  vars?: Record<string, string | number | boolean>,
) => string;

/**
 * 枚举分组 —— 与 i18n `objectWorkbench.enums` 下的子对象**一一对应**。
 *
 * ⚠️ 这里列出的是**已知取值全集**（来自后端枚举 / 常量）：
 * 列表之外的取值走「回退显示原值」，不会报错、也不会显示成空白。
 */
export const ENUM_GROUPS = {
  /** 工作台关系行的关系类型（语义关系词表）。 */
  relationType: [
    "SUPPLIES",
    "CONTAINS",
    "GENERATES",
    "INSPECTED_BY",
    "GENERATED",
    "RELATED_TO",
  ],
  /** 业务对象类型（主数据 / 交易单据 / 参考配置 / 事件）。 */
  objectType: ["Master", "Transaction", "Reference", "Event"],
  /** 字段数据类型。 */
  dataType: ["STRING", "INT", "DECIMAL", "DATETIME", "BOOLEAN"],
  /** 类在对象里的角色。 */
  classRole: ["HEADER", "RELATED"],
  /** 发布治理：待办种类。 */
  governanceTodoKind: [
    "DISCOVERY_CANDIDATE",
    "RELATION_REVIEW",
    "PROPOSAL_REVIEW",
    "RELEASE_VALIDATION",
  ],
  /** 发布治理：待办状态。 */
  governanceTodoStatus: ["DRAFT", "IN_REVIEW", "REJECTED", "VALIDATED"],
  /** 发布治理：版本差异的变更类型。 */
  governanceChangeKind: [
    "CLASS_ADDED",
    "CLASS_REMOVED",
    "CLASS_ALIAS_CHANGED",
    "CLASS_DESCRIPTION_CHANGED",
    "CLASS_SOURCE_TABLE_CHANGED",
    "CLASS_OBJECT_TYPE_CHANGED",
    "CLASS_OWNER_CHANGED",
    "CLASS_PARENT_CHANGED",
    "PROPERTY_ADDED",
    "PROPERTY_REMOVED",
    "PROPERTY_ALIAS_CHANGED",
    "PROPERTY_BUSINESS_ALIASES_CHANGED",
    "PROPERTY_DESCRIPTION_CHANGED",
    "PROPERTY_TYPE_CHANGED",
    "PROPERTY_KEY_CHANGED",
    "PROPERTY_REF_CHANGED",
    "PROPERTY_SOURCE_COLUMN_CHANGED",
    "PROPERTY_UNIT_CHANGED",
    "PROPERTY_ALLOWED_VALUES_CHANGED",
    "PROPERTY_REQUIRED_CHANGED",
    "PROPERTY_RANGE_CHANGED",
    "PROPERTY_PATTERN_CHANGED",
    "JOIN_ADDED",
    "JOIN_REMOVED",
    "JOIN_TARGET_CHANGED",
    "JOIN_COLUMNS_CHANGED",
    "JOIN_TYPE_CHANGED",
    "JOIN_RELATION_TYPE_CHANGED",
    "JOIN_DESCRIPTION_CHANGED",
    "BINDING_ADDED",
    "BINDING_REMOVED",
    "BINDING_FILTER_EXPRESSION_CHANGED",
    "BINDING_FILTER_ALLOWLIST_CHANGED",
    "BINDING_PROPERTY_ADDED",
    "BINDING_PROPERTY_REMOVED",
    "BINDING_PROPERTY_SOURCE_COLUMN_CHANGED",
    "BINDING_PROPERTY_TRANSFORM_CHANGED",
    "BINDING_PROPERTY_KEY_ORDINAL_CHANGED",
  ],
  /** 发布治理：变更严重度。 */
  governanceSeverity: ["BREAKING", "ADDITIVE", "COSMETIC"],
  /** 发布治理：影响面核验结论。 */
  governanceImpactState: [
    "VERIFIED_NO_IMPACT",
    "IMPACTED",
    "UNKNOWN",
    "INCOMPLETE",
    "TRUNCATED",
  ],
  /** 发布治理：影响面核验维度。 */
  governanceDimension: [
    "OBJECTS",
    "METRICS",
    "RELATIONS",
    "LISTS",
    "APPLICATIONS",
    "DOCUMENTS",
  ],
  /** 发布治理：影响面条目的种类。 */
  governanceImpactKind: ["OBJECT", "METRIC", "RELATION"],
  /** 发布治理：版本差异的分区。 */
  governanceSection: [
    "classes",
    "properties",
    "joins",
    "sourceBindings",
    "metrics",
    "kpis",
  ],
  /** 规则 / 函数 / 动作 的类别。 */
  capabilityKind: ["RULE", "FUNCTION", "ACTION"],
  /** 业务指标状态。 */
  kpiStatus: ["DRAFT", "PUBLISHED", "DEPRECATED"],
  /** 知识候选的处置状态。 */
  knowledgeCandidateStatus: [
    "PENDING",
    "CANDIDATE",
    "ACCEPTED",
    "MODIFIED",
    "MERGED",
    "REJECTED",
    "VOID",
  ],
  /** 制度依据的状态。 */
  basisStatus: [
    "VERIFIED",
    "EXPIRED",
    "NOT_YET_EFFECTIVE",
    "CONFLICT",
    "MISSING_BASIS",
    "UNAVAILABLE",
  ],
  /** 实例行的业务状态（来自业务库；未列出的取值回退显示原值）。 */
  instanceLineStatus: ["OPEN", "CLOSED"],
  /** 制度依据与对象的关系类型（文档-实体关联词表）。 */
  knowledgeRelationType: [
    "CONTRACT",
    "8D_REPORT",
    "AUDIT_REPORT",
    "SPEC",
    "SOP",
    "QUALITY_AGREEMENT",
    "INSPECTION_SPEC",
    "REMEDIATION_REPORT",
    "OTHER",
  ],
  /** 证据可回查状态。 */
  evidenceStatus: ["resolved", "no_version", "unknown_version"],
  /** 证据不可回查的原因码。 */
  evidenceReason: [
    "RESOLVED",
    "NO_VERSION_DIMENSION",
    "NOT_DOCUMENT_EVIDENCE",
    "NO_ASSET",
    "VERSION_ROW_MISSING",
    "ORIGINAL_POINTER_MISSING",
  ],
  /** 证据定位类型。 */
  evidenceKind: ["pdf", "excel", "excelImage", "image", "text"],
} as const satisfies Readonly<Record<string, readonly string[]>>;

/** 枚举分组名。 */
export type EnumGroup = keyof typeof ENUM_GROUPS;

/** 已知枚举值的集合（供守卫测试枚举全集用）。 */
export const ENUM_GROUP_NAMES = Object.keys(ENUM_GROUPS) as EnumGroup[];

/**
 * 取枚举值的中文标签。
 *
 * - **已知值** ⇒ 走 i18n（`objectWorkbench.enums.<组>.<值>`）；
 * - **未知值** ⇒ **回退显示原值**（不丢信息、不显示 undefined）；
 * - 空值 ⇒ 「-」（占位）。
 */
export function enumLabel(
  t: Translate,
  group: EnumGroup,
  value: string | null | undefined,
): string {
  if (value === null || value === undefined || value === "") return "-";
  const known = ENUM_GROUPS[group] as readonly string[];
  if (!known.includes(value)) return value;
  const key = `objectWorkbench.enums.${group}.${value}`;
  const label = t(key);
  // 缺词条时 i18n 回退成 key 本身 ⇒ 再回退成原值（保证「未知值显示原值」）。
  return label === key ? value : label;
}
