/** C01 · 业务对象页新增文案的 i18n 键 + 双语兜底。
 *
 * 约束：`frontend/src/i18n/*.ts` 由控制器独占（本包不得修改）。
 * 因此在控制器补键之前，使用「字典优先、缺失回落本地双语」：
 * - 字典已存在该 key（控制器补键后）⇒ 用字典；
 * - 缺失 ⇒ 按当前语言返回本地兜底（界面不出现裸 key）。
 *
 * 需要控制器补的键（zh-CN / en-US）见下方 `C01_I18N_KEYS`。
 */
import type { Translate } from "./businessObjectLabels";

export type UiLocale = "zh-CN" | "en-US";

export interface UiText {
  key: string;
  zh: string;
  en: string;
}

export const BO_UI_TEXT = {
  colHintStatus: {
    key: "businessObject.colHint.status",
    zh: "发布状态来自权威发布指针：已发布 / 已归档 / 草稿 / 待维护（未知）。",
    en: "Publish status comes from the authoritative release pointer: Published / Archived / Draft / To maintain (unknown).",
  },
  columnsResponsibility: {
    key: "businessObject.columns.responsibility",
    zh: "责任归属",
    en: "Responsibility",
  },
  colHintResponsibility: {
    key: "businessObject.colHint.responsibility",
    zh: "责任部门与责任人各自独立展示（来自头表类维护元数据）；缺哪项哪项显示「待维护」，部门不会被当作责任人。",
    en: "Responsible department and owner are shown independently (from the header class metadata); whichever is missing shows To maintain, and a department is never shown as the owner.",
  },
  groupLabel: {
    key: "businessObject.group.label",
    zh: "分组",
    en: "Group",
  },
  groupNone: {
    key: "businessObject.group.none",
    zh: "不分组",
    en: "No grouping",
  },
  groupType: {
    key: "businessObject.group.type",
    zh: "按对象类型",
    en: "By object type",
  },
  groupDepartment: {
    key: "businessObject.group.department",
    zh: "按责任部门",
    en: "By department",
  },
  groupUser: {
    key: "businessObject.group.user",
    zh: "按责任人",
    en: "By owner",
  },
  groupUnassigned: {
    key: "businessObject.group.unassigned",
    zh: "未维护",
    en: "Unassigned",
  },
} as const satisfies Record<string, UiText>;

/** 控制器需要补入 zh-CN.ts / en-US.ts 的键清单（与 BO_UI_TEXT 同步）。 */
export const C01_I18N_KEYS: ReadonlyArray<UiText> = Object.values(BO_UI_TEXT);

/** 字典优先、缺键回落本地双语（en-US 用英文，其余用中文）。 */
export function renderUiText(
  t: Translate,
  locale: UiLocale | string | undefined,
  text: UiText,
): string {
  const value = t(text.key);
  if (value && value !== text.key) return value;
  return locale === "en-US" ? text.en : text.zh;
}
