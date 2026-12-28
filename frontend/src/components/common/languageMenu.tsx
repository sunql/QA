/** 语言菜单项（#353 窄屏「更多」与 UI-04 宽屏个人菜单共用）。
 *
 * 不用 antd Select：下拉内嵌 rc-virtual-list 时选项高度为 0，触摸场景无法切换，
 * 故语言项统一为无二级弹层的菜单项，直接驱动同一 i18n 实例。
 */
import { CheckOutlined } from "@ant-design/icons";
import type { MenuProps } from "antd";

export const SUPPORTED_LANGUAGES = [
  { value: "zh-CN", label: "中文" },
  { value: "en-US", label: "EN" },
] as const;

interface BuildLanguageMenuItemsOptions {
  /** 当前语言（useTranslation 的 locale）。 */
  locale: string;
  onLanguageChange: (value: string) => void;
  keyPrefix?: string;
  /** 未选中项图标占位类名（窄屏「更多」沿用 #353 的 CSS 类）。 */
  spacerClassName?: string;
}

/** 生成语言选择菜单项（每项带当前选中勾或等宽占位，保持左对齐）。 */
export function buildLanguageMenuItems({
  locale,
  onLanguageChange,
  keyPrefix = "lang",
  spacerClassName,
}: BuildLanguageMenuItemsOptions): NonNullable<MenuProps["items"]> {
  return SUPPORTED_LANGUAGES.map((language) => ({
    key: `${keyPrefix}-${language.value}`,
    label: language.label,
    icon:
      locale === language.value ? (
        <CheckOutlined />
      ) : spacerClassName ? (
        <span className={spacerClassName} />
      ) : (
        <span style={{ display: "inline-block", width: 14 }} />
      ),
    onClick: () => onLanguageChange(language.value),
  }));
}
