/** 236px 二级导航面板（当前中心）：中心名 → 数据视角（仅数据中心）→ 搜索 → 可折叠分组/叶子。 */
import { useEffect, useMemo, useState } from "react";

import { useTranslation } from "../../i18n";
import {
  centerEntries,
  filterCenterByPerspective,
  resolveCenterPerspective,
  resolveInitialExpandedGroups,
} from "../../navigation/centerNavigationAdapter";
import { translateNavLabel } from "../../navigation/navigationI18n";
import { useNavigationSlots } from "../../navigation/navigationSlots";
import type { NavigationVariant } from "../../navigation/navigation.types";
import type {
  NavCenter,
  NavGroup,
  NavPage,
  NavPerspective,
} from "../../types/menuConfig";
import DataPerspectiveSwitch from "./DataPerspectiveSwitch";
import CenterNavGroup from "./CenterNavGroup";
import NavItem from "./NavItem";
import layoutStyles from "./layout.module.css";
import styles from "./centers.module.css";

/** 数据视角切换只属于数据中心（契约 §5.3 / UI-04）。 */
const DATA_CENTER_CODE = "center.data";

export interface CenterSecondaryNavProps {
  variant: NavigationVariant;
  center: NavCenter;
  perspective: NavPerspective | null;
  activeLeafCode: string | null;
  activePresentationId: string | null;
  activeGroupCode: string | null;
  favoriteCodes?: readonly string[];
  onPerspectiveChange: (perspective: NavPerspective) => void;
  onToggleFavorite?: (code: string) => void;
  onNavigate: (path: string) => void;
  resetKey?: string;
}

interface VisibleGroup {
  group: NavGroup;
  pages: NavPage[];
}

function buildVisibleGroups(center: NavCenter): {
  directPages: NavPage[];
  groups: VisibleGroup[];
} {
  const directPages: NavPage[] = [];
  const groups: VisibleGroup[] = [];
  for (const child of center.children) {
    if (child.kind === "page") {
      if (child.placement === "global") directPages.push(child);
      continue;
    }
    const pages = child.children.filter((page) => page.placement === "global");
    if (pages.length > 0) groups.push({ group: child, pages });
  }
  return { directPages, groups };
}

function matchesQuery(
  t: (key: string) => string,
  page: NavPage,
  query: string,
): boolean {
  return translateNavLabel(t, page.labelKey)
    .toLowerCase()
    .includes(query.toLowerCase());
}

