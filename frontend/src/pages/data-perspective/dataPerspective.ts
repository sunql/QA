/**
 * NAV-05 · 数据中心双视角纯函数（视角解析 / 授权投影 / 路由切换 / 页签合法性）。
 *
 * 约束（docs/nav/contract.md）：
 * - perspective 是展示偏好，**不是授权**；可用视角由服务端导航响应中
 *   `center.data` 已授权叶子的 presentations 推导（投影不单独解锁视角）；
 * - 视角参数放 URL query `perspective=business|technical`，不占用 `view=card|list`；
 * - 深链优先合法目标；双视角首次默认业务；单视角隐藏切换器；
 * - 切换视角保留既有查询参数（view/domain/q/status/page/tab/draftKey 等）；
 *   同一对象在目标视角可见则保留路径（含详情 code），不可见则回到目标视角首个
 *   有权叶子；业务视角下非法本体页签（join/canvas/drafts/metric）清理 tab。
 *
 * 纯函数不依赖 React / 路由，可直接单测。
 */

import type { NavPerspective } from "../../types/menuConfig";

/** 与主契约 `types/menuConfig.ts` 共用同一视角联合类型（单一真值）。 */
export type DataPerspective = NavPerspective;

export const DATA_PERSPECTIVES: readonly DataPerspective[] = ["business", "technical"];
export const DATA_CENTER_CODE = "center.data";

export const ONTOLOGY_TAB_KEYS = [
  "class",
  "property",
  "metric",
  "join",
  "semanticRelation",
  "canvas",
  "drafts",
] as const;
export const BUSINESS_ONTOLOGY_TAB_KEYS = [
  "class",
  "property",
  "semanticRelation",
] as const;

export interface NavFocusTarget {
  path: string;
  query?: Record<string, string>;
  allowedQuery?: Record<string, string[]>;
}

export interface NavPresentation {
  id: string;
  perspective: DataPerspective | null;
  canonical: boolean;
  labelKey: string;
  focusTarget?: NavFocusTarget;
}

export interface NavLeaf {
  code: string;
  kind: "page";
  labelKey: string;
  iconCode?: string | null;
  sortOrder: number;
  path: string;
  placement: "global" | "workspace" | "utility";
  flag?: string | null;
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
  perspectives: DataPerspective[];
  children: NavLeaf[];
}

export interface NavCenter {
  code: string;
  kind: "center";
  labelKey: string;
  shortLabelKey: string;
  iconCode: string | null;
  sortOrder: number;
  perspectives: DataPerspective[];
  defaultPerspective: DataPerspective | null;
  children: (NavGroup | NavLeaf)[];
}

export interface NavigationResponse {
  version: string;
  configVersion: string;
  centers: NavCenter[];
  utilities: NavLeaf[];
  warnings: { code: string; reason: string }[];
}

/** 投影后的单个叶子（已按视角挑选 presentation / focusTarget）。 */
export interface ProjectedLeaf {
  code: string;
  groupCode: string;
  labelKey: string;
  path: string;
  query: Record<string, string>;
  allowedQuery: Record<string, string[]>;
  focusTarget: NavFocusTarget;
  href: string;
  presentationId: string;
  canonical: boolean;
  aliasOf: string | null;
  sortOrder: number;
}

export interface ProjectedGroup {
  code: string;
  labelKey: string;
  leaves: ProjectedLeaf[];
}

export interface PerspectiveResolution {
  perspective: DataPerspective | null;
  fallbackApplied: boolean;
  available: DataPerspective[];
}

export interface PerspectiveSwitchTarget {
  pathname: string;
  search: string;
  href: string;
  redirected: boolean;
  leafPath: string | null;
}

export function isDataPerspective(value: unknown): value is DataPerspective {
  return value === "business" || value === "technical";
}

function normalizePathname(pathname: string): string {
  if (!pathname) return "/";
  const trimmed = pathname.length > 1 && pathname.endsWith("/")
    ? pathname.replace(/\/+$/, "")
    : pathname;
  return trimmed || "/";
}

