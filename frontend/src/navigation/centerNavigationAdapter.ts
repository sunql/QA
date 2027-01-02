/** 七中心导航模型适配（契约 §4/§5/§7）。
 *
 * 排序、空节点剔除、视角过滤、默认入口判定全部在这里完成；组件不各自
 * 遍历/过滤后端结构。全部函数不可变：返回新对象，不修改入参。
 */
import type {
  NavCenter,
  NavGroup,
  NavPage,
  NavPerspective,
  NavigationConfig,
} from "../types/menuConfig";
import { APPLICATION_DIRECTORY_PATH } from "../components/applications/applicationDirectoryModel";
import { isRouteMatch, normalizePath } from "./routeMatcher";

/** 应用中心（`center.app`）代码：点中心固定先落应用目录（`/applications`）。 */
export const APP_CENTER_CODE = "center.app";

export interface NormalizedNavigation extends NavigationConfig {}

export interface CenterLeafEntry {
  page: NavPage;
  /** utility 叶没有所属中心/分组；workspace/global 叶有。 */
  center: NavCenter | null;
  group: NavGroup | null;
  groupPath: NavGroup[];
}

const EMPTY_NAVIGATION: NormalizedNavigation = {
  version: "",
  configVersion: "",
  centers: [],
  utilities: [],
  warnings: [],
};

/** 采购应用工作区默认子功能优先级（契约 §5.3 D3）。 */
export const WORKSPACE_ENTRY_PRIORITY: readonly string[] = [
  "item.procurementCopilot",
  "item.procurementAgents",
  "item.procurementPendingDelivery",
  "item.procurementChase",
  "item.procurementRfq",
  "item.procurementBindings",
  "item.procurementKnowledge",
];

function bySortOrder<T extends { sortOrder: number; code: string }>(
  a: T,
  b: T,
): number {
  return a.sortOrder - b.sortOrder || a.code.localeCompare(b.code);
}

function normalizePage(page: NavPage): NavPage {
  return {
    ...page,
    presentations: Array.isArray(page.presentations)
      ? [...page.presentations]
      : [],
  };
}

function normalizeGroup(group: NavGroup): NavGroup | null {
  const children = [...(group.children ?? [])]
    .filter((child) => child.kind === "page" && Boolean(child.path))
    .map(normalizePage)
    .sort(bySortOrder);
  if (children.length === 0) return null;
  return {
    ...group,
    perspectives: [...(group.perspectives ?? [])],
    children,
  };
}

export function normalizeNavCenter(center: NavCenter): NavCenter | null {
  const children: NavCenter["children"] = [];
  for (const child of center.children ?? []) {
    if (child.kind === "group") {
      const normalized = normalizeGroup(child);
      if (normalized) children.push(normalized);
    } else if (child.kind === "page" && child.path) {
      children.push(normalizePage(child));
    }
  }
  if (children.length === 0) return null;
  children.sort(bySortOrder);
  return {
    ...center,
    perspectives: [...(center.perspectives ?? [])],
    defaultPerspective: center.defaultPerspective ?? null,
    children,
  };
}

export function normalizeNavigation(
  config: NavigationConfig | null | undefined,
): NormalizedNavigation {
  if (!config) return { ...EMPTY_NAVIGATION };
  const centers = [...(config.centers ?? [])]
    .map(normalizeNavCenter)
    .filter((center): center is NavCenter => center !== null)
    .sort(bySortOrder);
  const utilities = [...(config.utilities ?? [])]
    .filter((page) => Boolean(page.path))
    .map(normalizePage)
    .sort(bySortOrder);
  return {
    version: config.version ?? "",
    configVersion: config.configVersion ?? "",
    centers,
    utilities,
    warnings: [...(config.warnings ?? [])],
  };
}

/** 叶子的展示视角是否匹配：无 perspective 的普通叶对两种视角都可用。 */
export function pageMatchesPerspective(
  page: NavPage,
  perspective: NavPerspective | null,
): boolean {
  if (perspective === null) return true;
  const presentations = page.presentations ?? [];
  if (presentations.length === 0) return true;
  return presentations.some(
    (item) => item.perspective === null || item.perspective === perspective,
  );
}

