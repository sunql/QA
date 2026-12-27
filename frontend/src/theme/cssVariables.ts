/** 把 ThemeToken + 布局 token 序列化为 CSS 变量，并逐项写入 document.documentElement。
 *
 * 设计要点（设计规范 §6）：
 * - 颜色由 tokens.ts 单一来源生成，ThemedRoot 与 CSS 变量共享。
 * - buildCssVariableMap 是纯函数：同输入同输出。
 * - applyCssVarsToRoot 使用 **逐变量 setProperty**，不再整体覆盖
 *   `document.documentElement.style.cssText` —— 后者会把其他模块设置的内联
 *   样式一并抹掉（例如运行时注入的第三方样式）。
 * - removeCssVarsFromRoot 只移除本模块写入过的变量，幂等且不误删他人属性。
 *
 * 与 antd theme.token 的关系：
 * - antd 内部消费 token 走 React 上下文 + CSS-in-JS；
 * - 本模块产出的 CSS 变量供 ECharts / inline style / 业务自定义组件消费。
 * - 两者使用相同的色源（见 tokens.ts），保持视觉一致。
 */
import type { ThemeToken } from "./tokens";
import { LAYOUT_CSS_VARS } from "./layoutTokens";

/** token 侧变量映射（颜色 + 圆角 + 导航 + 血缘层）。
 *
 * 与布局变量分开导出：`--border-radius` / `--border-radius-lg` 的语义来源是
 * ThemeToken（antd 消费同一字段），必须只在 token 侧声明，避免布局侧同名
 * 变量造成「最后写入者生效」的静默分叉。
 */
export function buildTokenCssVariableMap(token: ThemeToken): Record<string, string> {
  return {
    "--color-primary": token.colorPrimary,
    "--color-primary-hover": token.colorPrimaryHover,
    "--color-accent": token.colorAccent,
    "--color-bg-base": token.colorBgBase,
    "--color-bg-container": token.colorBgContainer,
    "--color-bg-hover": token.colorBgHover,
    "--color-border": token.colorBorder,
    "--color-success": token.colorSuccess,
    "--color-warning": token.colorWarning,
    "--color-error": token.colorError,
    "--color-info": token.colorInfo,
    "--color-text": token.colorText,
    "--color-text-secondary": token.colorTextSecondary,
    "--color-text-tertiary": token.colorTextTertiary,
    // 七中心导航（深蓝一级轨 + 浅蓝灰二级栏）
    "--nav-rail-bg": token.colorNavRailBg,
    "--nav-rail-active-bg": token.colorNavRailActive,
    "--nav-rail-text": token.colorNavRailText,
    "--nav-rail-active-text": token.colorNavRailActiveText,
    "--nav-panel-bg": token.colorNavPanelBg,
    "--nav-text": token.colorNavText,
    "--nav-text-muted": token.colorNavTextMuted,
    "--nav-text-active": token.colorNavTextActive,
    "--nav-active-bg": token.colorNavActiveBg,
    "--nav-hover-bg": token.colorNavHoverBg,
    "--nav-divider": token.colorNavDivider,
    // 形状
    "--border-radius": `${token.borderRadius}px`,
    "--border-radius-lg": `${token.borderRadiusLG}px`,
    // 血缘层级色板（Phase D：ECharts token 化）
    "--color-layer-source-system": token.layers.layerSourceSystem,
    "--color-layer-ods": token.layers.layerOds,
    "--color-layer-dwd": token.layers.layerDwd,
    "--color-layer-dws": token.layers.layerDws,
    "--color-layer-ads": token.layers.layerAds,
    "--color-layer-kpi": token.layers.layerKpi,
    "--color-layer-ai": token.layers.layerAi,
  };
}

/** 完整变量映射：token 侧（含圆角）+ 布局侧（设计规范 §6）。 */
export function buildCssVariableMap(token: ThemeToken): Record<string, string> {
  return {
    ...buildTokenCssVariableMap(token),
    // 布局 token（尺寸/阴影/动画/z-index）。布局侧不得与 token 侧同名，
    // 由 cssVariables.test 的重复所有权守卫钉住。
    ...LAYOUT_CSS_VARS,
  };
}

/** 把 token 序列化为 `:root { ... }` 形式的 CSS 字符串（兼容旧调用方/测试）。 */
export function tokensToCssVars(token: ThemeToken): string {
  const declarations = Object.entries(buildCssVariableMap(token)).map(
    ([name, value]) => `${name}: ${value}`,
  );
  return `:root { ${declarations.join("; ")}; }`;
}

/** 本模块曾写入过的变量名。清理时只动自己拥有的，避免误删其他模块的内联样式。 */
const appliedVariables = new Set<string>();

/** 把 token 生成的 CSS 变量逐项写入 document.documentElement.style。 */
export function applyCssVarsToRoot(token: ThemeToken): void {
  if (typeof document === "undefined") return; // SSR 安全
  const vars = buildCssVariableMap(token);
  for (const [name, value] of Object.entries(vars)) {
    document.documentElement.style.setProperty(name, value);
    appliedVariables.add(name);
  }
}

/** 清除所有由 applyCssVarsToRoot 写入的 CSS 变量。幂等。 */
export function removeCssVarsFromRoot(): void {
  if (typeof document === "undefined") return;
  const style = document.documentElement.style;
  for (const name of appliedVariables) {
    style.removeProperty(name);
  }
  appliedVariables.clear();
}
