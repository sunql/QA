/**
 * NAV 视觉样板作用域（V1.3 · UI-V01 / UI-V05）＋ **共用样式模板**（Q4-C02）。
 *
 * 为什么要有「作用域」而不是直接改全局 token：
 * - 《视觉验收标准》是**样板页**（数据中心 / 业务对象管理，V1.3 矩阵里的 V31）的判定基准；
 * - V1.3 总控要求「样板仅对隔离候选的 V31 路由启用」「G1 前其他页面仅做防回归」，
 *   UI-V01 验收标准另写明「普通路由与暗色模式不受试验样式影响」，UI-V05 要求
 *   「先挂样板根节点」「关闭样板后原有布局还原」；
 * - 因此标准值一律以 **CSS 变量** 表达：全局 token 保持原值（其它路由零影响），
 *   样板路由上由**外壳根节点**局部覆写 ⇒ 去掉覆写即整体还原。
 *
 * 各组件用 `var(--xxx, <改标准前的全局默认值>)` 消费本作用域变量；
 * 本模块是「样板路由判定」与「标准值 → CSS 变量」的唯一事实源。
 *
 * ── Q4-C02：样板 → 共用模板（按路由批次启用）────────────────────────
 * V31 样板签认（G1，2026-12-30）后，样板变量升级为**可按路由批次启用的共用模板**：
 * - `NAV_SAMPLE_SCOPE_BATCHES` = 批次 id → 路由前缀清单（**批次登记表**）；
 * - `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` = **启用清单**（单点修改处）——
 *   默认只启用**已迁批次**（当前 = v31 + v32）⇒ **未迁移页面零影响**（旧壳回退成立）；
 * - 后续批次（C03 应用目录/首页、C04 数据中心与应用中心）只需在批次登记表里
 *   登记前缀、并把批次 id 加进启用清单即可，**不必改本模块其它部分**；
 * - 回退 = 从启用清单里移除批次 id（§5「按路由撤销启用清单」）。
 */
import type { CSSProperties } from "react";
import { useLocation } from "react-router-dom";

import { useThemeStore } from "../stores/themeStore";

/** 样板路由前缀（业务对象管理，含其对象工作台详情）。 */
export const NAV_SAMPLE_PATH_PREFIX = "/business-objects";

/** Q4-C02：对象工作台**列表**路由前缀（其详情 `/business-objects/:code` 已被 V31 批次覆盖）。 */
export const NAV_OBJECT_WORKBENCH_PATH_PREFIX = "/object-workbench";

/** Q4-C03：应用目录（V69，`/applications`，含 `?appKey=` 等 query）。 */
export const NAV_APPLICATIONS_PATH_PREFIX = "/applications";

/** Q4-C03：默认首页工作台（`/home`）。 */
export const NAV_HOME_PATH_PREFIX = "/home";

/**
 * Q4-C04（UI-V14 第一轮）：数据中心剩余路由前缀（业务对象 / 对象工作台已由
 * v31 / v32 覆盖，故此处不重复登记）。
 */
export const NAV_DATA_CENTER_PATH_PREFIXES: readonly string[] = [
  "/data-domains",
  "/kpi-catalog",
  "/kpi-governance",
  "/local-import",
  "/ontology",
  "/ontology-properties",
  "/discovery-review",
  "/semantic-release",
  "/features",
  "/entity-mapping",
  "/admin/feature-rules",
  "/data-quality",
  "/lineage",
];

/**
 * Q4-C04（UI-V14 第一轮）：应用中心路由前缀（应用目录 / 首页已由 v33 覆盖）。
 * `/procurement` 前缀同时覆盖采购工作区全部子页（V04–V10、V70）。
 */
export const NAV_APP_CENTER_PATH_PREFIXES: readonly string[] = [
  "/admin/ai-applications",
  "/procurement",
  "/agents",
  "/agent-orchestrations",
  "/agent-tasks",
  "/research",
];

/**
 * Q4-C05（UI-V14 第二轮）：智能问答与企业知识路由前缀。
 * `/home` 已由 v33-applications-home 覆盖（不重复登记，避免前缀归属二义）。
 */
