/** UI-V07 工具条新增文案（i18n 键 + 兜底文案）。
 *
 * ⚠️ 为什么不直接写死中文：A 线独占 `src/i18n/*.ts`，本包不能改翻译文件。
 *    字典补齐前 `t(key)` 会返回 key 本身（界面出现裸 `businessObject.newMenu`），
 *    所以这里内置**双语兜底**：字典缺键时按当前语言回落，控制器补键后自动走字典。
 *
 * ⚠️ 为什么用 `i18n.exists` 判存在再取值：直接 `t(key)` 命中缺键会触发
 *    `i18n.ts` 的 `missingKeyHandler`（每次渲染都 console.warn 一次）⇒
 *    字典补齐前开发控制台会被刷屏。先判存在 ⇒ 缺键走兜底且不打警告。
 */

import { useCallback } from "react";

import { useTranslation } from "../../i18n";
import i18nInstance from "../../i18n/i18n";

interface ToolbarTextEntry {
  /** i18n 键（控制器补进 zh-CN / en-US 字典后即生效）。 */
  key: string;
  /** 字典缺键时的中文兜底。 */
  zh: string;
  /** 字典缺键时的英文兜底。 */
  en: string;
}

const TOOLBAR_TEXTS = {
  /** 「新建」下拉触发按钮（新建业务对象 + 建模向导合并进一个入口）。 */
  newMenu: {
    key: "businessObject.newMenu",
    zh: "新建",
    en: "Create",
  },
  /** 窄屏「筛选面板」入口按钮与抽屉标题。 */
  filterPanel: {
    key: "businessObject.filters.openPanel",
    zh: "筛选",
    en: "Filters",
  },
} as const satisfies Record<string, ToolbarTextEntry>;

export type ToolbarTextName = keyof typeof TOOLBAR_TEXTS;

/** 取工具条文案：字典有值用字典值，缺键用双语兜底（避免界面出现裸 key）。 */
export function useToolbarText(): (name: ToolbarTextName) => string {
  const { t, locale } = useTranslation();
  return useCallback(
    (name: ToolbarTextName): string => {
      const entry = TOOLBAR_TEXTS[name];
      // `exists` 按当前语言解析资源，**不触发** missingKeyHandler ⇒ 缺键不刷控制台
      if (i18nInstance.exists(entry.key)) return t(entry.key);
      return locale === "en-US" ? entry.en : entry.zh;
    },
    [t, locale],
  );
}