function groupMatchesPerspective(
  group: NavGroup,
  perspective: NavPerspective | null,
): boolean {
  if (perspective === null) return true;
  if (group.perspectives.length === 0) return true;
  return group.perspectives.includes(perspective);
}

/** 按视角裁剪中心（组→叶）；裁剪后为空返回 null（不注册空入口）。 */
export function filterCenterByPerspective(
  center: NavCenter,
  perspective: NavPerspective | null,
): NavCenter | null {
  const children: NavCenter["children"] = [];
  for (const child of center.children) {
    if (child.kind === "page") {
      if (pageMatchesPerspective(child, perspective)) {
        children.push(child);
      }
      continue;
    }
    if (!groupMatchesPerspective(child, perspective)) continue;
    const pages = child.children.filter((page) =>
      pageMatchesPerspective(page, perspective),
    );
    if (pages.length > 0) children.push({ ...child, children: pages });
  }
  if (children.length === 0) return null;
  return { ...center, children };
}

/** 可用视角偏好：合法偏好 → 中心默认视角 → 首个视角 → null。 */
export function resolveCenterPerspective(
  center: NavCenter,
  preferred: NavPerspective | null | undefined,
): NavPerspective | null {
  if (preferred && center.perspectives.includes(preferred)) return preferred;
  if (
    center.defaultPerspective &&
    center.perspectives.includes(center.defaultPerspective)
  ) {
    return center.defaultPerspective;
  }
  return center.perspectives[0] ?? null;
}

/** 展开中心内所有叶子（含 workspace），带分组祖先；按中心排序顺序。 */
export function centerEntries(center: NavCenter): CenterLeafEntry[] {
  const result: CenterLeafEntry[] = [];
  for (const child of center.children) {
    if (child.kind === "page") {
      result.push({ page: child, center, group: null, groupPath: [] });
      continue;
    }
    for (const page of child.children) {
      result.push({
        page,
        center,
        group: child,
        groupPath: [child],
      });
    }
  }
  return result;
}

/** 全导航路由叶子（中心 + utilities）；用于路由匹配真值。 */
export function collectRouteEntries(
  nav: NormalizedNavigation,
): CenterLeafEntry[] {
  const entries: CenterLeafEntry[] = [];
  for (const center of nav.centers) {
    entries.push(...centerEntries(center));
  }
  for (const page of nav.utilities) {
    entries.push({ page, center: null, group: null, groupPath: [] });
  }
  return entries;
}

/** 叶子是否属于指定视角（组视角或 presentation 视角）。 */
export function entryMatchesPerspective(
  entry: CenterLeafEntry,
  perspective: NavPerspective | null,
): boolean {
  if (perspective === null) return true;
  if (entry.group && entry.group.perspectives.length > 0) {
    return entry.group.perspectives.includes(perspective);
  }
  return pageMatchesPerspective(entry.page, perspective);
}

function pagesOfCenter(
  center: NavCenter,
  perspective: NavPerspective | null,
): NavPage[] {
  const filtered = filterCenterByPerspective(center, perspective);
  if (!filtered) return [];
  return centerEntries(filtered).map((entry) => entry.page);
}

function isRememberedAllowed(path: string, pages: NavPage[]): boolean {
  const pathname = normalizePath(path);
  return pages.some((page) => {
    if (page.path && isRouteMatch(pathname, page.path)) return true;
    if (page.focusTarget && normalizePath(page.focusTarget.path) === pathname) {
      return true;
    }
    return false;
  });
}

