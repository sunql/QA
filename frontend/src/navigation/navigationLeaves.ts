/** NAV-09 · 新导航树 → C 线应用叶输入转换（纯函数，无 React）。
 *
 * 契约依据（docs/nav/contract.md §4/§5）：
 * - 有效叶码 = E(user)，服务端已按「授权 ∩ 自身及祖先 visible ∩ 功能开关」过滤，
 *   前端**不得**再自行放宽，也不得回落到静态菜单；
 * - 叶的 `placement` 决定它出现在哪里：`global` 进中心二级导航，`workspace` 只进
 *   应用工作区局部导航，`utility` 只进用户工具区（品牌首页 / 修改密码）；
 * - `canonical` / `aliasOf` 是**同一 code 的多个展示投影**，不是多条授权 ⇒ 按 code 去重，
 *   并优先保留 canonical 投影（业务/技术双视角下同一个授权叶只出现一次）。
 *
 * 返回 `undefined` 表示「没有真实新导航」（legacy 模式 / 未加载），调用方应回退到
 * 旧 `/menu-config` 接口，而不是把空数组当成「无授权」。
 */
import type { ApplicationLeafInput } from "../components/applications/applicationDirectoryModel";
import type { NavigationOutletContext } from "./navigationContext";
import type { NavPage, NavigationConfig } from "../types/menuConfig";

/** 可接受的导航形态：服务端原始响应或外壳归一化结果（结构一致）。 */
export type NavigationLeafSource = NavigationConfig | null | undefined;

function collectPages(navigation: NonNullable<NavigationLeafSource>): NavPage[] {
  const pages: NavPage[] = [];
  for (const center of navigation.centers ?? []) {
    for (const child of center.children ?? []) {
      if (child.kind === "page") {
        pages.push(child);
        continue;
      }
      for (const page of child.children ?? []) pages.push(page);
    }
  }
  for (const page of navigation.utilities ?? []) pages.push(page);
  return pages;
}

/** 单个导航叶 → C 线叶输入（字段一一对应，不做推导）。 */
export function navPageToApplicationLeaf(page: NavPage): ApplicationLeafInput {
  return {
    code: page.code,
    path: page.path,
    labelKey: page.labelKey,
    // 新导航里的叶已按「授权 + 可见」过滤，前端不再二次隐藏。
    visible: true,
    placement: page.placement,
    flag: page.flag,
    sortOrder: page.sortOrder,
  };
}

interface LeafCandidate {
  page: NavPage;
  leaf: ApplicationLeafInput;
}

/**
 * 新导航树 → C 线应用叶输入列表。
 *
 * - 按 `code` 去重（同一 code 的业务/技术投影是同一授权），canonical 投影优先；
 * - 保留 `placement`，使 NAV-06 侧「工作区叶」与「入口叶」判定继续成立；
 * - 没有真实导航时返回 `undefined`（区别于「有导航但无授权」的空数组）。
 */
export function toApplicationLeaves(
  navigation: NavigationLeafSource,
): ApplicationLeafInput[] | undefined {
  if (!navigation) return undefined;
  const byCode = new Map<string, LeafCandidate>();
  for (const page of collectPages(navigation)) {
    if (!page.path) continue;
    const existing = byCode.get(page.code);
    if (!existing) {
      byCode.set(page.code, { page, leaf: navPageToApplicationLeaf(page) });
      continue;
    }
    // 同 code 多投影：canonical 优先，保持其余字段来自 canonical 投影。
    if (existing.page.canonical !== true && page.canonical === true) {
      byCode.set(page.code, { page, leaf: navPageToApplicationLeaf(page) });
    }
  }
  return [...byCode.values()]
    .map((candidate) => candidate.leaf)
    .sort(
      (a, b) =>
        (a.sortOrder ?? 0) - (b.sortOrder ?? 0) ||
        String(a.code).localeCompare(String(b.code)),
    );
}

/**
 * 外壳上下文 → 应用叶输入；只有 centers 模式且真实导航已到达时才转换。
 *
 * legacy（404 回退旧壳）必须返回 `undefined`，让 C 线目录/工作区继续走旧
 * `/menu-config` 回退；centers 模式下的空授权返回 `[]`（显式空态，不回落旧菜单）。
 */
export function applicationLeavesForShell(
  context: Pick<NavigationOutletContext, "mode" | "navigation">,
): ApplicationLeafInput[] | undefined {
  if (context.mode !== "centers" || !context.navigation) return undefined;
  return toApplicationLeaves(context.navigation);
}

/** 当前用户在新导航里的全部有效叶码（中心叶 + utility 叶）。 */
export function collectAuthorizedCodes(
  navigation: NavigationLeafSource,
): Set<string> {
  const codes = new Set<string>();
  if (!navigation) return codes;
  for (const page of collectPages(navigation)) codes.add(page.code);
  return codes;
}

/** 新导航里的 utility 叶（如 item.changePassword / item.home）。 */
export function collectUtilityPages(
  navigation: NavigationLeafSource,
): NavPage[] {
  if (!navigation) return [];
  return [...(navigation.utilities ?? [])].sort(
    (a, b) =>
      (a.sortOrder ?? 0) - (b.sortOrder ?? 0) || a.code.localeCompare(b.code),
  );
}
