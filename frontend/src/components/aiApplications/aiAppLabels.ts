/** AI 应用管理 · **中文解释**（给非本体专家的一般用户看）。
 *
 * 为什么单独成文件：
 * 界面上的状态 / 授权主体 / 审计动作 / 清单字段路径原本直接显示英文枚举与内部键
 * （`VALIDATED` / `ROLE` / `published` / `query.kind`）⇒ 一般用户看不懂，
 * 也无法把界面上的东西反查回接口契约。
 *
 * 这里统一做三件事：
 * 1. **枚举 ⇒ 中文标签**（走 i18n；**未知值回退显示原值**，不显示 `undefined`）；
 * 2. **契约标识符 ⇒ 保留原键 + 旁边给中文解释**（反查接口要靠原键）；
 * 3. **清单字段路径 / 原因码 ⇒ 中文解释**（保留原串，便于反查日志）。
 *
 * 纯函数（不依赖 React）⇒ 可直接单测。
 */

/** 与 `useTranslation().t` 同签名（供非 React 场景复用）。 */
export type Translate = (
  key: string,
  vars?: Readonly<Record<string, string | number | boolean>>,
) => string;

/**
 * 翻译 + **回退原值**。
 *
 * ⚠️ `t()` 缺 key 时返回 key 本身 ⇒ 直接渲染会显示 `aiApplications.xxx.YYY`。
 * ⇒ 一律经此函数：拿不到译文就显示**原始枚举值**（至少用户认得出那是个状态码）。
 */
export function translatedOrRaw(t: Translate, key: string, raw: string): string {
  const label = t(key);
  return label === key ? raw : label;
}

/** 应用 / 版本状态（`ACTIVE` / `DRAFT` / `GRAY` / …）。 */
export function appStatusLabel(t: Translate, status: string): string {
  return translatedOrRaw(t, `aiApplications.statusLabels.${status}`, status);
}

/** 校验状态（`VALID` / `INVALID` / `UNVALIDATED`）。 */
export function validationStatusLabel(
  t: Translate,
  status: string,
): string {
  return translatedOrRaw(
    t,
    `aiApplications.validationLabels.${status}`,
    status,
  );
}

/** 审计动作（`published` / `gray` / `version_retired` / …）。 */
export function auditActionLabel(t: Translate, action: string): string {
  return translatedOrRaw(
    t,
    `aiApplications.auditActionLabels.${action}`,
    action,
  );
}

/**
 * 审计事件类型（`ai_application_published` / …）。
 *
 * ⚠️ 后端事件类型 = `ai_application_{动作}` ⇒ **沿用动作的中文名**即可，
 * 不必再维护一张事件表（新增动作时不会漏翻译）。
 */
export function auditEventLabel(t: Translate, eventType: string): string {
  const prefix = "ai_application_";
  if (eventType.startsWith(prefix)) {
    return auditActionLabel(t, eventType.slice(prefix.length));
  }
  return translatedOrRaw(
    t,
    `aiApplications.auditEventLabels.${eventType}`,
    eventType,
  );
}

/** 授权主体类型（`ROLE` / `USER` / `ORG`）。 */
export function subjectTypeLabel(
  t: Translate,
  subjectType: string,
): string {
  return translatedOrRaw(
    t,
    `aiApplications.subjectTypeLabels.${subjectType}`,
    subjectType,
  );
}

/** 授权权限（`READ` ⇒ 只读）。 */
export function permissionLabel(t: Translate, permission: string): string {
  return translatedOrRaw(
    t,
    `aiApplications.permissionLabels.${permission}`,
    permission,
  );
}

/** 语义发布状态（`ACTIVE` / `ARCHIVED`）。 */
export function releaseStatusLabel(t: Translate, status: string): string {
  return translatedOrRaw(
    t,
    `aiApplications.releaseStatusLabels.${status}`,
    status,
  );
}

/** 模型能力类型（`chat` / `vision`）。 */
export function modelCapabilityLabel(
  t: Translate,
  capability: string,
): string {
  return translatedOrRaw(
    t,
    `aiApplications.modelCapabilityLabels.${capability}`,
    capability,
  );
}

/** 决策表状态（`PUBLISHED` / `ARCHIVED`）。 */
export function ruleStatusLabel(t: Translate, status: string): string {
  return translatedOrRaw(
    t,
    `aiApplications.ruleStatusLabels.${status}`,
    status,
  );
}