function presentationMatches(
  leaf: NavLeaf,
  perspective: DataPerspective,
): NavPresentation | null {
  const list = leaf.presentations ?? [];
  return list.find((item) => item.perspective === perspective) ?? null;
}

function leafMatchesPerspective(leaf: NavLeaf, perspective: DataPerspective): boolean {
  if (!leaf.path) return false;
  return presentationMatches(leaf, perspective) !== null;
}

function groupHasLeaves(group: NavGroup, perspective: DataPerspective): boolean {
  const declared = group.perspectives ?? [];
  if (declared.length > 0 && !declared.includes(perspective)) return false;
  return group.children.some((leaf) => leafMatchesPerspective(leaf, perspective));
}

function centerHasLeaves(center: NavCenter, perspective: DataPerspective): boolean {
  return center.children.some((child) =>
    child.kind === "group"
      ? groupHasLeaves(child, perspective)
      : leafMatchesPerspective(child, perspective),
  );
}

/**
 * 当前用户数据中心可用视角：中心声明的视角 ∩ 该视角下存在有效叶子。
 * 投影（canonical=false）不单独解锁视角——必须存在该视角的 presentation。
 */
export function resolveCenterPerspectives(
  navigation: NavigationResponse | null | undefined,
): DataPerspective[] {
  const center = navigation?.centers?.find((item) => item.code === DATA_CENTER_CODE);
  if (!center) return [];
  const declared = (center.perspectives ?? []).filter(isDataPerspective);
  const candidates = declared.length > 0 ? declared : DATA_PERSPECTIVES;
  const result: DataPerspective[] = [];
  for (const perspective of candidates) {
    if (result.includes(perspective)) continue;
    if (centerHasLeaves(center, perspective)) result.push(perspective);
  }
  return result;
}

/** 解析 URL 请求视角：合法深链优先；否则回落合法默认（双视角默认业务）。 */
export function resolveActivePerspective(
  requested: string | null | undefined,
  available: readonly DataPerspective[],
): PerspectiveResolution {
  const list = available.filter(
    (item, index) => isDataPerspective(item) && available.indexOf(item) === index,
  );
  if (list.length === 0) {
    return { perspective: null, fallbackApplied: Boolean(requested), available: list };
  }
  if (isDataPerspective(requested) && list.includes(requested)) {
    return { perspective: requested, fallbackApplied: false, available: list };
  }
  const preferred: DataPerspective = list.includes("business") ? "business" : list[0];
  return {
    perspective: preferred,
    fallbackApplied: Boolean(requested) && requested !== preferred,
    available: list,
  };
}

function buildQueryString(query: Record<string, string>, perspective?: DataPerspective | null): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  if (perspective) params.set("perspective", perspective);
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** 拼接/覆盖 URL 上的 perspective 查询参数（保留其它参数）。 */
export function appendPerspective(
  url: string,
  perspective: DataPerspective | null | undefined,
): string {
  if (!perspective) return url;
  const hashIndex = url.indexOf("#");
  const hash = hashIndex >= 0 ? url.slice(hashIndex) : "";
  const withoutHash = hashIndex >= 0 ? url.slice(0, hashIndex) : url;
  const queryIndex = withoutHash.indexOf("?");
  const pathname = queryIndex >= 0 ? withoutHash.slice(0, queryIndex) : withoutHash;
  const params = new URLSearchParams(queryIndex >= 0 ? withoutHash.slice(queryIndex + 1) : "");
  params.set("perspective", perspective);
  return `${pathname}?${params.toString()}${hash}`;
}