function chooseDefaultPage(pages: NavPage[]): NavPage | null {
  const globalPages = pages.filter((page) => page.placement === "global");
  if (globalPages.length > 0) return globalPages[0];
  const workspacePages = pages.filter(
    (page) => page.placement === "workspace",
  );
  if (workspacePages.length > 0) {
    const prioritized = [...workspacePages].sort((a, b) => {
      const ai = WORKSPACE_ENTRY_PRIORITY.indexOf(a.code);
      const bi = WORKSPACE_ENTRY_PRIORITY.indexOf(b.code);
      if (ai === -1 && bi === -1) return bySortOrder(a, b);
      if (ai === -1) return 1;
      if (bi === -1) return -1;
      return ai - bi;
    });
    return prioritized[0];
  }
  return pages[0] ?? null;
}

/** 中心入口路径：优先仍有效的记忆路径，否则按默认规则选首个叶子。 */
export function resolveCenterEntryPath(
  center: NavCenter,
  perspective: NavPerspective | null,
  rememberedPath: string | null = null,
): string | null {
  // 应用中心：固定先到应用目录（/applications）——应用目录是中心/工作区的统一入口，
  // 不按「首个全局叶 / 采购 workspace 优先级」落地（用户 2027-01-02 确认口径）。
  if (center.code === APP_CENTER_CODE) {
    return APPLICATION_DIRECTORY_PATH;
  }
  const pages = pagesOfCenter(center, perspective);
  if (rememberedPath && isRememberedAllowed(rememberedPath, pages)) {
    return rememberedPath;
  }
  if (pages.length > 0) return chooseDefaultPage(pages)?.path ?? null;
  // 失效/不可用视角：回落该中心可用视角的默认入口（不沿用原视角记忆路径）。
  const fallbackPerspective = resolveCenterPerspective(center, perspective);
  const fallbackPages = pagesOfCenter(center, fallbackPerspective);
  return chooseDefaultPage(fallbackPages)?.path ?? null;
}

/** 单页中心（只有一个全局/工作区叶）⇒ 一级轨点击直达。 */
export function isSinglePageCenter(
  center: NavCenter,
  perspective: NavPerspective | null,
): boolean {
  return pagesOfCenter(center, perspective).length === 1;
}

function findEntryPage(
  entries: CenterLeafEntry[],
  code: string,
): NavPage | null {
  for (const entry of entries) {
    if (entry.page.code === code) return entry.page;
  }
  return null;
}

function firstGlobalPage(entries: CenterLeafEntry[]): NavPage | null {
  for (const entry of entries) {
    if (entry.page.placement === "global") return entry.page;
  }
  return null;
}

function pickWorkspaceByPriority(entries: CenterLeafEntry[]): NavPage | null {
  const workspace = entries.filter(
    (entry) => entry.page.placement === "workspace",
  );
  for (const code of WORKSPACE_ENTRY_PRIORITY) {
    const found = workspace.find((entry) => entry.page.code === code);
    if (found) return found.page;
  }
  return workspace[0]?.page ?? null;
}

/** 默认落地（契约 §5.3 D1/D2/D3/D9）：home → chat → 首个 global → 采购 workspace → 首个 utility。 */
export function resolveDefaultLandingPath(
  nav: NormalizedNavigation,
): string | null {
  const entries = collectRouteEntries(nav);
  const home = findEntryPage(entries, "item.home");
  if (home) return home.path;
  const chat = findEntryPage(entries, "item.chat");
  if (chat) return chat.path;
  const firstGlobal = firstGlobalPage(entries);
  if (firstGlobal) return firstGlobal.path;
  const workspace = pickWorkspaceByPriority(entries);
  if (workspace) return workspace.path;
  const firstUtility = nav.utilities[0];
  return firstUtility?.path ?? null;
}

/** 初始展开分组：只展开当前叶子所在祖先组（数据视角下校验视角）。 */
export function resolveInitialExpandedGroups(
  center: NavCenter,
  perspective: NavPerspective | null,
  activeGroupCode: string | null,
): string[] {
  if (!activeGroupCode) return [];
  const filtered = filterCenterByPerspective(center, perspective);
  if (!filtered) return [];
  const exists = filtered.children.some(
    (child) => child.kind === "group" && child.code === activeGroupCode,
  );
  return exists ? [activeGroupCode] : [];
}
