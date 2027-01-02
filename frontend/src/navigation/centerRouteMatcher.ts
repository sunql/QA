/** 七中心路由匹配（契约 §7.1，全部 NAV 包共用）。
 *
 * 顺序：归一化 → 注册重定向（最多 1 跳）→ query 页签深链 → 详情/内页映射
 * → 已注册叶路由守卫（无授权不回落父叶）→ 路径边界 + 最长匹配 → 视角投影
 * 选择。未知/未授权/隐藏/开关关闭一律返回空匹配（不高亮）。
 */
import type {
  NavCenter,
  NavGroup,
  NavPage,
  NavPerspective,
  NavigationConfig,
} from "../types/menuConfig";
import {
  collectRouteEntries,
  entryMatchesPerspective,
  normalizeNavigation,
  type CenterLeafEntry,
  type NormalizedNavigation,
} from "./centerNavigationAdapter";
import { KNOWN_LEAF_ROUTES } from "./knownRoutes";
import { isRouteMatch, normalizePath } from "./routeMatcher";
import { APPLICATION_DIRECTORY_PATH } from "../components/applications/applicationDirectoryModel";
import { APP_CENTER_CODE } from "./centerNavigationAdapter";

export interface BreadcrumbSegment {
  kind: "center" | "group" | "leaf";
  code: string;
  labelKey: string;
}

export interface CenterRouteMatch {
  entry: CenterLeafEntry | null;
  activeCenter: NavCenter | null;
  activeGroup: NavGroup | null;
  activeLeaf: NavPage | null;
  activeLeafCode: string | null;
  activePresentationId: string | null;
  perspective: NavPerspective | null;
  breadcrumb: BreadcrumbSegment[];
  matchedPath: string | null;
}

const DATA_QUALITY_PATH = "/data-quality";
const DATA_QUALITY_GENERATE_CODE = "item.dataQualityGenerate";
const DATA_QUALITY_REPORT_CODE = "item.dataQualityReport";
const DATA_QUALITY_DEFAULT_CODE = "item.dataQuality";
const ONTOLOGY_PATH = "/ontology";
const ONTOLOGY_CODE = "item.ontology";
const BUSINESS_PROPERTY_PRESENTATION = "item.ontologyProperties#business-property";
const DOCUMENTS_CODE = "item.documents";

/** 应用目录页（`/applications`）在导航匹配中的虚拟叶码（非菜单授权码，不参与收藏）。 */
export const APPLICATION_DIRECTORY_LEAF_CODE = "center.app.applications";

const REPORT_DETAIL_PATTERN =
  /^\/data-quality\/reports\/(?:new|compare|share\/[^/]+|[^/]+)$/;
const OBJECT_DETAIL_PATTERN = /^\/business-objects\/[^/]+$/;
const WORKBOOK_REVIEW_PATTERN = /^\/documents\/workbook-review\/[^/]+$/;

interface ParsedLocation {
  pathname: string;
  search: URLSearchParams;
}

function parseLocation(location: string): ParsedLocation {
  const withoutHash = location.split("#", 1)[0] ?? "";
  const queryIndex = withoutHash.indexOf("?");
  const rawPathname =
    queryIndex >= 0 ? withoutHash.slice(0, queryIndex) : withoutHash;
  const rawSearch = queryIndex >= 0 ? withoutHash.slice(queryIndex + 1) : "";
  return {
    pathname: normalizePath(rawPathname),
    search: new URLSearchParams(rawSearch),
  };
}

/** 注册重定向（最多 1 跳；循环/未知目标不高亮）。 */
function applyRegisteredRedirect(parsed: ParsedLocation): ParsedLocation {
  if (parsed.pathname === "/") {
    return { pathname: "/home", search: new URLSearchParams() };
  }
  const redirectTab =
    parsed.pathname === "/data-quality/generate"
      ? "generate"
      : parsed.pathname === "/data-quality/reports"
        ? "reports"
        : null;
  if (redirectTab === null) return parsed;
  const nextSearch = new URLSearchParams(parsed.search);
  nextSearch.set("tab", redirectTab);
  return { pathname: DATA_QUALITY_PATH, search: nextSearch };
}