export const NAV_CHAT_KNOWLEDGE_PATH_PREFIXES: readonly string[] = [
  "/chat",
  "/documents",
  "/wiki-chat",
  "/admin/wiki-pages",
  "/admin/wiki-categories",
  "/admin/wiki-links",
  "/admin/wiki-graph",
  "/admin/document-relations-review",
  "/retrieval-evals",
  "/admin/wiki-conflicts",
  "/admin/wiki-suggestions",
  "/admin/wiki-coverage",
  "/admin/wiki-import",
  "/contract-clauses",
  "/preview",
];

/**
 * Q4-C06（UI-V14 第三轮）：配置运维、安全与系统管理路由前缀。
 *
 * `/workflow` 前缀同时覆盖 `/workflow/definitions` 与 `/workflow/approvals`；
 * `/admin/*` 仅登记本轮 8 条（其余 admin 路由已在 v34/v35 覆盖）。
 * `/profile`、`/change-password` 为个人设置（`change-password` 存量隐藏，直达核对）。
 */
export const NAV_CONFIG_OPS_SECURITY_PATH_PREFIXES: readonly string[] = [
  "/workflow",
  "/datasource",
  "/dictionaries",
  "/admin/system-config",
  "/models",
  "/embeddings",
  "/admin/tools",
  "/graph",
  "/vectors",
  "/status",
  "/usage",
  "/ops-dashboard",
  "/admin/audit",
  "/admin/organizations",
  "/admin/users",
  "/admin/roles",
  "/admin/menus",
  "/profile",
  "/change-password",
];

/**
 * 共用样式**批次登记表**：批次 id → 该批次的路由前缀清单（前缀匹配）。
 *
 * ⚠️ 这里只登记「归属关系」，**不决定是否启用** —— 启用与否见下面的启用清单。
 */
export const NAV_SAMPLE_SCOPE_BATCHES: Readonly<
  Record<string, readonly string[]>
> = {
  /** V31 样板：业务对象管理列表 + 其对象工作台详情（`/business-objects/:code`）。 */
  "v31-business-objects": [NAV_SAMPLE_PATH_PREFIX],
  /** Q4-C02：对象工作台列表（数据中心「对象工作台」叶）。 */
  "v32-object-workbench": [NAV_OBJECT_WORKBENCH_PATH_PREFIX],
  /** Q4-C03：应用目录 + 默认首页（`/applications`、`/home`）。 */
  "v33-applications-home": [NAV_APPLICATIONS_PATH_PREFIX, NAV_HOME_PATH_PREFIX],
  /** Q4-C04 · UI-V14 第一轮：数据中心与应用中心（剩余路由）。 */
  "v34-data-center-app-center": [
    ...NAV_DATA_CENTER_PATH_PREFIXES,
    ...NAV_APP_CENTER_PATH_PREFIXES,
  ],
  /** Q4-C05 · UI-V14 第二轮：智能问答与企业知识。 */
  "v35-chat-knowledge": [...NAV_CHAT_KNOWLEDGE_PATH_PREFIXES],
  /** Q4-C06 · UI-V14 第三轮：配置运维、安全与系统管理。 */
  "v36-config-ops-security": [...NAV_CONFIG_OPS_SECURITY_PATH_PREFIXES],
};

/**
 * 共用样式的**启用清单**（单点修改处）。
 *
 * 默认只启用**已迁批次**（当前 = `v31-business-objects` + `v32-object-workbench` +
 * `v33-applications-home` + `v34-data-center-app-center` + `v35-chat-knowledge` +
 * `v36-config-ops-security`）
 * ⇒ 未迁移页面**零影响**（旧壳回退成立）。
 * 迁移一个批次 = 在 `NAV_SAMPLE_SCOPE_BATCHES` 登记前缀 + 把批次 id 加进本清单。
 */
export const NAV_SAMPLE_SCOPE_ENABLED_BATCHES: readonly string[] = [
  "v31-business-objects",
  "v32-object-workbench",
  "v33-applications-home",
  "v34-data-center-app-center",
  "v35-chat-knowledge",
  "v36-config-ops-security",
];

