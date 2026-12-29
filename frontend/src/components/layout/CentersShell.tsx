/** 七中心外壳：全宽顶栏 72 + 一级轨 88 + 二级栏 236 + 独立滚动工作区。
 *
 * 状态真值：路由匹配（router URL/query/别名/授权）决定 activeCenter /
 * activeGroup / activeLeaf / presentation / 面包屑；视角、展开组、搜索、
 * 浮层/Drawer、焦点为会话 UI 状态，换人重置；最近有权页按身份存偏好并
 * 失效回退。导航动作统一经过未保存确认守卫。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { Alert, Button, Drawer, Modal, Spin } from "antd";

import { useTranslation } from "../../i18n";
import type { ResponsiveLayout } from "../../hooks/useResponsiveLayout";
import {
  centerEntries,
  collectRouteEntries,
  filterCenterByPerspective,
  isSinglePageCenter,
  resolveCenterEntryPath,
  resolveDefaultLandingPath,
  type NormalizedNavigation,
} from "../../navigation/centerNavigationAdapter";
import {
  isPathForCenter,
  resolveCenterRouteMatch,
} from "../../navigation/centerRouteMatcher";
import type { NavigationOutletContext } from "../../navigation/navigationContext";
import {
  getRememberedCenterPath,
  rememberCenterPath,
} from "../../navigation/navigationPreferences";
import { resolvePageLayout } from "../../navigation/pageLayoutConfig";
import {
  readPerspectiveParam,
  resolveCenterPerspectiveParam,
  writePerspectiveParam,
} from "../../navigation/perspectiveSync";
import { hasUnsavedChanges } from "../../navigation/unsavedChangesGuard";
import { useAuthStore } from "../../stores/authStore";
import type { SidebarMode } from "../../stores/layoutStore";
import { LAYOUT_TOKENS } from "../../theme/layoutTokens";
import { navSampleScopeStyle, useNavSampleScope } from "../../theme/navSampleScope";
import type { NavCenter, NavPerspective } from "../../types/menuConfig";
import CenterBreadcrumb from "./CenterBreadcrumb";
import CenterRail from "./CenterRail";
import CenterSecondaryNav from "./CenterSecondaryNav";
import CenterTopBar from "./CenterTopBar";
import MobileCenterNavigation from "./MobileCenterNavigation";
import type { SidebarToggle } from "./TopBar";
import styles from "./centers.module.css";

interface CentersShellProps {
  navigation: NormalizedNavigation;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  favoriteCodes: readonly string[];
  onToggleFavorite: (code: string) => void;
  layout: ResponsiveLayout;
  sidebarMode: SidebarMode;
  setSidebarMode: (mode: SidebarMode) => void;
  outletContext: NavigationOutletContext;
}

function noop(): void {
  // 非交互模式下按钮隐藏，仅满足类型。
}

function resolveDisplayedPerspective(
  center: NavCenter | null,
  search: string,
): NavPerspective | null {
  if (!center || center.perspectives.length === 0) return null;
  // URL ?perspective= 是唯一真值：合法则用；不在该中心 perspectives 内则回落默认。
  return resolveCenterPerspectiveParam(
    search,
    center.perspectives,
    center.defaultPerspective,
  );
}

function leafExistsInPerspective(
  center: NavCenter,
  perspective: NavPerspective | null,
  leafCode: string | null,
): boolean {
  if (!leafCode) return false;
  const filtered = filterCenterByPerspective(center, perspective);
  if (!filtered) return false;
  return centerEntries(filtered).some((entry) => entry.page.code === leafCode);
}

export default function CentersShell({
  navigation,
  loading,
  error,
  onRetry,
  favoriteCodes,
  onToggleFavorite,
  layout,
  setSidebarMode,
  outletContext,
}: CentersShellProps): JSX.Element {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  // 样板作用域（V1.3 UI-V01/UI-V05）：仅样板路由 + 浅色主题下覆写标准值。
  const sampleScope = useNavSampleScope();
  const userId = useAuthStore((state) => state.user?.id ?? null);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const flyoutRef = useRef<HTMLDivElement | null>(null);
  const lastTriggerRef = useRef<HTMLElement | null>(null);
  const shouldFocusRef = useRef(false);
  const previousUserRef = useRef<number | null>(userId);

  const [flyoutCenterCode, setFlyoutCenterCode] = useState<string | null>(null);
  const [flyoutOpen, setFlyoutOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedCenterCode, setSelectedCenterCode] = useState<string | null>(
    null,
  );
  const [pendingPath, setPendingPath] = useState<string | null>(null);

  const centers = navigation.centers;
  const locationKey = location.pathname + location.search;
  const requestedPerspective = readPerspectiveParam(location.search);

  // URL ?perspective= → 各中心首选视角映射（仅当该中心声明了该视角）。
  const perspectiveByCenter = useMemo<Record<string, NavPerspective>>(() => {
    if (!requestedPerspective) return {};
    const map: Record<string, NavPerspective> = {};
    for (const center of centers) {
      if (center.perspectives.includes(requestedPerspective)) {
        map[center.code] = requestedPerspective;
      }
    }
    return map;
  }, [centers, requestedPerspective]);

  const activeMatch = useMemo(
    () =>
      resolveCenterRouteMatch(navigation, locationKey, perspectiveByCenter),
    [navigation, locationKey, perspectiveByCenter],
  );
  const activeCenter = activeMatch.activeCenter;

  // 换人：清空视角/展开/浮层/Drawer/搜索/焦点与待确认动作（偏好按身份隔离）。
  useEffect(() => {
    if (previousUserRef.current === userId) return;
    const hadPreviousUser = previousUserRef.current !== null;
    previousUserRef.current = userId;
    // 换人清空视角偏好：URL ?perspective= 也要清掉（仅保留其它 query）。
    // 首次登录恢复（null → 用户）保留深链视角，不误清。
    if (hadPreviousUser) {
      const clearedSearch = writePerspectiveParam(location.search, null);
      if (clearedSearch !== location.search) {
        navigate(`${location.pathname}${clearedSearch}`, { replace: true });
      }
    }
    setFlyoutCenterCode(null);
    setFlyoutOpen(false);
    setDrawerOpen(false);
    setSelectedCenterCode(null);
    setPendingPath(null);
    const activeElement = document.activeElement;
    if (
      activeElement instanceof HTMLElement &&
      rootRef.current?.contains(activeElement)
    ) {
      activeElement.blur();
    }
  }, [userId, location.pathname, location.search, navigate]);

  useEffect(() => {
    if (activeCenter?.code) setSelectedCenterCode(activeCenter.code);
  }, [activeCenter?.code]);

  useEffect(() => {
    if (layout.mode === "expanded" || layout.mode === "drawer") {
      setFlyoutOpen(false);
    }
    if (layout.mode !== "drawer") setDrawerOpen(false);
  }, [layout.mode]);

  // 记录最近有权页（按身份 + 中心）。
  useEffect(() => {
    if (userId === null || loading || error) return;
    if (location.pathname === "/" || !activeCenter || !activeMatch.entry) {
      return;
    }
    rememberCenterPath(userId, activeCenter.code, locationKey);
  }, [userId, loading, error, locationKey, activeCenter, activeMatch.entry]);

  // 根路径 loading 阶段先落 /home；新导航到达后按授权纠正默认落地。
  const locationState = location.state as { fromRoot?: boolean } | null;
  useEffect(() => {
    if (loading || error) return;
    if (location.pathname !== "/home" || !locationState?.fromRoot) return;
    const entries = collectRouteEntries(navigation);
    const homeEntry = entries.find((entry) => entry.page.code === "item.home");
    const target = homeEntry
      ? homeEntry.page.path
      : resolveDefaultLandingPath(navigation) ?? "/home";
    navigate(target, { replace: true, state: null });
  }, [
    loading,
    error,
    location.pathname,
    location.state,
    locationState,
    navigation,
    navigate,
  ]);

  const navigateWithGuard = useCallback(
    (path: string) => {
      if (!path) return;
      if (hasUnsavedChanges()) {
        setPendingPath(path);
        return;
      }
      navigate(path);
    },
    [navigate],
  );

  const resolveCenterTarget = useCallback(
    (center: NavCenter, perspectiveOverride?: NavPerspective | null) => {
      const perspective =
        perspectiveOverride ?? resolveDisplayedPerspective(center, location.search);
      const remembered = getRememberedCenterPath(userId, center.code);
      const validRemembered =
        remembered &&
        isPathForCenter(navigation, remembered, center.code, perspective)
          ? remembered
          : null;
      return resolveCenterEntryPath(center, perspective, validRemembered);
    },
    [userId, location.search, navigation],
  );

  const closeFlyout = useCallback((restoreFocus: boolean) => {
    setFlyoutOpen(false);
    setFlyoutCenterCode(null);
    if (restoreFocus) lastTriggerRef.current?.focus();
  }, []);

  const openFlyout = useCallback((focusPanel: boolean) => {
    shouldFocusRef.current = focusPanel;
    setFlyoutOpen(true);
  }, []);

  const handleCenterClick = (
    center: NavCenter,
    trigger: HTMLElement,
  ): void => {
    const perspective = resolveDisplayedPerspective(center, location.search);
    setSelectedCenterCode(center.code);
    if (layout.mode === "rail" || layout.mode === "overlay") {
      const target = resolveCenterTarget(center, perspective);
      if (isSinglePageCenter(center, perspective) && target) {
        navigateWithGuard(target);
        closeFlyout(false);
        return;
      }
      lastTriggerRef.current = trigger;
      setFlyoutCenterCode(center.code);
      openFlyout(true);
      return;
    }
    closeFlyout(false);
    if (activeCenter?.code === center.code && activeMatch.entry) return;
    const target = resolveCenterTarget(center, perspective);
    if (target) navigateWithGuard(target);
  };

  const handlePerspectiveChange = (
    center: NavCenter,
    next: NavPerspective,
  ): void => {
    if (!center.perspectives.includes(next)) return;
    // 写/清 URL（保留 tab/draftKey/view/domain/q/status/page 等其它 query）：
    // 非默认视角写入 `?perspective=`；切回该中心默认视角时清掉，避免脏参数。
    const defaultPerspective = resolveCenterPerspectiveParam(
      "",
      center.perspectives,
      center.defaultPerspective,
    );
    const nextSearch = writePerspectiveParam(
      location.search,
      next === defaultPerspective ? null : next,
    );
    const withSearch = (pathname: string): string => `${pathname}${nextSearch}`;
    if (activeCenter?.code !== center.code) {
      navigate(withSearch(location.pathname));
      return;
    }
    if (leafExistsInPerspective(center, next, activeMatch.activeLeafCode)) {
      navigate(withSearch(location.pathname));
      return;
    }
    const remembered = getRememberedCenterPath(userId, center.code);
    const validRemembered =
      remembered && isPathForCenter(navigation, remembered, center.code, next)
        ? remembered
        : null;
    const target = resolveCenterEntryPath(center, next, validRemembered);
    if (!target) return;
    const targetPath = target.split("?")[0];
    navigateWithGuard(withSearch(targetPath));
  };

  const handleFlyoutNavigate = (path: string): void => {
    if (hasUnsavedChanges()) {
      setPendingPath(path);
      return;
    }
    navigate(path);
    closeFlyout(false);
  };

  const handleDrawerNavigate = (path: string): void => {
    if (hasUnsavedChanges()) {
      setPendingPath(path);
      return;
    }
    navigate(path);
    setDrawerOpen(false);
  };

  // 抽屉关闭后若焦点未回到触发位置（rc-dialog 在「键盘打开 + Esc」组合下有竞态），
  // 显式把焦点还给顶栏菜单按钮（UI-04 关闭后焦点检查项）。
  const handleDrawerAfterOpenChange = useCallback((open: boolean) => {
    if (open) return;
    const active = document.activeElement;
    const focusLost =
      active === null ||
      active === document.body ||
      (active instanceof HTMLElement && active.closest(".ant-drawer") !== null);
    if (!focusLost) return;
    rootRef.current
      ?.querySelector<HTMLButtonElement>('[data-testid="center-menu-button"]')
      ?.focus();
  }, []);

  const handleConfirmLeave = (): void => {
    const target = pendingPath;
    setPendingPath(null);
    setFlyoutOpen(false);
    setFlyoutCenterCode(null);
    setDrawerOpen(false);
    if (target) navigate(target);
  };

  const handleBreadcrumbCenterClick = (centerCode: string): void => {
    const center = centers.find((item) => item.code === centerCode);
    if (!center) return;
    const target = resolveCenterTarget(center);
    if (target) navigateWithGuard(target);
  };

  useEffect(() => {
    if (!flyoutOpen) return undefined;
    const handleKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== "Escape") return;
      closeFlyout(true);
    };
    const handlePointerDown = (event: MouseEvent): void => {
      const target = event.target as Node;
      if (flyoutRef.current && !flyoutRef.current.contains(target)) {
        closeFlyout(false);
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    document.addEventListener("mousedown", handlePointerDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("mousedown", handlePointerDown);
    };
  }, [flyoutOpen, closeFlyout]);

  useEffect(() => {
    if (flyoutOpen && shouldFocusRef.current) {
      shouldFocusRef.current = false;
      flyoutRef.current?.focus();
    }
  }, [flyoutOpen]);

  const brandTarget = useMemo(() => {
    const entries = collectRouteEntries(navigation);
    const homeEntry = entries.find((entry) => entry.page.code === "item.home");
    if (homeEntry) return homeEntry.page.path;
    return resolveDefaultLandingPath(navigation);
  }, [navigation]);

  let sidebarToggle: SidebarToggle;
  if (layout.mode === "drawer") {
    sidebarToggle = {
      show: true,
      opened: drawerOpen,
      mode: "drawer",
      onClick: () => setDrawerOpen(true),
    };
  } else if (layout.mode === "overlay") {
    sidebarToggle = { show: false, opened: false, mode: "collapse", onClick: noop };
  } else {
    const isExpanded = layout.mode === "expanded";
    sidebarToggle = {
      show: true,
      opened: isExpanded,
      mode: "collapse",
      onClick: () => setSidebarMode(isExpanded ? "rail" : "expanded"),
    };
  }

  const selectedCenter =
    centers.find((center) => center.code === selectedCenterCode) ??
    centers[0] ??
    null;
  const displayCenter = activeCenter ?? selectedCenter;
  const displayPerspective = resolveDisplayedPerspective(
    displayCenter,
    location.search,
  );
  const flyoutCenter = flyoutOpen
    ? centers.find((center) => center.code === flyoutCenterCode) ??
      activeCenter ??
      centers[0] ??
      null
    : null;
  const flyoutPerspective = resolveDisplayedPerspective(
    flyoutCenter,
    location.search,
  );
  const activeGroupFor = (center: NavCenter | null): string | null =>
    center && activeCenter?.code === center.code
      ? activeMatch.activeGroup?.code ?? null
      : null;

  function renderWorkspaceBody(): JSX.Element {
    if (error) {
      return (
        <Alert
          type="error"
          showIcon
          message={t("appLayout.menuLoadFailed")}
          description={error}
          action={
            <Button size="small" onClick={onRetry}>
              {t("common.retry")}
            </Button>
          }
        />
      );
    }
    if (loading) {
      return (
        <div
          className={styles.centerLoading}
          role="status"
          data-testid="center-loading"
        >
          <Spin size="small" />
          <span>{t("appLayout.loadingNavigation")}</span>
        </div>
      );
    }
    if (centers.length === 0 && navigation.utilities.length === 0) {
      return (
        <div className={styles.centerEmpty} data-testid="center-empty">
          {t("appLayout.menuEmpty")}
        </div>
      );
    }
    return <Outlet context={outletContext} />;
  }

  return (
    <div
      ref={rootRef}
      className={styles.centersShell}
      data-mode={layout.mode}
      style={navSampleScopeStyle(sampleScope)}
    >
      <CenterTopBar
        brandTarget={brandTarget}
        onBrandClick={navigateWithGuard}
        sidebarToggle={sidebarToggle}
        showHomeShortcut={brandTarget !== null}
        onHomeShortcut={() => {
          if (brandTarget) navigateWithGuard(brandTarget);
        }}
        utilities={navigation.utilities}
      />
      <div className={styles.centersBody}>
        {layout.mode !== "drawer" && centers.length > 0 && (
          <CenterRail
            centers={centers}
            activeCenterCode={activeCenter?.code ?? null}
            onCenterClick={handleCenterClick}
          />
        )}
        {layout.mode === "expanded" && centers.length > 0 && displayCenter && (
          <CenterSecondaryNav
            variant="docked"
            center={displayCenter}
            perspective={displayPerspective}
            activeLeafCode={
              activeCenter?.code === displayCenter.code
                ? activeMatch.activeLeafCode
                : null
            }
            activePresentationId={
              activeCenter?.code === displayCenter.code
                ? activeMatch.activePresentationId
                : null
            }
            activeGroupCode={activeGroupFor(displayCenter)}
            favoriteCodes={favoriteCodes}
            onPerspectiveChange={(next) =>
              handlePerspectiveChange(displayCenter, next)
            }
            onToggleFavorite={onToggleFavorite}
            onNavigate={handleFlyoutNavigate}
            resetKey={`${userId ?? "anon"}:${displayPerspective ?? ""}`}
          />
        )}
        {layout.mode !== "expanded" &&
          layout.mode !== "drawer" &&
          flyoutOpen &&
          flyoutCenter && (
            <div
              ref={flyoutRef}
              className={styles.centerFlyout}
              data-testid="center-flyout"
              tabIndex={-1}
              role="dialog"
              aria-modal="false"
              aria-label={t("appLayout.secondaryNav")}
            >
              <CenterSecondaryNav
                variant="flyout"
                center={flyoutCenter}
                perspective={flyoutPerspective}
                activeLeafCode={
                  activeCenter?.code === flyoutCenter.code
                    ? activeMatch.activeLeafCode
                    : null
                }
                activePresentationId={
                  activeCenter?.code === flyoutCenter.code
                    ? activeMatch.activePresentationId
                    : null
                }
                activeGroupCode={activeGroupFor(flyoutCenter)}
                favoriteCodes={favoriteCodes}
                onPerspectiveChange={(next) =>
                  handlePerspectiveChange(flyoutCenter, next)
                }
                onToggleFavorite={onToggleFavorite}
                onNavigate={handleFlyoutNavigate}
                resetKey={`${userId ?? "anon"}:${flyoutCenter.code}:${flyoutPerspective ?? ""}`}
              />
            </div>
          )}
        <main
          className={styles.centerWorkspace}
          data-testid="center-workspace"
          data-page-mode={resolvePageLayout(location.pathname)}
        >
          <div className={styles.workspaceHeader}>
            <CenterBreadcrumb
              segments={activeMatch.breadcrumb}
              onCenterClick={(segment) =>
                handleBreadcrumbCenterClick(segment.code)
              }
            />
          </div>
          <div
            className={styles.workspaceScroll}
            data-testid="center-workspace-scroll"
          >
            {renderWorkspaceBody()}
          </div>
        </main>
      </div>

      {layout.mode === "drawer" && (
        <Drawer
          open={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          afterOpenChange={handleDrawerAfterOpenChange}
          placement="left"
          width={LAYOUT_TOKENS.sidebarWidth}
          styles={{ body: { padding: 0 } }}
        >
          <MobileCenterNavigation
            centers={centers}
            activeCenterCode={activeCenter?.code ?? null}
            activeGroupCode={activeMatch.activeGroup?.code ?? null}
            activeLeafCode={activeMatch.activeLeafCode}
            activePresentationId={activeMatch.activePresentationId}
            activePerspective={activeMatch.perspective}
            favoriteCodes={favoriteCodes}
            onToggleFavorite={onToggleFavorite}
            onNavigate={handleDrawerNavigate}
          />
        </Drawer>
      )}

      <Modal
        open={pendingPath !== null}
        title={t("appLayout.unsavedTitle")}
        okText={t("appLayout.unsavedOk")}
        cancelText={t("appLayout.unsavedCancel")}
        onOk={handleConfirmLeave}
        onCancel={() => setPendingPath(null)}
      >
        <p>{t("appLayout.unsavedContent")}</p>
      </Modal>
    </div>
  );
}
