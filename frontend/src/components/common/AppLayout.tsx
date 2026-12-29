/** 全局布局入口（保持默认导出，路由无需改动）。
 *
 * NAV-03：先经 useNavigationShell 调用新用户导航接口
 * `GET /api/v1/menu-config/navigation`：
 * - 200 ⇒ CentersShell（七中心三级导航）；
 * - 404（ENABLE_NAV_CENTERS=false / 旧后端）⇒ LegacyShell（旧两层菜单，
 *   行为与 NAV-03 之前 100% 一致）；
 * - 5xx/网络错误 ⇒ 显式错误 + 重试（不静默回退、不展示静态菜单）。
 *
 * 收藏与换人清理为两壳共用；焦点/展开等临时 UI 状态由各壳在换人时重置。
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { message } from "antd";

import { useHomeFavorites } from "../../hooks/useHomeFavorites";
import { useNavigationShell } from "../../hooks/useNavigationShell";
import { useResponsiveLayout } from "../../hooks/useResponsiveLayout";
import { useTranslation } from "../../i18n";
import { normalizeNavigation } from "../../navigation/centerNavigationAdapter";
import type { NavigationOutletContext } from "../../navigation/navigationContext";
import { reportNavigationWarnings } from "../../navigation/navigationDiagnostics";
import { DataPerspectiveProvider } from "../../pages/data-perspective/DataPerspectiveContext";
import { useAuthStore } from "../../stores/authStore";
import { useHomeFavoritesStore } from "../../stores/homeFavoritesStore";
import { useLayoutStore } from "../../stores/layoutStore";
import CentersShell from "../layout/CentersShell";
import LegacyShell from "../layout/LegacyShell";

export default function AppLayout(): JSX.Element {
  const { t } = useTranslation();
  const shell = useNavigationShell();
  const sidebarMode = useLayoutStore((state) => state.sidebarMode);
  const setSidebarMode = useLayoutStore((state) => state.setSidebarMode);
  const layout = useResponsiveLayout(sidebarMode);
  const { codes: favoriteCodes, ensureLoaded, toggle } = useHomeFavorites();
  const token = useAuthStore((state) => state.token);
  const userId = useAuthStore((state) => state.user?.id ?? null);

  // 收藏是每个用户的个人状态：换人 ⇒ 先清空再按新身份拉取。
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

  const navigation = useMemo(
    () => normalizeNavigation(shell.navigation),
    [shell.navigation],
  );

  /**
   * 失败态「重 试」：导航/工作区**与身份**一起重试。
   *
   * DEV-19：原先「重 试」只重载导航（`shell.reload`），而身份恢复
   * （GET /auth/me）在后端断开期间已经失败过一次且不会自动重试 ⇒ 恢复后
   * 头像仍是「?」、用户名「—」、写入口消失。这里补一次显式身份重试，
   * 让恢复态回到登录态。
   */
  const requestIdentityRestore = useAuthStore(
    (state) => state.requestIdentityRestore,
  );
  const handleRetry = useCallback(() => {
    shell.reload();
    requestIdentityRestore();
  }, [shell.reload, requestIdentityRestore]);

  // loading 阶段沿用上一次已确定的壳形态，避免换人/重试时旧壳与新壳闪切。
  const [lastKind, setLastKind] = useState<"legacy" | "centers">("legacy");
  useEffect(() => {
    if (
      shell.mode === "centers" ||
      (shell.mode === "error" && shell.errorSource === "centers")
    ) {
      setLastKind("centers");
    } else if (
      shell.mode === "legacy" ||
      (shell.mode === "error" && shell.errorSource === "legacy")
    ) {
      setLastKind("legacy");
    }
  }, [shell.mode, shell.errorSource]);

  // shell.warnings 只做开发诊断（console.warn），不向用户展示坏节点。
  useEffect(() => {
    if (shell.mode === "centers") {
      reportNavigationWarnings(shell.warnings);
    }
  }, [shell.mode, shell.warnings]);

  const outletContext = useMemo<NavigationOutletContext>(() => {
    const legacyError =
      shell.mode === "error" && shell.errorSource === "legacy";
    const legacy = shell.mode === "legacy" || legacyError;
    return {
      mode: shell.mode,
      legacy,
      loading: shell.loading,
      navigation: shell.mode === "centers" ? navigation : null,
    };
  }, [shell.mode, shell.errorSource, shell.loading, navigation]);

  const showCenters =
    shell.mode === "centers" ||
    (shell.mode === "error" && shell.errorSource === "centers") ||
    (shell.mode === "loading" && lastKind === "centers");

  const onToggleFavorite = (code: string): void => {
    void handleToggleFavorite(code);
  };

  // NAV-09：视角单一真值（URL ?perspective=）由 Provider 提供给页面/局部组件；
  // centers 模式传真实导航（NAV-05 视角推导），legacy 模式传 null（不伪造）。
  const perspectiveNavigation = shell.mode === "centers" ? navigation : null;

  if (showCenters) {
    return (
      <DataPerspectiveProvider navigation={perspectiveNavigation}>
        <CentersShell
          navigation={navigation}
          loading={shell.loading || shell.mode === "loading"}
          error={shell.error}
          onRetry={handleRetry}
          favoriteCodes={favoriteCodes}
          onToggleFavorite={onToggleFavorite}
          layout={layout}
          sidebarMode={sidebarMode}
          setSidebarMode={setSidebarMode}
          outletContext={outletContext}
        />
      </DataPerspectiveProvider>
    );
  }

  return (
    <DataPerspectiveProvider navigation={perspectiveNavigation}>
      <LegacyShell
        sections={shell.legacySections}
        loading={shell.loading}
        error={shell.error}
        onRetry={handleRetry}
        favoriteCodes={favoriteCodes}
        onToggleFavorite={onToggleFavorite}
        layout={layout}
        sidebarMode={sidebarMode}
        setSidebarMode={setSidebarMode}
        outletContext={outletContext}
      />
    </DataPerspectiveProvider>
  );
}