/**
 * 当前 pathname 命中哪个已启用批次（未命中返回 null）。
 *
 * @param pathname 当前路由 pathname（不含 query/hash）。
 */
export function resolveNavSampleScopeBatch(
  pathname: string | null | undefined,
): string | null {
  if (!pathname) return null;
  for (const batchId of NAV_SAMPLE_SCOPE_ENABLED_BATCHES) {
    for (const prefix of NAV_SAMPLE_SCOPE_BATCHES[batchId] ?? []) {
      if (pathname === prefix) return batchId;
      if (pathname.startsWith(`${prefix}/`)) return batchId;
    }
  }
  return null;
}

/**
 * 是否是样板路由（= 命中任一**已启用**批次）。
 *
 * @param pathname 当前路由 pathname（不含 query/hash）。
 */
export function isNavSamplePath(pathname: string | null | undefined): boolean {
  return resolveNavSampleScopeBatch(pathname) !== null;
}

/**
 * 样板作用域内的 CSS 变量覆写（键 = CSS 变量名）。
 *
 * 取值逐条来自 `docs/1227/QA_NAV_UI_Harness_V1.3/视觉验收标准.md` 的「桌面样板判定」表：
 * - 通栏 64±2px、无灰缝；
 * - 一级：普通文字 #B8CBE0（选中底 #3267A2 / 白字为全局值，不变）；
 * - 二级：中心标题 18px、分组 16px（叶 14px 为全局值，不变）、叶子选中文字 #2563C5
 *   （选中底 #DCE9FA 为全局值，不变）；
 * - 工作区：标题 20px/600、标题色 #161B22（页标题 / 二级中心标题 / 卡片名同色；
 *   辅助 #64748B 为全局值，不变）；
 * - 卡片：名称 16px 突出；正文 14px、辅助 13px；真实已发布绿 #21966A。
 */
export const NAV_SAMPLE_SCOPE_VARS: Readonly<Record<string, string>> = {
  // 通栏 64±2px
  "--header-height": "64px",
  // 通栏无灰缝（白底贯穿 ⇒ 无分隔线；全局仍是原色，普通路由不受影响）
  "--topbar-divider-color": "transparent",
  // 标题色 #161B22：二级中心标题与卡片名（页标题走 --page-title-color）
  "--nav-panel-title-color": "#161b22",
  "--card-name-color": "#161b22",
  // 一级：普通文字 #B8CBE0
  "--nav-rail-text": "#b8cbe0",
  // 二级：中心标题 18px / 分组 16px
  "--nav-panel-title-font-size": "18px",
  "--nav-group-font-size": "16px",
  // 二级：叶子选中文字 #2563C5
  "--nav-text-active": "#2563c5",
  // 工作区：标题 20px/600、标题色 #161B22
  "--page-title-font-size": "20px",
  "--page-title-color": "#161b22",
  // 卡片：名称 16px 突出；真实已发布绿 #21966A
  "--card-name-font-size": "16px",
  "--nav-published-color": "#21966a",
  // 卡片：正文 14px / 辅助 13px（DEV-09：实测域 13px、编码/描述/责任人 12px）
  "--card-body-font-size": "14px",
  "--card-aux-font-size": "13px",
};

/**
 * 当前是否应启用样板作用域（挂在**外壳根节点**上 ⇒ 变量向下级联到通栏/导航/页面/卡片）。
 *
 * 生效条件：① 当前是样板路由；② 浅色主题（暗色模式不受试验样式影响）。
 */
export function useNavSampleScope(): boolean {
  const location = useLocation();
  const isDark = useThemeStore((state) => state.isDark);
  return !isDark && isNavSamplePath(location.pathname);
}

/** 样板作用域的 inline style（未启用时返回 undefined ⇒ 走全局默认值）。 */
export function navSampleScopeStyle(enabled: boolean): CSSProperties | undefined {
  if (!enabled) return undefined;
  return NAV_SAMPLE_SCOPE_VARS as CSSProperties;
}
