/**
 * 对象工作台的**左侧分组导航**（目录 + 同域对象 / 相关对象）。
 *
 * 为什么要抽出来：导航本身有 100 多行 JSX，与数据加载无关 ⇒ 放在页面文件里
 * 只会把文件撑大（页面文件已逼近 800 行红线）。
 */

import { Tag } from "antd";
import type { WorkbenchSibling } from "../../types/objectWorkbench";
import type { Translate } from "./objectWorkbenchLabels";
import { EXTRA_WORKBENCH_SECTIONS } from "./objectWorkbenchSections";

export interface WorkbenchNavProps {
  t: Translate;
  /** 固定分区键（与页面 SECTION_KEYS 同序）。 */
  sections: readonly string[];
  /** 当前选中的分区。 */
  section: string;
  enabledExtraKeys: string[];
  sectionTitle: (key: string) => string;
  onSelectSection: (key: string) => void;
  sameDomainSiblings: WorkbenchSibling[];
  relatedSiblings: WorkbenchSibling[];
  onNavigate?: (code: string) => void;
}

const SECTION_BUTTON_STYLE = {
  textAlign: "left",
  padding: "6px 10px",
  cursor: "pointer",
  borderRadius: 6,
  border: "1px solid",
  color: "inherit",
} as const;

const GROUP_LABEL_STYLE = {
  marginTop: 12,
  fontSize: 12,
  opacity: 0.7,
  paddingLeft: 10,
} as const;

const SIBLING_BUTTON_STYLE = {
  textAlign: "left",
  padding: "4px 10px",
  background: "none",
  border: "none",
  color: "inherit",
  textDecoration: "underline",
} as const;

/** 工作台左侧目录。 */
export default function WorkbenchNav({
  t,
  sections,
  section,
  enabledExtraKeys,
  sectionTitle,
  onSelectSection,
  sameDomainSiblings,
  relatedSiblings,
  onNavigate,
}: WorkbenchNavProps): JSX.Element {
  const navButtonStyle = (active: boolean) => ({
    ...SECTION_BUTTON_STYLE,
    borderColor: active ? "var(--ant-color-primary, #1677ff)" : "transparent",
    background: active
      ? "var(--ant-color-primary-bg, #e6f4ff)"
      : "transparent",
  });

  const renderSibling = (sibling: WorkbenchSibling) => (
    <button
      key={sibling.code}
      type="button"
      onClick={() => onNavigate?.(sibling.code)}
      style={{
        ...SIBLING_BUTTON_STYLE,
        cursor: onNavigate ? "pointer" : "default",
      }}
    >
      {sibling.name}
      {sibling.relation === "RELATED" ? (
        <Tag style={{ marginInlineStart: 4 }}>{t("objectWorkbench.nav.related")}</Tag>
      ) : null}
    </button>
  );

  return (
    <nav
      aria-label={t("objectWorkbench.nav.label")}
      style={{ flex: "0 0 200px", display: "flex", flexDirection: "column", gap: 4 }}
    >
      {sections.map((key) => (
        <button
          key={key}
          type="button"
          aria-current={section === key}
          onClick={() => onSelectSection(key)}
          style={navButtonStyle(section === key)}
        >
          {sectionTitle(key)}
        </button>
      ))}
      {EXTRA_WORKBENCH_SECTIONS.filter((entry) =>
        enabledExtraKeys.includes(entry.key),
      ).map((entry) => (
        <button
          key={entry.key}
          type="button"
          aria-current={section === entry.key}
          onClick={() => onSelectSection(entry.key)}
          style={navButtonStyle(section === entry.key)}
        >
          {t(entry.labelKey)}
        </button>
      ))}
      {/* 同域对象 / 相关对象**分区**展示（此前混在一个列表里 ⇒ 视觉上
          「对象重合在一起」，且分不清哪个是同域、哪个是相关）。 */}
      <div style={GROUP_LABEL_STYLE}>{t("objectWorkbench.nav.sameDomain")}</div>
      {sameDomainSiblings.map(renderSibling)}
      <div style={GROUP_LABEL_STYLE}>{t("objectWorkbench.nav.related")}</div>
      {relatedSiblings.map(renderSibling)}
    </nav>
  );
}