function projectLeaf(
  leaf: NavLeaf,
  perspective: DataPerspective,
  groupCode: string,
): ProjectedLeaf | null {
  const presentation = presentationMatches(leaf, perspective);
  if (!presentation) return null;
  const focusTarget: NavFocusTarget = {
    ...(leaf.focusTarget ?? {}),
    ...(presentation.focusTarget ?? {}),
    path: presentation.focusTarget?.path ?? leaf.focusTarget?.path ?? leaf.path,
  };
  const query: Record<string, string> = {};
  for (const [key, value] of Object.entries(focusTarget.query ?? {})) {
    if (value !== undefined && value !== null && String(value) !== "") {
      query[key] = String(value);
    }
  }
  const allowedQuery = focusTarget.allowedQuery ?? {};
  const baseHref = focusTarget.path + buildQueryString(query);
  const labelKey =
    !leaf.canonical && presentation.labelKey
      ? presentation.labelKey
      : leaf.labelKey || presentation.labelKey;
  return {
    code: leaf.code,
    groupCode,
    labelKey,
    path: focusTarget.path,
    query,
    allowedQuery,
    focusTarget,
    href: baseHref,
    presentationId: leaf.presentationId || presentation.id,
    canonical: leaf.canonical,
    aliasOf: leaf.aliasOf,
    sortOrder: leaf.sortOrder,
  };
}

/** 按视角列授权分组（仅含有 presentation 的叶子；空分组剔除）。 */
export function listDataCenterGroups(
  navigation: NavigationResponse | null | undefined,
  perspective: DataPerspective | null | undefined,
): ProjectedGroup[] {
  if (!navigation || !perspective) return [];
  const center = navigation.centers?.find((item) => item.code === DATA_CENTER_CODE);
  if (!center) return [];
  const groups: ProjectedGroup[] = [];
  for (const child of center.children) {
    if (child.kind === "group") {
      if (!groupHasLeaves(child, perspective)) continue;
      const leaves = child.children
        .filter((leaf) => leafMatchesPerspective(leaf, perspective))
        .map((leaf) => projectLeaf(leaf, perspective, child.code))
        .filter((leaf): leaf is ProjectedLeaf => leaf !== null)
        .sort((a, b) => a.sortOrder - b.sortOrder);
      if (leaves.length === 0) continue;
      groups.push({ code: child.code, labelKey: child.labelKey, leaves });
    } else {
      const leaf = projectLeaf(child, perspective, "");
      if (leaf) {
        groups.push({ code: "", labelKey: "", leaves: [leaf] });
      }
    }
  }
  return groups.sort((a, b) => {
    const aOrder = center.children.find((child) => child.code === a.code)?.sortOrder ?? 0;
    const bOrder = center.children.find((child) => child.code === b.code)?.sortOrder ?? 0;
    return aOrder - bOrder;
  });
}

/** 扁平授权叶子列表（按分组/叶子排序）。 */
export function flattenDataCenterLeaves(
  navigation: NavigationResponse | null | undefined,
  perspective: DataPerspective | null | undefined,
): ProjectedLeaf[] {
  return listDataCenterGroups(navigation, perspective).flatMap((group) => group.leaves);
}

export function firstAllowedLeaf(
  navigation: NavigationResponse | null | undefined,
  perspective: DataPerspective | null | undefined,
): ProjectedLeaf | null {
  return flattenDataCenterLeaves(navigation, perspective)[0] ?? null;
}

export function isCodeAuthorized(
  navigation: NavigationResponse | null | undefined,
  perspective: DataPerspective | null | undefined,
  code: string,
): boolean {
  return flattenDataCenterLeaves(navigation, perspective).some((leaf) => leaf.code === code);
}

export function findProjectedLeaf(
  navigation: NavigationResponse | null | undefined,
  perspective: DataPerspective | null | undefined,
  code: string,
): ProjectedLeaf | null {
  return (
    flattenDataCenterLeaves(navigation, perspective).find((leaf) => leaf.code === code) ??
    null
  );
}

function pathMatches(pathname: string, leafPath: string): boolean {
  const normalizedPath = normalizePathname(pathname);
  const normalizedLeaf = normalizePathname(leafPath);
  if (normalizedLeaf === "/") return true;
  return (
    normalizedPath === normalizedLeaf ||
    normalizedPath.startsWith(`${normalizedLeaf}/`)
  );
}

export function isPathAuthorized(
  navigation: NavigationResponse | null | undefined,
  perspective: DataPerspective | null | undefined,
  pathname: string,
): boolean {
  return flattenDataCenterLeaves(navigation, perspective).some((leaf) =>
    pathMatches(pathname, leaf.path),
  );
}

