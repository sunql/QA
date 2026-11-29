/** Ant Design 组件级 token（Deep Space Blue 设计体系 V1.0 §6）。
 *
 * 由 ThemeToken 派生，保持「颜色只有一个来源」：这里只写尺寸/圆角/阴影，
 * 颜色一律引用 token 字段。ThemedRoot 把它传给 ConfigProvider 的
 * `theme.components`，从而在不改业务页面的前提下统一按钮、卡片、表格、
 * 弹窗与深色菜单的视觉规格。
 */
import type { ThemeConfig } from "antd";
import type { ThemeToken } from "./tokens";

type ComponentTokens = NonNullable<ThemeConfig["components"]>;

export function buildComponentTokens(token: ThemeToken): ComponentTokens {
  return {
    Button: {
      controlHeight: 36,
      borderRadius: token.borderRadius,
      primaryShadow: "none",
    },
    Card: {
      borderRadiusLG: token.borderRadiusLG,
      paddingLG: 20,
    },
    Input: {
      controlHeight: 36,
      borderRadius: token.borderRadius,
    },
    Select: {
      controlHeight: 36,
      borderRadius: token.borderRadius,
    },
    Table: {
      headerBg: token.colorBgBase,
      headerColor: token.colorTextSecondary,
      borderColor: token.colorBorder,
      cellPaddingBlock: 12,
      cellPaddingInline: 16,
    },
    Modal: {
      borderRadiusLG: 16,
    },
    Menu: {
      darkItemBg: token.colorNavPanelBg,
      darkSubMenuItemBg: token.colorNavPanelBg,
      darkItemColor: token.colorNavText,
      darkItemSelectedBg: token.colorNavActiveBg,
      darkItemSelectedColor: token.colorNavTextActive,
      darkItemHoverBg: token.colorNavHoverBg,
      itemHeight: 42,
      itemBorderRadius: token.borderRadius,
      itemMarginBlock: 4,
    },
  };
}
