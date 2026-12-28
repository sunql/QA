/** 布局 token（Deep Space Blue 设计体系 V1.0 §6）。
 *
 * 数值来自七大中心 UI 设计规范 §2.2（NAV-03 目标值）：
 * 外部留白 16、一级图标轨 88、二级面板 236、双层侧栏 324、全宽顶栏 72、
 * 菜单项 42、分组间距 32、用户区 72；圆角 8 / 12 / 20；
 * 动画 150 / 220 / 300 + 文字延迟 80ms；z-index 100 / 200 / 300。
 *
 * 这些尺寸与明暗主题无关，因此在 layoutTokens 单独维护；cssVariables 模块
 * 会把它们和 ThemeToken 一起写入 :root，供布局组件与 CSS Module 消费。
 */

export interface LayoutTokens {
  layoutGutter: number;
  railWidth: number;
  navPanelWidth: number;
  sidebarWidth: number;
  headerHeight: number;
  menuItemHeight: number;
  menuGroupGap: number;
  userDockHeight: number;
  // 页面内容基准（UI-01）：白色工作区、正文 14、标题 20–24、
  // 内容边距 16–24、间距 12–16。由外壳与 PageHeader 共同消费。
  pageContentPadding: number;
  pageTitleFontSize: number;
  pageBodyFontSize: number;
  pageSectionGap: number;
  pageHeaderGap: number;
  borderRadius: number;
  borderRadiusLG: number;
  radiusSidebar: number;
  radiusMenuItem: number;
  shadowSidebar: string;
  shadowCard: string;
  shadowPopover: string;
  motionFast: number;
  motionNormal: number;
  motionSlow: number;
  motionTextDelay: number;
  motionEasing: string;
  zHeader: number;
  zSidebar: number;
  zNavPopover: number;
}

export const LAYOUT_TOKENS: LayoutTokens = {
  layoutGutter: 16,
  railWidth: 88,
  navPanelWidth: 236,
  sidebarWidth: 324,
  headerHeight: 72,
  menuItemHeight: 42,
  menuGroupGap: 32,
  userDockHeight: 72,
  pageContentPadding: 24,
  pageTitleFontSize: 22,
  pageBodyFontSize: 14,
  pageSectionGap: 16,
  pageHeaderGap: 12,
  borderRadius: 8,
  borderRadiusLG: 12,
  radiusSidebar: 20,
  radiusMenuItem: 8,
  shadowSidebar: "0 8px 32px rgba(15,23,42,.12)",
  shadowCard: "0 2px 8px rgba(15,23,42,.04)",
  shadowPopover: "0 12px 40px rgba(15,23,42,.16)",
  motionFast: 150,
  motionNormal: 220,
  motionSlow: 300,
  motionTextDelay: 80,
  motionEasing: "cubic-bezier(.2,0,0,1)",
  zHeader: 100,
  zSidebar: 200,
  zNavPopover: 300,
};

/** 设计规范 §6 的 CSS 变量名 → 值。数字按语义补 px / ms 单位。 */
export const LAYOUT_CSS_VARS: Record<string, string> = {
  "--layout-gutter": `${LAYOUT_TOKENS.layoutGutter}px`,
  "--rail-width": `${LAYOUT_TOKENS.railWidth}px`,
  "--nav-panel-width": `${LAYOUT_TOKENS.navPanelWidth}px`,
  "--sidebar-width": `${LAYOUT_TOKENS.sidebarWidth}px`,
  "--header-height": `${LAYOUT_TOKENS.headerHeight}px`,
  "--menu-item-height": `${LAYOUT_TOKENS.menuItemHeight}px`,
  "--menu-group-gap": `${LAYOUT_TOKENS.menuGroupGap}px`,
  "--user-dock-height": `${LAYOUT_TOKENS.userDockHeight}px`,
  // 页面内容基准（UI-01）：外壳内容边距 + PageHeader 标题/正文/间距。
  "--page-content-padding": `${LAYOUT_TOKENS.pageContentPadding}px`,
  "--page-title-font-size": `${LAYOUT_TOKENS.pageTitleFontSize}px`,
  "--page-body-font-size": `${LAYOUT_TOKENS.pageBodyFontSize}px`,
  "--page-section-gap": `${LAYOUT_TOKENS.pageSectionGap}px`,
  "--page-header-gap": `${LAYOUT_TOKENS.pageHeaderGap}px`,
  // --border-radius / --border-radius-lg 不在此处声明：它们是 ThemeToken 的
  // 圆角语义（antd 消费同一来源），由 cssVariables 的 token 侧唯一输出。
  "--radius-sidebar": `${LAYOUT_TOKENS.radiusSidebar}px`,
  "--radius-menu-item": `${LAYOUT_TOKENS.radiusMenuItem}px`,
  "--shadow-sidebar": LAYOUT_TOKENS.shadowSidebar,
  "--shadow-card": LAYOUT_TOKENS.shadowCard,
  "--shadow-popover": LAYOUT_TOKENS.shadowPopover,
  "--motion-fast": `${LAYOUT_TOKENS.motionFast}ms`,
  "--motion-normal": `${LAYOUT_TOKENS.motionNormal}ms`,
  "--motion-slow": `${LAYOUT_TOKENS.motionSlow}ms`,
  "--motion-text-delay": `${LAYOUT_TOKENS.motionTextDelay}ms`,
  "--motion-easing": LAYOUT_TOKENS.motionEasing,
  "--z-header": `${LAYOUT_TOKENS.zHeader}`,
  "--z-sidebar": `${LAYOUT_TOKENS.zSidebar}`,
  "--z-nav-popover": `${LAYOUT_TOKENS.zNavPopover}`,
};