export function ontologyTabsForPerspective(
  perspective: DataPerspective | null | undefined,
): readonly string[] {
  if (perspective === "business") return BUSINESS_ONTOLOGY_TAB_KEYS;
  return ONTOLOGY_TAB_KEYS;
}

export function resolveOntologyTabParam(
  tabParam: string | null | undefined,
  perspective: DataPerspective | null | undefined,
): string {
  const allowed = ontologyTabsForPerspective(perspective);
  if (tabParam && allowed.includes(tabParam)) return tabParam;
  return "class";
}

export function isPathVisibleInPerspective(
  navigation: NavigationResponse | null | undefined,
  perspective: DataPerspective | null | undefined,
  pathname: string,
  tab?: string | null,
): boolean {
  if (!navigation || !perspective) return false;
  const leaves = flattenDataCenterLeaves(navigation, perspective);
  const matched = leaves.find((leaf) => pathMatches(pathname, leaf.path));
  if (!matched) return false;
  if (
    normalizePathname(pathname) === "/ontology" &&
    tab &&
    !ontologyTabsForPerspective(perspective).includes(tab)
  ) {
    return false;
  }
  return true;
}

function sanitizeSwitchParams(
  params: URLSearchParams,
  target: DataPerspective,
  pathname: string,
): void {
  params.delete("perspective");
  if (normalizePathname(pathname) === "/ontology") {
    const tab = params.get("tab");
    if (tab && !ontologyTabsForPerspective(target).includes(tab)) {
      params.delete("tab");
    }
  }
  params.set("perspective", target);
}

/**
 * 计算切换视角后的目标 URL。
 *
 * - 当前路径在目标视角有授权叶子：保留路径与全部查询参数（清理目标视角非法本体 tab）；
 * - 当前路径不可见：落到目标视角首个有权叶子（只保留该叶子 focusTarget 查询 + perspective）。
 * - navigation 为空（独立挂载测试）：仅切换 perspective 参数，保留其余参数。
 */
export function resolvePerspectiveSwitchTarget(
  navigation: NavigationResponse | null | undefined,
  target: DataPerspective,
  currentPathname: string,
  currentSearch: string,
): PerspectiveSwitchTarget {
  const rawParams = currentSearch.startsWith("?")
    ? currentSearch.slice(1)
    : currentSearch;
  const params = new URLSearchParams(rawParams);
  if (!navigation) {
    sanitizeSwitchParams(params, target, currentPathname);
    const search = params.toString() ? `?${params.toString()}` : "";
    return {
      pathname: currentPathname,
      search,
      href: `${currentPathname}${search}`,
      redirected: false,
      leafPath: null,
    };
  }
  const leaves = flattenDataCenterLeaves(navigation, target);
  const matched = leaves.find((leaf) => pathMatches(currentPathname, leaf.path));
  if (matched) {
    sanitizeSwitchParams(params, target, currentPathname);
    const search = params.toString() ? `?${params.toString()}` : "";
    return {
      pathname: currentPathname,
      search,
      href: `${currentPathname}${search}`,
      redirected: false,
      leafPath: matched.path,
    };
  }
  const first = leaves[0] ?? null;
  const pathname = first?.path ?? currentPathname;
  const targetParams = new URLSearchParams();
  if (first) {
    for (const [key, value] of Object.entries(first.query)) {
      if (value !== undefined && value !== null && String(value) !== "") {
        targetParams.set(key, String(value));
      }
    }
  }
  targetParams.set("perspective", target);
  const search = `?${targetParams.toString()}`;
  return {
    pathname,
    search,
    href: `${pathname}${search}`,
    redirected: true,
    leafPath: first?.path ?? null,
  };
}

/** 给授权叶子补上当前视角参数的 href（供导航/快捷入口使用）。 */
export function leafHrefWithPerspective(
  leaf: ProjectedLeaf,
  perspective: DataPerspective | null | undefined,
): string {
  return appendPerspective(leaf.href, perspective);
}
