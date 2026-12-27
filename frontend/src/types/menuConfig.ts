export interface MenuItem {
  code: string;
  labelKey: string;
  iconCode: string | null;
  sortOrder: number;
  permissionCode: string | null;
  roles: string[];
  path: string | null;
}

export interface MenuSection extends MenuItem {
  children: MenuItem[];
}

export interface MenuConfig {
  version: string;
  sections: MenuSection[];
}

/** 契约节点类型（NAV-01/04/07 共用语义）。 */
export type MenuNodeKind = "center" | "group" | "page";

/** 菜单管理页扁平行（含不可见项 / parent 信息），镜像后端 MenuRowRead。
 *
 * isSection：path 为空 → 一级类；否则叶子项（授权以叶子 code 为键）。
 * NAV-04 增补可选元信息：kind / legacyRoot / hasGrants / favoriteCount。
 */
export interface MenuRow {
  id: number;
  code: string;
  parentId: number | null;
  parentCode: string | null;
  labelKey: string;
  iconCode: string | null;
  sortOrder: number;
  path: string | null;
  permissionCode: string | null;
  visible: boolean;
  hasChildren: boolean;
  kind?: MenuNodeKind;
  legacyRoot?: boolean;
  hasGrants?: boolean;
  favoriteCount?: number;
}

export interface MenuCreatePayload {
  code: string;
  labelKey: string;
  iconCode?: string | null;
  sortOrder?: number;
  path?: string | null;
  parentCode?: string | null;
  permissionCode?: string | null;
  visible?: boolean;
}

export interface MenuUpdatePayload {
  labelKey?: string;
  iconCode?: string | null;
  sortOrder?: number;
  path?: string | null;
  parentCode?: string | null;
  permissionCode?: string | null;
  visible?: boolean;
}

/** 菜单管理页树形视图节点（feat-menu-tree），镜像后端 MenuConfigTreeNode。
 *
 * 与 MenuRow 的区别：嵌套 children + parentCode（不是 parentId）。
 * path === null 表示 section（一级类），UI 上挂其它节点。
 * 当前 seed 仅 2 层（section→item），但类型上 children 仍递归，支持任意层数。
 */
export interface MenuConfigTreeNode {
  code: string;
  labelKey: string;
  iconCode: string | null;
  sortOrder: number;
  path: string | null;
  permissionCode: string | null;
  visible: boolean;
  parentCode: string | null;
  kind?: MenuNodeKind;
  legacyRoot?: boolean;
  children: MenuConfigTreeNode[];
}

/* ------------------------------------------------------------------ *
 * NAV-01 冻结契约：新用户导航树（GET /api/v1/menu-config/navigation）
 * 与旧两层 MenuConfig 并存；权限真值仍是后端有效叶码 E(user)。
 * ------------------------------------------------------------------ */

export type NavPerspective = "business" | "technical";
export type NavPlacement = "global" | "workspace" | "utility";

/** 定位已存在页签/深链；不是第二套业务路由或权限。 */
export interface NavFocusTarget {
  path: string;
  query?: Record<string, string>;
  allowedQuery?: Record<string, string[]>;
}

export interface NavPresentation {
  id: string;
  perspective: NavPerspective | null;
  canonical: boolean;
  labelKey: string;
  focusTarget?: NavFocusTarget;
}

export interface NavPage {
  code: string;
  kind: "page";
  labelKey: string;
  iconCode: string | null;
  sortOrder: number;
  path: string;
  placement: NavPlacement;
  flag: string | null;
  presentationId: string;
  canonical: boolean;
  aliasOf: string | null;
  focusTarget?: NavFocusTarget;
  presentations: NavPresentation[];
}

export interface NavGroup {
  code: string;
  kind: "group";
  labelKey: string;
  sortOrder: number;
  perspectives: NavPerspective[];
  children: NavPage[];
}

export interface NavCenter {
  code: string;
  kind: "center";
  labelKey: string;
  shortLabelKey: string;
  iconCode: string | null;
  sortOrder: number;
  perspectives: NavPerspective[];
  defaultPerspective: NavPerspective | null;
  children: (NavGroup | NavPage)[];
}

export interface NavWarning {
  code: string;
  reason: string;
}

export interface NavigationConfig {
  version: string;
  configVersion: string;
  centers: NavCenter[];
  utilities: NavPage[];
  warnings: NavWarning[];
}