/** 决策表目录项的**可选性**（与后端 `ai_application_rule_guard` 同一口径）。 */
export interface RuleSelectableLike {
  status?: string | null;
  retired?: boolean | null;
  expired?: boolean | null;
  notYetEffective?: boolean | null;
}

/**
 * 决策表是否**可选**（能引用进应用清单）。
 *
 * 只有「当前已发布 + 在有效期内」才可选：退役 / 已过期 / 尚未生效一律不可选
 * ⇒ 前端先禁用（不许填完才炸），后端再拒绝（兜底）。
 */
export function isRuleSelectable(rule: RuleSelectableLike): boolean {
  return (
    rule.status === "PUBLISHED" &&
    !rule.retired &&
    !rule.expired &&
    !rule.notYetEffective
  );
}

/**
 * 决策表目录项的**中文状态标记**（已发布 / 已退役 / 已过期 / 尚未生效）。
 *
 * 退役优先：退役规则已由「已退役」说明，不再叠加有效期标记。
 */
export function ruleStateMarks(t: Translate, rule: RuleSelectableLike): string[] {
  if (rule.retired) return [t("aiApplications.designer.ruleRetired")];
  if (rule.expired) return [t("aiApplications.designer.ruleExpired")];
  if (rule.notYetEffective) {
    return [t("aiApplications.designer.ruleNotEffective")];
  }
  return [ruleStatusLabel(t, rule.status ?? "")];
}

/** 清单**顶层段**的中文名（`semanticRelease` ⇒ 「语义发布」）。 */
const SECTION_KEYS: readonly string[] = [
  "semanticRelease",
  "objects",
  "metrics",
  "knowledgeSnapshots",
  "tools",
  "modelConfigs",
  "promptTemplates",
  "evaluationReports",
  "rules",
  "query",
  "rolePolicy",
  "actions",
  "schemaVersion",
];

/** 清单**叶子字段**的中文名（`query.kind` ⇒ 「查询口径」）。 */
const LEAF_KEYS: readonly string[] = [
  "query.kind",
  "query.dataset",
  "query.defaultAsOfDate",
  "query.metricCode",
  "query.metricVersion",
  "query.requireRefresh",
  "query.closedStatuses",
  "rolePolicy.allowedRoles",
  "rolePolicy.deniedRoles",
  "rolePolicy.emptyReason",
  "actions.items",
  "actions.emptyReason",
  "tools.blockedCategories",
];

/**
 * 清单字段路径的**中文解释**（保留原键，界面上「中文（原键）」并排显示）。
 *
 * - 叶子字段命中 ⇒ 用字段级中文名（`query.kind` ⇒ 「查询口径」）；
 * - 否则退到**段级**中文名（`semanticRelease.items[0].releaseId` ⇒ 「语义发布」）；
 * - 再否则 ⇒ 「其他配置项」（不吞掉原键）。
 */
export function manifestPathLabel(t: Translate, path: string): string {
  const raw = typeof path === "string" ? path.trim() : "";
  if (raw === "") return t("aiApplications.pathLabels.other");
  if (LEAF_KEYS.includes(raw)) {
    return translatedOrRaw(
      t,
      `aiApplications.pathLabels.${raw.replace(/\./g, "_")}`,
      raw,
    );
  }
  const section = raw.split(/[.[]/)[0] ?? "";
  if (SECTION_KEYS.includes(section)) {
    return translatedOrRaw(
      t,
      `aiApplications.pathLabels.${section}`,
      section,
    );
  }
  return t("aiApplications.pathLabels.other");
}

/** 校验原因码的中文解释（`SEMANTIC_RELEASE_NOT_FOUND` ⇒ 「找不到已发布的语义发布」）。 */
export function reasonCodeLabel(t: Translate, reason: string): string {
  return translatedOrRaw(
    t,
    `aiApplications.reasonLabels.${reason}`,
    reason,
  );
}

/** 业务错误码的**可操作**中文说明（无对应文案时返回空串 ⇒ 调用方回退通用文案）。 */
export function errorCodeHint(t: Translate, code: string): string {
  const key = `aiApplications.errorHints.${code}`;
  const label = t(key);
  return label === key ? "" : label;
}
