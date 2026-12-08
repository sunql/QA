/** 一级模块分组：可折叠的 section 标题 + 授权的子项。 */
import { RightOutlined } from "@ant-design/icons";

import { useTranslation } from "../../i18n";
import type { MenuItem, MenuSection } from "../../types/menuConfig";
import { renderIcon } from "../common/menuIcons";
import NavItem from "./NavItem";
import styles from "./layout.module.css";

interface NavGroupProps {
  section: MenuSection;
  expanded: boolean;
  activeItemCode: string | null;
  favoriteCodes?: readonly string[];
  onToggleFavorite?: (code: string) => void;
  onToggle: (sectionCode: string) => void;
  onNavigate: (path: string) => void;
}

function isItemActive(item: MenuItem, activeItemCode: string | null): boolean {
  return activeItemCode !== null && item.code === activeItemCode;
}

export default function NavGroup({
  section,
  expanded,
  activeItemCode,
  favoriteCodes = [],
  onToggleFavorite,
  onToggle,
  onNavigate,
}: NavGroupProps) {
  const { t } = useTranslation();
  const panelId = `nav-group-${section.code}`;
  const containsActive = section.children.some((child) =>
    isItemActive(child, activeItemCode),
  );

  return (
    <div className={styles.navGroup}>
      <button
        type="button"
        className={`${styles.navGroupHeader} ${
          containsActive ? styles.navGroupHeaderActive : ""
        }`}
        aria-expanded={expanded}
        aria-controls={panelId}
        data-nav-group={section.code}
        onClick={() => onToggle(section.code)}
      >
        {section.iconCode && (
          <span className={styles.navGroupIcon} aria-hidden="true">
            {renderIcon(section.iconCode)}
          </span>
        )}
        <span className={styles.navGroupLabel}>{t(section.labelKey)}</span>
        <RightOutlined
          className={`${styles.navChevron} ${
            expanded ? styles.navChevronOpen : ""
          }`}
          aria-hidden="true"
        />
      </button>
      {expanded && (
        <ul id={panelId} className={styles.navGroupItems}>
          {section.children.map((child) => (
            <NavItem
              key={child.code}
              item={child}
              isActive={isItemActive(child, activeItemCode)}
              onNavigate={onNavigate}
              isFavorite={favoriteCodes.includes(child.code)}
              onToggleFavorite={onToggleFavorite}
            />
          ))}
        </ul>
      )}
    </div>
  );
}
