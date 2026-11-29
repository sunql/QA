/** 后端菜单配置 → 导航模型（设计规范 §8）。
 *
 * 排序、过滤、分组全部在这里完成；组件只消费结果，不再各自遍历后端结构。
 * 不做静态兜底：config 为 null / 空时返回空数组，由调用方区分
 * 「加载中」「加载失败」「确实没有授权菜单」。
 */
import type { MenuConfig, MenuItem, MenuSection } from "../types/menuConfig";
import type { ActiveNavigation } from "./navigation.types";
import { findActiveItem, findActiveSection } from "./routeMatcher";

/** 默认展开的一级模块（feat-user-onboarding-ext 2026-09-20）。
 *
 * 登录/刷新后的默认落地页是 /chat（挂在 section.aiAgent 下）⇒ 只展开
 * AI Agent，其他分组保持折叠。用户手动展开的分组**不跨 session 持久化**
 * （导航组件的 expanded 状态仅在本次页面生命周期内有效，mount 时重置）。
 */
export const DEFAULT_OPENED_SECTIONS: readonly string[] = ["section.aiAgent"];

/** 子项与分组按 sortOrder 升序；丢弃没有子项的分组；不修改入参。 */
export function buildNavigation(
  config: MenuConfig | null | undefined,
): MenuSection[] {
  if (!config) return [];
  return [...config.sections]
    .map((section) => ({
      ...section,
      children: [...section.children].sort(
        (a, b) => a.sortOrder - b.sortOrder,
      ),
    }))
    .filter((section) => section.children.length > 0)
    .sort((a, b) => a.sortOrder - b.sortOrder);
}

/** 所有可见叶子项（按分组顺序展开），供路由匹配/页头面包屑使用。 */
export function flattenMenuItems(
  sections: readonly MenuSection[],
): MenuItem[] {
  return sections.flatMap((section) => section.children);
}

/** 路由 → 命中的模块与叶子项；无匹配时均为 null。 */
export function resolveActiveNavigation(
  sections: readonly MenuSection[],
  pathname: string,
): ActiveNavigation {
  const item = findActiveItem(flattenMenuItems(sections), pathname);
  return {
    item,
    section: findActiveSection(sections, item?.code ?? null),
  };
}

/** 导航面板 mount 时的展开集合 = 默认展开 ∪ 当前路由所在模块。 */
export function resolveInitialExpandedSections(
  sections: readonly MenuSection[],
  activeSectionCode: string | null,
): string[] {
  const existingCodes = sections.map((section) => section.code);
  const defaults = existingCodes.filter((code) =>
    DEFAULT_OPENED_SECTIONS.includes(code),
  );
  if (
    activeSectionCode !== null &&
    existingCodes.includes(activeSectionCode) &&
    !defaults.includes(activeSectionCode)
  ) {
    return [...defaults, activeSectionCode];
  }
  return defaults;
}
