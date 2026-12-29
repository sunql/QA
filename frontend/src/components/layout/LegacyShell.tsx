/** 旧壳布局（ENABLE_NAV_CENTERS=false 或后端 404 回退时渲染）。
 *
 * 视为 NAV-03 之前的既有行为快照：AppShell + FloatingSidebar + TopBar +
 * MobileNavigation Drawer + 既有 DEFAULT_OPENED_SECTIONS 展开逻辑全部保留，
 * 开关关闭时旧壳行为不变。
 */
import { useCallback, useEffect, useState } from "react";
import { Drawer } from "antd";
import { Outlet, useLocation, useNavigate } from "react-router-dom";

import type { ResponsiveLayout } from "../../hooks/useResponsiveLayout";
import type { NavigationOutletContext } from "../../navigation/navigationContext";
import { resolveActiveNavigation } from "../../navigation/navigationAdapter";
import { resolvePageLayout } from "../../navigation/pageLayoutConfig";
import type { SidebarMode } from "../../stores/layoutStore";
import { LAYOUT_TOKENS } from "../../theme/layoutTokens";
import type { MenuSection } from "../../types/menuConfig";
import AppShell from "./AppShell";
import FloatingSidebar from "./FloatingSidebar";
import MobileNavigation from "./MobileNavigation";
import PageWorkspace from "./PageWorkspace";
import TopBar, { type SidebarToggle } from "./TopBar";
import { navSampleScopeStyle, useNavSampleScope } from "../../theme/navSampleScope";

function noop(): void {
  // 非交互模式下 TopBar 按钮被隐藏，仅满足类型。
}

interface LegacyShellProps {
  sections: MenuSection[];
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

export default function LegacyShell({
  sections,
  loading,
  error,
  onRetry,
  favoriteCodes,
  onToggleFavorite,
  layout,
  setSidebarMode,
  outletContext,
}: LegacyShellProps): JSX.Element {
  const navigate = useNavigate();
  const location = useLocation();
  // 样板作用域（V1.3 UI-V01/UI-V05）：仅样板路由 + 浅色主题下覆写标准值。
  const sampleScope = useNavSampleScope();
  const [drawerOpen, setDrawerOpen] = useState(false);

  const active = resolveActiveNavigation(sections, location.pathname);
  const mode = layout.mode;

  useEffect(() => {
    if (mode !== "drawer") setDrawerOpen(false);
  }, [mode]);

  const handleNavigate = useCallback(
    (path: string) => {
      navigate(path);
    },
    [navigate],
  );

  let sidebarToggle: SidebarToggle;
  if (mode === "drawer") {
    sidebarToggle = {
      show: true,
      opened: drawerOpen,
      mode: "drawer",
      onClick: () => setDrawerOpen(true),
    };
  } else if (mode === "overlay") {
    sidebarToggle = { show: false, opened: false, mode: "collapse", onClick: noop };
  } else {
    const isExpanded = mode === "expanded";
    sidebarToggle = {
      show: true,
      opened: isExpanded,
      mode: "collapse",
      // 按实际渲染模式取反：auto 在宽屏渲染为 expanded，点击应切到 rail。
      onClick: () => setSidebarMode(isExpanded ? "rail" : "expanded"),
    };
  }

  const showUserUtilities = mode !== "expanded" && mode !== "drawer";

  return (
    <AppShell mode={mode} style={navSampleScopeStyle(sampleScope)}>
      {mode !== "drawer" && (
        <FloatingSidebar
          mode={mode}
          canHoverExpand={layout.canHoverExpand}
          sections={sections}
          loading={loading}
          error={error}
          activeSection={active.section}
          activeItem={active.item}
          favoriteCodes={favoriteCodes}
          onToggleFavorite={onToggleFavorite}
          onRetry={onRetry}
          onNavigate={handleNavigate}
        />
      )}

      <PageWorkspace
        mode={resolvePageLayout(location.pathname)}
        header={
          <TopBar
            section={active.section}
            item={active.item}
            showUserUtilities={showUserUtilities}
            sidebarToggle={sidebarToggle}
          />
        }
      >
        <Outlet context={outletContext} />
      </PageWorkspace>

      {mode === "drawer" && (
        <Drawer
          open={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          placement="left"
          width={LAYOUT_TOKENS.sidebarWidth}
          styles={{ body: { padding: 0 } }}
        >
          <MobileNavigation
            sections={sections}
            loading={loading}
            error={error}
            activeSection={active.section}
            activeItem={active.item}
            favoriteCodes={favoriteCodes}
            onToggleFavorite={onToggleFavorite}
            onRetry={onRetry}
            onNavigate={(path) => {
              navigate(path);
              setDrawerOpen(false);
            }}
          />
        </Drawer>
      )}
    </AppShell>
  );
}
