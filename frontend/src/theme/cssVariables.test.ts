/** cssVariables 单元测试（Deep Space Blue 主题）。
 *
 * 覆盖：
 * - buildCssVariableMap / tokensToCssVars：把 token 转换为 CSS 变量
 * - applyCssVarsToRoot：逐项写入 document.documentElement.style（不整体覆盖）
 * - removeCssVarsFromRoot：只清除本模块拥有的变量
 */
import { describe, it, expect, beforeEach } from "vitest";
import {
  buildCssVariableMap,
  buildTokenCssVariableMap,
  tokensToCssVars,
  applyCssVarsToRoot,
  removeCssVarsFromRoot,
} from "./cssVariables";
import { LIGHT_TOKEN, type ThemeToken } from "./tokens";
import { LAYOUT_CSS_VARS } from "./layoutTokens";

const TEST_TOKEN: ThemeToken = { ...LIGHT_TOKEN };

describe("tokensToCssVars", () => {
  it("生成包含所有 token 的 CSS 变量声明", () => {
    const css = tokensToCssVars(TEST_TOKEN);
    expect(css).toContain("--color-primary: #316bba");
    expect(css).toContain("--color-primary-hover: #2a5da3");
    expect(css).toContain("--color-accent: #0ea5e9");
    expect(css).toContain("--color-bg-base: #f5f7fc");
    expect(css).toContain("--color-bg-container: #ffffff");
    expect(css).toContain("--color-bg-hover: #f1f5f9");
    expect(css).toContain("--color-border: #e2e8f0");
    expect(css).toContain("--color-success: #059669");
    expect(css).toContain("--color-warning: #d97706");
    expect(css).toContain("--color-error: #dc2626");
    expect(css).toContain("--color-info: #0284c7");
    expect(css).toContain("--color-text: #0f172a");
    expect(css).toContain("--color-text-secondary: #475569");
    expect(css).toContain("--color-text-tertiary: #64748b");
    expect(css).toContain("--border-radius: 8px");
    expect(css).toContain("--border-radius-lg: 12px");
    // 深空蓝导航
    expect(css).toContain("--nav-rail-bg: #172c48");
    expect(css).toContain("--nav-rail-active-bg: #3267a2");
    expect(css).toContain("--nav-rail-text: #b9c9dd");
    expect(css).toContain("--nav-panel-bg: #f4f8fc");
    expect(css).toContain("--nav-active-bg: #dce9fa");
    expect(css).toContain("--nav-text: #526780");
    expect(css).toContain("--nav-text-active: #215ba4");
    // Phase D：血缘层级色板
    expect(css).toContain("--color-layer-source-system: #1677ff");
    expect(css).toContain("--color-layer-ods: #13c2c2");
    expect(css).toContain("--color-layer-dwd: #52c41a");
    expect(css).toContain("--color-layer-dws: #722ed1");
    expect(css).toContain("--color-layer-ads: #fa8c16");
    expect(css).toContain("--color-layer-kpi: #f5222d");
    expect(css).toContain("--color-layer-ai: #eb2f96");
    // 布局 token（设计规范 §6）
    expect(css).toContain("--rail-width: 88px");
    expect(css).toContain("--nav-panel-width: 236px");
    expect(css).toContain("--sidebar-width: 324px");
    expect(css).toContain("--header-height: 72px");
    expect(css).toContain("--layout-gutter: 16px");
    expect(css).toContain("--page-content-padding: 24px");
    expect(css).toContain("--page-title-font-size: 22px");
    expect(css).toContain("--page-body-font-size: 14px");
    expect(css).toContain("--page-section-gap: 16px");
    expect(css).toContain("--page-header-gap: 12px");
    expect(css).toContain("--motion-normal: 220ms");
    expect(css).toContain("--z-nav-popover: 300");
  });

  it("生成的 CSS 字符串包裹在 :root 选择器内", () => {
    const css = tokensToCssVars(TEST_TOKEN);
    expect(css).toContain(":root");
    expect(css.trim().startsWith(":root")).toBe(true);
    expect(css.trim().endsWith("}")).toBe(true);
  });

  it("返回纯函数结果（同输入同输出，不修改入参）", () => {
    const a = tokensToCssVars(TEST_TOKEN);
    const b = tokensToCssVars(TEST_TOKEN);
    // 字符串原始值按值比较 —— 钉住的是「纯函数：同输入必得同输出」，不是缓存/引用稳定
    expect(a).toBe(b);
  });
});