function emptyMatch(matchedPath: string | null): CenterRouteMatch {
  return {
    entry: null,
    activeCenter: null,
    activeGroup: null,
    activeLeaf: null,
    activeLeafCode: null,
    activePresentationId: null,
    perspective: null,
    breadcrumb: [],
    matchedPath,
  };
}

function centerOfEntries(entries: CenterLeafEntry[]): NavCenter | null {
  return entries.find((entry) => entry.center !== null)?.center ?? null;
}

function preferredPerspectiveForCenter(
  center: NavCenter | null,
  preferredByCenter: Readonly<Record<string, NavPerspective>>,
): NavPerspective | null {
  if (!center) return null;
  const preferred = preferredByCenter[center.code];
  if (preferred && center.perspectives.includes(preferred)) return preferred;
  if (center.perspectives.length === 1) return center.perspectives[0];
  if (
    center.defaultPerspective &&
    center.perspectives.includes(center.defaultPerspective)
  ) {
    return center.defaultPerspective;
  }
  return null;
}

function scoreEntry(
  entry: CenterLeafEntry,
  preferred: NavPerspective | null,
  tab: string | null,
): number {
  let score = 0;
  if (preferred && entryMatchesPerspective(entry, preferred)) score += 4;
  const focusTab = entry.page.focusTarget?.query?.tab;
  if (tab && focusTab === tab) score += 2;
  if (entry.page.canonical) score += 1;
  return score;
}

function chooseEntry(
  entries: CenterLeafEntry[],
  preferredByCenter: Readonly<Record<string, NavPerspective>>,
  tab: string | null = null,
): CenterLeafEntry | null {
  if (entries.length === 0) return null;
  if (entries.length === 1) return entries[0];
  const center = centerOfEntries(entries);
  const preferred = preferredPerspectiveForCenter(center, preferredByCenter);
  let best = entries[0];
  let bestScore = scoreEntry(best, preferred, tab);
  for (const candidate of entries.slice(1)) {
    const score = scoreEntry(candidate, preferred, tab);
    if (score > bestScore) {
      best = candidate;
      bestScore = score;
    }
  }
  return best;
}

function entriesByCode(
  entries: CenterLeafEntry[],
  code: string,
): CenterLeafEntry[] {
  return entries.filter((entry) => entry.page.code === code);
}

function entriesByPresentationId(
  entries: CenterLeafEntry[],
  presentationId: string,
): CenterLeafEntry[] {
  return entries.filter(
    (entry) => entry.page.presentationId === presentationId,
  );
}

function knownLeafCodeForPath(pathname: string): string | null {
  let bestPath = "";
  let bestCode: string | null = null;
  for (const [path, code] of Object.entries(KNOWN_LEAF_ROUTES)) {
    if (path.length <= bestPath.length) continue;
    if (isRouteMatch(pathname, path)) {
      bestPath = path;
      bestCode = code;
    }
  }
  return bestCode;
}

function resolveDataQualityQuery(
  entries: CenterLeafEntry[],
  search: URLSearchParams,
  preferredByCenter: Readonly<Record<string, NavPerspective>>,
): CenterLeafEntry | null {
  const tab = search.get("tab");
  const targetCode =
    tab === "generate"
      ? DATA_QUALITY_GENERATE_CODE
      : tab === "reports"
        ? DATA_QUALITY_REPORT_CODE
        : DATA_QUALITY_DEFAULT_CODE;
  return chooseEntry(entriesByCode(entries, targetCode), preferredByCenter, tab);
}

function resolveOntologyQuery(
  entries: CenterLeafEntry[],
  search: URLSearchParams,
  preferredByCenter: Readonly<Record<string, NavPerspective>>,
): CenterLeafEntry | null {
  const tab = search.get("tab");
  const ontologyEntries = entriesByCode(entries, ONTOLOGY_CODE);
  const center = centerOfEntries(
    ontologyEntries.length > 0 ? ontologyEntries : entries,
  );
  const requested = center ? preferredByCenter[center.code] : undefined;
  const preferred =
    requested ?? preferredPerspectiveForCenter(center, preferredByCenter);
  if (tab === "property" && preferred === "business") {
    const projection = entriesByPresentationId(
      entries,
      BUSINESS_PROPERTY_PRESENTATION,
    );
    if (ontologyEntries.length === 0 && projection.length > 0) {
      return chooseEntry(projection, preferredByCenter, tab);
    }
  }
  if (ontologyEntries.length === 0) return null;
  return chooseEntry(ontologyEntries, preferredByCenter, tab);
}

