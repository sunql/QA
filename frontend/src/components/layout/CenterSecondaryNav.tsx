/** 236px 二级导航面板（当前中心）：中心名 → 数据视角（仅数据中心）→ 搜索 → 可折叠分组/叶子。 */
import { useEffect, useMemo, useState } from "react";

import { useTranslation } from "../../i18n";
import {
  APP_CENTER_CODE,
  centerEntries,
  filterCenterByPerspective,
  resolveCenterPerspective,
  resolveInitialExpandedGroups,
  WORKSPACE_ENTRY_PRIORITY,
} from "../../navigation/centerNavigationAdapter";
import { APPLICATION_DIRECTORY_LEAF_CODE } from "../../navigation/centerRouteMatcher";
import { translateNavLabel } from "../../navigation/navigationI18n";
import { APPLICATION_DIRECTORY_PATH } from "../applications/applicationDirectoryModel";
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

/** 侧栏固定入口（非授权叶码，不参与收藏；仅作导航快捷方式）。 */
interface PinnedEntry {
  code: string;
  labelKey: string;
  iconCode: string;
  path: string;
  active: boolean;
}

/** 采购协同固定入口键（非菜单授权码，仅供侧栏入口定位）。 */
export const PROCUREMENT_PINNED_ENTRY_CODE = "nav.pinned.procurement";

/** 应用中心固定入口：应用目录（始终）+ 采购协同（存在任一有效采购工作区叶时）。 */
export function buildPinnedEntries(
  center: NavCenter,
  activeLeafCode: string | null,
): PinnedEntry[] {
  if (center.code !== APP_CENTER_CODE) return [];
  const pinned: PinnedEntry[] = [
    {
      code: APPLICATION_DIRECTORY_LEAF_CODE,
      labelKey: "applicationDirectory.title",
      iconCode: "appstore",
      path: APPLICATION_DIRECTORY_PATH,
      active: activeLeafCode === APPLICATION_DIRECTORY_LEAF_CODE,
    },
  ];
  const workspaceEntries = centerEntries(center)
    .filter(
      (entry) =>
        entry.page.placement === "workspace" &&
        WORKSPACE_ENTRY_PRIORITY.includes(entry.page.code),
    )
    .sort(
      (a, b) =>
        WORKSPACE_ENTRY_PRIORITY.indexOf(a.page.code) -
        WORKSPACE_ENTRY_PRIORITY.indexOf(b.page.code),
    );
  if (workspaceEntries.length > 0) {
    pinned.push({
      code: PROCUREMENT_PINNED_ENTRY_CODE,
      labelKey: "nav.group.app.procurement",
      iconCode: "workflow",
      path: workspaceEntries[0].page.path,
      active: workspaceEntries.some((entry) => entry.page.code === activeLeafCode),
    });
  }
  return pinned;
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
  const pinnedEntries = useMemo(
    () => buildPinnedEntries(center, activeLeafCode),
    [center, activeLeafCode],
  );

  const centerLabel = translateNavLabel(t, center.labelKey);
  const isDataCenter = center.code === DATA_CENTER_CODE;
  const availablePerspectives = center.perspectives;
  const activePerspective =
    perspective ?? resolveCenterPerspective(center, null);
  const PerspectiveComponent =
    slots.dataPerspectiveSwitch ?? DataPerspectiveSwitch;

  const isSearching = query.trim().length > 0;
  const searchTerm = query.trim();

  const toggleGroup = (groupCode: string): void => {
    setExpandedCodes((previous) =>
      previous.includes(groupCode)
        ? previous.filter((code) => code !== groupCode)
        : [...previous, groupCode],
    );
  };

  function renderPinnedEntries(entries: PinnedEntry[]): JSX.Element | null {
    if (entries.length === 0) return null;
    return (
      <ul className={layoutStyles.navGroupItems} data-testid="nav-pinned-entries">
        {entries.map((entry) => (
          <NavItem
            key={entry.code}
            item={{
              code: entry.code,
              labelKey: entry.labelKey,
              iconCode: entry.iconCode,
              path: entry.path,
            }}
            isActive={entry.active}
            onNavigate={onNavigate}
          />
        ))}
      </ul>
    );
  }

  function renderSearchResults(): JSX.Element | null {
    const needle = searchTerm.toLowerCase();
    const matchingPinned = pinnedEntries.filter((entry) =>
      translateNavLabel(t, entry.labelKey).toLowerCase().includes(needle),
    );
    const matchingDirect = directPages.filter((page) =>
      matchesQuery(t, page, searchTerm),
    );
    const matchingGroups = groups
      .map(({ group, pages }) => ({
        group,
        pages: pages.filter((page) => matchesQuery(t, page, searchTerm)),
      }))
      .filter((entry) => entry.pages.length > 0);
    if (
      matchingPinned.length === 0 &&
      matchingDirect.length === 0 &&
      matchingGroups.length === 0
    ) {
      return (
        <div className={styles.navEmpty} data-testid="nav-search-empty">
          {t("appLayout.navSearchEmpty")}
        </div>
      );
    }
    return (
      <>
        {renderPinnedEntries(matchingPinned)}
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
    // Q4-C04（契约 §4.2 步骤 6 / NAV-03 §9）：`placement=workspace` 叶只用于
    // 应用卡片、工作区局部导航（`ProcurementWorkspace`）与路由匹配，
    // **永不渲染进二级侧栏**（此前经 applicationWorkspace 插槽重复渲染 ⇒
    // V04–V06 与工作区局部导航重复，见 UI-V14 检查点「局部导航不重复」）。
    return (
      <>
        {renderPinnedEntries(pinnedEntries)}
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
