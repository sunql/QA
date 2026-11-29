/** 路由 ↔ 菜单路径匹配（设计规范 §8）。
 *
 * 两条硬规则：
 * 1. **路径边界**：`/workflow` 只能匹配 `/workflow` 与 `/workflow/xxx`，
 *    不能命中 `/workflows`（否则相邻路由会串高亮）。
 * 2. **最长路径优先**：`/workflow` 是 `/workflow/definitions` 的前缀 ⇒
 *    必须选更长的 menu path，否则用户在看「工作流定义」时菜单会停在
 *    「工作流实例」上。
 *
 * 没有任何 menu path 命中时返回 null —— **不再回落到第一个菜单项**，
 * 避免未知路由把高亮错误地挂在无关页面上。
 */
import type { MenuItem } from "../types/menuConfig";
import type { MenuSection } from "../types/menuConfig";

/** 去掉 query/hash 与末尾斜杠；空路径归一为 "/"。 */
export function normalizePath(path: string): string {
  const withoutQuery = path.split(/[?#]/, 1)[0] ?? "";
  const trimmed = withoutQuery.replace(/\/+$/, "");
  return trimmed === "" ? "/" : trimmed;
}

/** 当前路径是否命中某个菜单项路径（精确相等或以 `target/` 为前缀）。 */
export function isRouteMatch(pathname: string, menuPath: string): boolean {
  const current = normalizePath(pathname);
  const target = normalizePath(menuPath);
  if (current === target) return true;
  return target !== "/" && current.startsWith(`${target}/`);
}

/** 在叶子项集合中找最长命中的菜单项；无命中返回 null。 */
export function findActiveItem(
  items: readonly MenuItem[],
  pathname: string,
): MenuItem | null {
  const matches = items.filter(
    (item) => item.path !== null && isRouteMatch(pathname, item.path),
  );
  if (matches.length === 0) return null;
  return matches.reduce((longest, candidate) => {
    const candidateLength = normalizePath(candidate.path ?? "").length;
    const longestLength = normalizePath(longest.path ?? "").length;
    return candidateLength > longestLength ? candidate : longest;
  });
}

/** 找到包含指定叶子项 code 的一级模块。 */
export function findActiveSection(
  sections: readonly MenuSection[],
  itemCode: string | null,
): MenuSection | null {
  if (itemCode === null) return null;
  return (
    sections.find((section) =>
      section.children.some((child) => child.code === itemCode),
    ) ?? null
  );
}