describe("buildCssVariableMap", () => {
  it("返回变量名到值的映射（不含 :root 包装）", () => {
    const vars = buildCssVariableMap(TEST_TOKEN);
    expect(vars["--color-primary"]).toBe("#316bba");
    expect(vars["--color-bg-base"]).toBe("#f5f7fc");
    expect(vars["--rail-width"]).toBe("88px");
    expect(Object.keys(vars)).not.toContain(":root");
  });

  it("布局变量不与 token 变量重复拥有同名变量（圆角单一来源）", () => {
    const tokenVars = buildTokenCssVariableMap(TEST_TOKEN);
    // 圆角由 ThemeToken（antd 同一来源）唯一输出
    expect(tokenVars["--border-radius"]).toBe("8px");
    expect(tokenVars["--border-radius-lg"]).toBe("12px");
    // 守卫：未来给 LAYOUT_CSS_VARS 加同名键会在此处失败，避免静默 last-wins
    const duplicates = Object.keys(LAYOUT_CSS_VARS).filter((name) => name in tokenVars);
    expect(duplicates).toEqual([]);
  });
});

describe("applyCssVarsToRoot", () => {
  beforeEach(() => {
    document.documentElement.style.cssText = "";
  });

  it("把生成的 CSS 逐项写入 document.documentElement.style", () => {
    applyCssVarsToRoot(TEST_TOKEN);
    const inline = document.documentElement.style.cssText;
    expect(inline).toContain("--color-primary");
    expect(inline).toContain("#316bba");
    expect(inline).toContain("--color-bg-base");
    expect(inline).toContain("--rail-width");
  });

  it("二次调用会覆盖前一次的主题变量（不留残留）", () => {
    applyCssVarsToRoot(TEST_TOKEN);
    applyCssVarsToRoot({ ...TEST_TOKEN, colorPrimary: "#000000" });
    const root = document.documentElement.style;
    expect(root.getPropertyValue("--color-primary")).toBe("#000000");
    // 旧主色不再出现在 --color-primary 变量声明中（通过正则匹配该变量名）
    expect(root.cssText).not.toMatch(/--color-primary:\s*#316bba/);
  });

  it("不覆盖 documentElement 上其他模块设置的内联样式", () => {
    const root = document.documentElement.style;
    root.setProperty("--third-party-token", "keep-me");
    root.setProperty("padding-left", "12px");

    applyCssVarsToRoot(TEST_TOKEN);

    expect(root.getPropertyValue("--third-party-token")).toBe("keep-me");
    expect(root.getPropertyValue("padding-left")).toBe("12px");
    expect(root.getPropertyValue("--color-primary")).toBe("#316bba");
  });
});

describe("removeCssVarsFromRoot", () => {
  beforeEach(() => {
    document.documentElement.style.cssText = "";
  });

  it("清除所有由 applyCssVarsToRoot 写入的 CSS 变量", () => {
    applyCssVarsToRoot(TEST_TOKEN);
    expect(document.documentElement.style.cssText).toContain("--color-primary");
    removeCssVarsFromRoot();
    expect(document.documentElement.style.cssText).not.toContain("--color-primary");
    expect(document.documentElement.style.cssText).not.toContain("--color-bg-base");
    expect(document.documentElement.style.cssText).not.toContain("--rail-width");
  });

  it("只移除自己拥有的变量，保留其他内联样式", () => {
    const root = document.documentElement.style;
    root.setProperty("--third-party-token", "keep-me");
    applyCssVarsToRoot(TEST_TOKEN);

    removeCssVarsFromRoot();

    expect(root.getPropertyValue("--third-party-token")).toBe("keep-me");
    expect(root.getPropertyValue("--color-primary")).toBe("");
  });

  it("对空 style 调用也不抛错（幂等）", () => {
    expect(() => removeCssVarsFromRoot()).not.toThrow();
  });
});
