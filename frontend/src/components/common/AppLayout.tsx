/** 全局布局入口（保持默认导出，路由无需改动）。
 *
 * 组合关系（设计规范 §4/§5）：
 *   AppShell（留白/间距/100dvh）
 *     FloatingSidebar（ModuleRail + SecondaryNav + UserDock，或浮层）
 *     PageWorkspace（TopBar + 独立滚动 Outlet）
 *     Drawer（<768px 时）
 *
 * 菜单只来自 useMenuConfig（fetchMenuConfig）——无静态兜底；错误、空授权、
 * 加载中三种状态由导航面板显式呈现。换人清理与请求竞态语义见该 hook。
 */
import { useCallback, useEffect, useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { Drawer, message } from "antd";

import { useHomeFavorites } from "../../hooks/useHomeFavorites";
import { useMenuConfig } from "../../hooks/useMenuConfig";
import { useResponsiveLayout } from "../../hooks/useResponsiveLayout";
import { useTranslation } from "../../i18n";
import { resolveActiveNavigation } from "../../navigation/navigationAdapter";
import { resolvePageLayout } from "../../navigation/pageLayoutConfig";
import { useAuthStore } from "../../stores/authStore";
import { useHomeFavoritesStore } from "../../stores/homeFavoritesStore";
import { useLayoutStore } from "../../stores/layoutStore";
import { LAYOUT_TOKENS } from "../../theme/layoutTokens";
import AppShell from "../layout/AppShell";
import FloatingSidebar from "../layout/FloatingSidebar";
import MobileNavigation from "../layout/MobileNavigation";
import PageWorkspace from "../layout/PageWorkspace";
import TopBar, { type SidebarToggle } from "../layout/TopBar";

function noop(): void {
  // 非交互模式下 TopBar 按钮被隐藏，这里只是满足类型。
}

export default function AppLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { t } = useTranslation();
  const menu = useMenuConfig();
  const sidebarMode = useLayoutStore((state) => state.sidebarMode);
  const setSidebarMode = useLayoutStore((state) => state.setSidebarMode);
  const layout = useResponsiveLayout(sidebarMode);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const { codes: favoriteCodes, ensureLoaded, toggle } = useHomeFavorites();
  const token = useAuthStore((state) => state.token);
  const userId = useAuthStore((state) => state.user?.id ?? null);

  const active = resolveActiveNavigation(menu.sections, location.pathname);
  const mode = layout.mode;

  // 收藏是每个用户的个人状态：换人 ⇒ 先清空再按新身份拉取。
  // 未登录（测试 / 登录页）不发请求 —— ☆ 只是导航层的非关键装饰。
  useEffect(() => {
    useHomeFavoritesStore.getState().reset();
    if (token) void ensureLoaded();
  }, [userId, token, ensureLoaded]);

  const handleToggleFavorite = useCallback(
    async (code: string): Promise<void> => {
      try {
        await toggle(code);
      } catch {
        message.error(t("home.favorites.saveError"));
      }
    },
    [toggle, t],
  );

  // 离开移动端档位时收起 Drawer，避免视口放大后残留遮罩。
  useEffect(() => {
    if (mode !== "drawer") setDrawerOpen(false);
  }, [mode]);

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
      // 按**实际渲染模式**取反：auto 在宽屏渲染为 expanded，点击应切到 rail。
      onClick: () => setSidebarMode(isExpanded ? "rail" : "expanded"),
    };
  }

  const showUserUtilities = mode !== "expanded" && mode !== "drawer";

  return (
    <AppShell mode={mode}>
      {mode !== "drawer" && (
        <FloatingSidebar
          mode={mode}
          canHoverExpand={layout.canHoverExpand}
          sections={menu.sections}
          loading={menu.loading}
          error={menu.error}
          activeSection={active.section}
          activeItem={active.item}
          favoriteCodes={favoriteCodes}
          onToggleFavorite={(code) => void handleToggleFavorite(code)}
          onRetry={menu.reload}
          onNavigate={navigate}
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
        <Outlet />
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
            sections={menu.sections}
            loading={menu.loading}
            error={menu.error}
            activeSection={active.section}
            activeItem={active.item}
            favoriteCodes={favoriteCodes}
            onToggleFavorite={(code) => void handleToggleFavorite(code)}
            onRetry={menu.reload}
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