export default function CenterSecondaryNav({
  variant,
  center,
  perspective,
  activeLeafCode,
  activePresentationId,
  activeGroupCode,
  favoriteCodes = [],
  onPerspectiveChange,
  onToggleFavorite,
  onNavigate,
  resetKey = "",
}: CenterSecondaryNavProps): JSX.Element {
  const { t } = useTranslation();
  const slots = useNavigationSlots();
  const [query, setQuery] = useState("");
  const [expandedCodes, setExpandedCodes] = useState<string[]>(() =>
    resolveInitialExpandedGroups(center, perspective, activeGroupCode),
  );

  const resetIdentity = `${center.code}|${perspective ?? "none"}|${resetKey}`;
  useEffect(() => {
    setExpandedCodes(
      resolveInitialExpandedGroups(center, perspective, activeGroupCode),
    );
    setQuery("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resetIdentity]);

  useEffect(() => {
    if (!activeGroupCode) return;
    setExpandedCodes((previous) =>
      previous.includes(activeGroupCode)
        ? previous
        : [...previous, activeGroupCode],
    );
  }, [activeGroupCode]);

  const filteredCenter = useMemo(
    () =>
      filterCenterByPerspective(center, perspective) ??
      filterCenterByPerspective(center, null) ??
      center,
    [center, perspective],
  );
  const { directPages, groups } = useMemo(
    () => buildVisibleGroups(filteredCenter),
    [filteredCenter],
  );
  const workspacePages = useMemo(
    () =>
      centerEntries(filteredCenter)
        .filter((entry) => entry.page.placement === "workspace")
        .map((entry) => entry.page),
    [filteredCenter],
  );

  const centerLabel = translateNavLabel(t, center.labelKey);
  const isDataCenter = center.code === DATA_CENTER_CODE;
  const availablePerspectives = center.perspectives;
  const activePerspective =
    perspective ?? resolveCenterPerspective(center, null);
  const PerspectiveComponent =
    slots.dataPerspectiveSwitch ?? DataPerspectiveSwitch;
  const WorkspaceComponent = slots.applicationWorkspace;

  const isSearching = query.trim().length > 0;
  const searchTerm = query.trim();

  const toggleGroup = (groupCode: string): void => {
    setExpandedCodes((previous) =>
      previous.includes(groupCode)
        ? previous.filter((code) => code !== groupCode)
        : [...previous, groupCode],
    );
  };

  function renderSearchResults(): JSX.Element | null {
    const matchingDirect = directPages.filter((page) =>
      matchesQuery(t, page, searchTerm),
    );
    const matchingGroups = groups
      .map(({ group, pages }) => ({
        group,
        pages: pages.filter((page) => matchesQuery(t, page, searchTerm)),
      }))
      .filter((entry) => entry.pages.length > 0);
    if (matchingDirect.length === 0 && matchingGroups.length === 0) {
      return (
        <div className={styles.navEmpty} data-testid="nav-search-empty">
          {t("appLayout.navSearchEmpty")}
        </div>
      );
    }
    return (
      <>
        {matchingDirect.length > 0 && (
          <ul className={layoutStyles.navGroupItems}>
            {matchingDirect.map((page) => (
              <NavItem
                key={`${page.code}#${page.presentationId}`}
                item={page}
                isActive={
                  activePresentationId !== null
                    ? page.presentationId === activePresentationId
                    : page.code === activeLeafCode
                }
                onNavigate={onNavigate}
                isFavorite={favoriteCodes.includes(page.code)}
                onToggleFavorite={onToggleFavorite}
              />
            ))}
          </ul>
        )}
        {matchingGroups.map(({ group, pages }) => (
          <CenterNavGroup
            key={group.code}
            group={group}
            pages={pages}
            expanded
            activeLeafCode={activeLeafCode}
            activePresentationId={activePresentationId}
            favoriteCodes={favoriteCodes}
            onToggleFavorite={onToggleFavorite}
            onToggle={toggleGroup}
            onNavigate={onNavigate}
          />
        ))}
      </>
    );
  }

  function renderBrowseList(): JSX.Element {
    const hasVisibleEntries = directPages.length > 0 || groups.length > 0;
    const showWorkspaceSlot =
      workspacePages.length > 0 &&
      (WorkspaceComponent !== undefined || !hasVisibleEntries);
    return (
      <>
        {directPages.length > 0 && (
          <ul className={layoutStyles.navGroupItems}>
            {directPages.map((page) => (
              <NavItem
                key={`${page.code}#${page.presentationId}`}
                item={page}
                isActive={
                  activePresentationId !== null
                    ? page.presentationId === activePresentationId
                    : page.code === activeLeafCode
                }
                onNavigate={onNavigate}
                isFavorite={favoriteCodes.includes(page.code)}
                onToggleFavorite={onToggleFavorite}
              />
            ))}
          </ul>
        )}
        {groups.map(({ group, pages }) => (
          <CenterNavGroup
            key={group.code}
            group={group}
            pages={pages}
            expanded={expandedCodes.includes(group.code)}
            activeLeafCode={activeLeafCode}
            activePresentationId={activePresentationId}
            favoriteCodes={favoriteCodes}
            onToggleFavorite={onToggleFavorite}
            onToggle={toggleGroup}
            onNavigate={onNavigate}
          />
        ))}
        {showWorkspaceSlot &&
          (WorkspaceComponent ? (
            <WorkspaceComponent
              center={center}
              pages={workspacePages}
              onNavigate={onNavigate}
            />
          ) : (
            <div
              className={styles.workspaceSlotPlaceholder}
              data-testid="workspace-slot-placeholder"
            >
              {t("appLayout.workspaceSlotPending")}
            </div>
          ))}
      </>
    );
  }

  return (
    <nav
      className={styles.secondaryNav}
      data-variant={variant}
      data-center={center.code}
      data-testid="center-secondary"
      aria-label={t("appLayout.secondaryNav")}
    >
      <div className={styles.secondaryHeader}>
        <div
          className={styles.secondaryTitle}
          data-testid="center-secondary-title"
          title={centerLabel}
        >
          {centerLabel}
        </div>
        {isDataCenter && availablePerspectives.length > 1 && (
          <PerspectiveComponent
            center={center}
            perspective={activePerspective}
            availablePerspectives={availablePerspectives}
            onChange={onPerspectiveChange}
          />
        )}
      </div>
      <div className={styles.secondarySearch}>
        <input
          type="search"
          className={styles.searchInput}
          data-testid="center-secondary-search"
          value={query}
          aria-label={t("appLayout.navSearchPlaceholder")}
          placeholder={t("appLayout.navSearchPlaceholder")}
          onChange={(event) => setQuery(event.target.value)}
        />
      </div>
      <div className={styles.secondaryScroll}>
        {isSearching ? renderSearchResults() : renderBrowseList()}
      </div>
    </nav>
  );
}
