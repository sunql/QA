/** 七中心二级分组：可折叠分组标题 + 授权叶子项（复用 NavItem 的收藏/高亮）。 */
import { RightOutlined } from "@ant-design/icons";

import { useTranslation } from "../../i18n";
import { translateNavLabel } from "../../navigation/navigationI18n";
import type { NavGroup, NavPage } from "../../types/menuConfig";
import NavItem from "./NavItem";
import layoutStyles from "./layout.module.css";

interface CenterNavGroupProps {
  group: NavGroup;
  pages: readonly NavPage[];
  expanded: boolean;
  activeLeafCode: string | null;
  activePresentationId: string | null;
  favoriteCodes?: readonly string[];
  onToggleFavorite?: (code: string) => void;
  onToggle: (groupCode: string) => void;
  onNavigate: (path: string) => void;
}

function isPageActive(
  page: NavPage,
  activeLeafCode: string | null,
  activePresentationId: string | null,
): boolean {
  if (activePresentationId !== null) {
    return page.presentationId === activePresentationId;
  }
  return activeLeafCode !== null && page.code === activeLeafCode;
}

export default function CenterNavGroup({
  group,
  pages,
  expanded,
  activeLeafCode,
  activePresentationId,
  favoriteCodes = [],
  onToggleFavorite,
  onToggle,
  onNavigate,
}: CenterNavGroupProps): JSX.Element {
  const { t } = useTranslation();
  const groupLabel = translateNavLabel(t, group.labelKey);
  const panelId = `center-nav-group-${group.code}`;
  const containsActive = pages.some((page) =>
    isPageActive(page, activeLeafCode, activePresentationId),
  );

  return (
    <div className={layoutStyles.navGroup}>
      <button
        type="button"
        className={`${layoutStyles.navGroupHeader} ${
          containsActive ? layoutStyles.navGroupHeaderActive : ""
        }`}
        aria-expanded={expanded}
        aria-controls={panelId}
        data-nav-group={group.code}
        onClick={() => onToggle(group.code)}
      >
        <span className={layoutStyles.navGroupLabel} title={groupLabel}>
          {groupLabel}
        </span>
        <RightOutlined
          className={`${layoutStyles.navChevron} ${
            expanded ? layoutStyles.navChevronOpen : ""
          }`}
          aria-hidden="true"
        />
      </button>
      {expanded && (
        <ul id={panelId} className={layoutStyles.navGroupItems}>
          {pages.map((page) => (
            <NavItem
              key={`${page.code}#${page.presentationId}`}
              item={page}
              isActive={isPageActive(page, activeLeafCode, activePresentationId)}
              onNavigate={onNavigate}
              isFavorite={favoriteCodes.includes(page.code)}
              onToggleFavorite={onToggleFavorite}
            />
          ))}
        </ul>
      )}
    </div>
  );
}