interface ExplicitTarget {
  code: string;
  presentationId?: string;
}

/** 详情/内页映射表（不新增权限叶）。 */
function explicitDetailTarget(pathname: string): ExplicitTarget | null {
  if (pathname === "/preview") return { code: DOCUMENTS_CODE };
  if (REPORT_DETAIL_PATTERN.test(pathname)) {
    return { code: DATA_QUALITY_REPORT_CODE };
  }
  if (pathname === "/data-quality/rules/batch-create") {
    return { code: DATA_QUALITY_DEFAULT_CODE };
  }
  if (OBJECT_DETAIL_PATTERN.test(pathname)) {
    return { code: "item.businessObjects" };
  }
  if (WORKBOOK_REVIEW_PATTERN.test(pathname)) {
    return { code: DOCUMENTS_CODE };
  }
  return null;
}

function matchByExplicitTarget(
  entries: CenterLeafEntry[],
  target: ExplicitTarget,
  preferredByCenter: Readonly<Record<string, NavPerspective>>,
): CenterLeafEntry | null {
  if (target.presentationId) {
    const byId = entriesByPresentationId(entries, target.presentationId);
    if (byId.length > 0) return chooseEntry(byId, preferredByCenter);
  }
  return chooseEntry(entriesByCode(entries, target.code), preferredByCenter);
}

function matchLongestNavPath(
  entries: CenterLeafEntry[],
  pathname: string,
  preferredByCenter: Readonly<Record<string, NavPerspective>>,
): CenterLeafEntry | null {
  let bestPath = "";
  let candidates: CenterLeafEntry[] = [];
  for (const entry of entries) {
    const pagePath = entry.page.path;
    if (!pagePath || !isRouteMatch(pathname, pagePath)) continue;
    const normalized = normalizePath(pagePath);
    if (normalized.length > bestPath.length) {
      bestPath = normalized;
      candidates = [entry];
    } else if (normalized.length === bestPath.length) {
      candidates.push(entry);
    }
  }
  return chooseEntry(candidates, preferredByCenter);
}

interface TargetResolution {
  entries: CenterLeafEntry[];
  tab: string | null;
}

function findTargetEntries(
  nav: NormalizedNavigation,
  parsed: ParsedLocation,
  preferredByCenter: Readonly<Record<string, NavPerspective>>,
): TargetResolution | null {
  const entries = collectRouteEntries(nav);
  if (parsed.pathname === DATA_QUALITY_PATH) {
    return {
      entries: [
        resolveDataQualityQuery(entries, parsed.search, preferredByCenter),
      ].filter((entry): entry is CenterLeafEntry => entry !== null),
      tab: parsed.search.get("tab"),
    };
  }
  if (parsed.pathname === ONTOLOGY_PATH) {
    return {
      entries: [
        resolveOntologyQuery(entries, parsed.search, preferredByCenter),
      ].filter((entry): entry is CenterLeafEntry => entry !== null),
      tab: parsed.search.get("tab"),
    };
  }
  const explicit = explicitDetailTarget(parsed.pathname);
  if (explicit !== null) {
    return {
      entries: [
        matchByExplicitTarget(entries, explicit, preferredByCenter),
      ].filter((entry): entry is CenterLeafEntry => entry !== null),
      tab: null,
    };
  }
  const knownCode = knownLeafCodeForPath(parsed.pathname);
  if (knownCode !== null) {
    return {
      entries: entriesByCode(entries, knownCode),
      tab: null,
    };
  }
  const fallback = matchLongestNavPath(entries, parsed.pathname, preferredByCenter);
  return { entries: fallback ? [fallback] : [], tab: null };
}

function derivePerspective(
  entry: CenterLeafEntry,
  preferredByCenter: Readonly<Record<string, NavPerspective>>,
): NavPerspective | null {
  const center = entry.center;
  const preferred = center ? preferredByCenter[center.code] : undefined;
  const groupPerspective =
    entry.group && entry.group.perspectives.length === 1
      ? entry.group.perspectives[0]
      : null;
  if (groupPerspective) return groupPerspective;
  const page = entry.page;
  const presentation =
    page.presentations.find((item) => item.id === page.presentationId) ??
    page.presentations.find((item) => item.canonical);
  if (presentation?.perspective) return presentation.perspective;
  if (preferred && center?.perspectives.includes(preferred)) return preferred;
  if (center?.perspectives.length === 1) return center.perspectives[0];
  return center?.defaultPerspective ?? center?.perspectives[0] ?? null;
}

