/** 导航层公共类型（设计规范 §5/§8）。
 *
 * 一级模块 = 后端 MenuSection，二级菜单 = section.children。这里只描述
 * 「路由能解析出什么」，不复制后端权限判断：菜单是否可见仍由 fetchMenuConfig
 * 的后端授权结果决定（前端隐藏不是安全控制）。
 */
import type { MenuItem, MenuSection } from "../types/menuConfig";

/** 当前路由命中的一级模块与叶子项；无匹配时两者均为 null（不错误高亮）。 */
export interface ActiveNavigation {
  section: MenuSection | null;
  item: MenuItem | null;
}

/** 二级导航的呈现位置：停靠面板 / 图标轨旁浮层 / 移动端抽屉。 */
export type NavigationVariant = "docked" | "flyout" | "drawer";