function buildBreadcrumb(entry: CenterLeafEntry): BreadcrumbSegment[] {
  const segments: BreadcrumbSegment[] = [];
  if (entry.center) {
    segments.push({
      kind: "center",
      code: entry.center.code,
      labelKey: entry.center.labelKey,
    });
  }
  if (entry.group) {
    segments.push({
      kind: "group",
      code: entry.group.code,
      labelKey: entry.group.labelKey,
    });
  }
  segments.push({
    kind: "leaf",
    code: entry.page.code,
    labelKey: entry.page.labelKey,
  });
  return segments;
}

function toMatch(
  entry: CenterLeafEntry,
  parsed: ParsedLocation,
  preferredByCenter: Readonly<Record<string, NavPerspective>>,
): CenterRouteMatch {
  return {
    entry,
    activeCenter: entry.center,
    activeGroup: entry.group,
    activeLeaf: entry.page,
    activeLeafCode: entry.page.code,
    activePresentationId: entry.page.presentationId,
    perspective: derivePerspective(entry, preferredByCenter),
    breadcrumb: buildBreadcrumb(entry),
    matchedPath: parsed.pathname,
  };
}

/** `/applications` 归属应用中心（center.app）的虚拟叶匹配；无 center.app 授权 ⇒ 空匹配。 */
function applicationDirectoryMatch(
  nav: NormalizedNavigation,
  parsed: ParsedLocation,
): CenterRouteMatch {
  const center = nav.centers.find((item) => item.code === APP_CENTER_CODE) ?? null;
  if (!center) return emptyMatch(parsed.pathname);
  const page: NavPage = {
    code: APPLICATION_DIRECTORY_LEAF_CODE,
    kind: "page",
    labelKey: "applicationDirectory.title",
    iconCode: "appstore",
    sortOrder: 0,
    path: APPLICATION_DIRECTORY_PATH,
    placement: "global",
    flag: null,
    presentationId: `${APPLICATION_DIRECTORY_LEAF_CODE}#applications`,
    canonical: true,
    aliasOf: null,
    presentations: [],
  };
  const entry: CenterLeafEntry = { page, center, group: null, groupPath: [] };
  return toMatch(entry, parsed, {});
}

/** 归一化 location 字符串（例如 "/data-quality?tab=reports" 或 "/preview"）。 */
export function resolveCenterRouteMatch(
  navInput: NormalizedNavigation | NavigationConfig,
  location: string,
  preferredByCenter: Readonly<Record<string, NavPerspective>> = {},
): CenterRouteMatch {
  const nav =
    "centers" in navInput && "utilities" in navInput
      ? (navInput as NormalizedNavigation)
      : normalizeNavigation(navInput as NavigationConfig);
  const parsed = applyRegisteredRedirect(parseLocation(location));
  if (parsed.pathname === "/login") return emptyMatch(parsed.pathname);
  if (parsed.pathname === APPLICATION_DIRECTORY_PATH) {
    return applicationDirectoryMatch(nav, parsed);
  }
  const target = findTargetEntries(nav, parsed, preferredByCenter);
  if (!target || target.entries.length === 0) {
    return emptyMatch(parsed.pathname);
  }
  const entry = chooseEntry(target.entries, preferredByCenter, target.tab);
  return entry ? toMatch(entry, parsed, preferredByCenter) : emptyMatch(parsed.pathname);
}

/** 记忆路径是否仍属于指定中心/视角（失效回退用）。 */
export function isPathForCenter(
  nav: NormalizedNavigation,
  location: string,
  centerCode: string,
  perspective: NavPerspective | null,
): boolean {
  const preferred: Record<string, NavPerspective> = perspective
    ? { [centerCode]: perspective }
    : {};
  const match = resolveCenterRouteMatch(nav, location, preferred);
  if (!match.entry || match.activeCenter?.code !== centerCode) return false;
  if (perspective && !entryMatchesPerspective(match.entry, perspective)) {
    return false;
  }
  return true;
}
