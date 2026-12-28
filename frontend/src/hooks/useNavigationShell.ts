/** NAV-03 七中心外壳导航加载器（契约 §2.2 / §8.3）。
 *
 * 分支规则（全部显式）：
 * - `fetchNavigationConfig()` 200 ⇒ centers 模式；
 * - 404（含 `NAV_CENTERS_DISABLED` 与旧后端普通 404）⇒ 回退旧
 *   `GET /menu-config`（legacy 模式，旧壳行为不变）；
 * - 5xx / 网络错误 / 其他非 404 ⇒ 显式错误态 + 重试，**不**静默回退、
 *   不调用旧接口；重试重新请求新接口；
 * - 401 沿用认证层处理（RequireAuth 跳登录），此处不静默回退旧壳；
 * - 空授权是合法 200，不是错误。
 * - ⚠️ 运维前置：ENABLE_NAV_CENTERS=true 前必须先完成 NAV-07 存量迁移；未迁移时
 *   200 响应只含 OUTSIDE_CENTER 告警与空树（centers: []），前端按空授权显示空态，
 *   不会回退旧壳。
 *
 * 换人（userId 变化）立即清空旧导航并重新请求；effect cleanup 的
 * cancelled 标志丢弃迟到响应，避免跨用户串菜单。
 */
import { useCallback, useEffect, useMemo, useState } from "react";

import { fetchMenuConfig, fetchNavigationConfig } from "../api/menuConfig";
import { buildNavigation } from "../navigation/navigationAdapter";
import { useAuthStore } from "../stores/authStore";
import type {
  MenuConfig,
  MenuSection,
  NavWarning,
  NavigationConfig,
} from "../types/menuConfig";

export type ShellMode = "loading" | "centers" | "legacy" | "error";
export type ShellErrorSource = "centers" | "legacy" | null;

export interface NavigationShellResult {
  mode: ShellMode;
  loading: boolean;
  navigation: NavigationConfig | null;
  legacyConfig: MenuConfig | null;
  legacySections: MenuSection[];
  warnings: NavWarning[];
  error: string | null;
  errorSource: ShellErrorSource;
  reload: () => void;
}

const EMPTY_SECTIONS: MenuSection[] = [];
const EMPTY_WARNINGS: NavWarning[] = [];

function toErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/** 兼容 AppError (`status`) 与裸 axios error (`response.status`)。 */
export function readHttpStatus(error: unknown): number | null {
  if (typeof error !== "object" || error === null) return null;
  const candidate = error as {
    status?: unknown;
    response?: { status?: unknown };
  };
  if (typeof candidate.status === "number") return candidate.status;
  if (typeof candidate.response?.status === "number") {
    return candidate.response.status;
  }
  return null;
}

interface ShellState {
  mode: ShellMode;
  navigation: NavigationConfig | null;
  legacyConfig: MenuConfig | null;
  error: string | null;
  errorSource: ShellErrorSource;
}

const INITIAL_STATE: ShellState = {
  mode: "loading",
  navigation: null,
  legacyConfig: null,
  error: null,
  errorSource: null,
};

export function useNavigationShell(): NavigationShellResult {
  const [state, setState] = useState<ShellState>(INITIAL_STATE);
  const [reloadKey, setReloadKey] = useState(0);
  const [loading, setLoading] = useState(true);
  const userId = useAuthStore((store) => store.user?.id ?? null);

  useEffect(() => {
    let cancelled = false;
    // 每次（重）取前清空旧结果：失败重试与换人都不允许残留上一条导航。
    setState(INITIAL_STATE);
    setLoading(true);

    const loadLegacy = (): void => {
      fetchMenuConfig()
        .then((config) => {
          if (cancelled) return;
          setState({
            mode: "legacy",
            navigation: null,
            legacyConfig: config,
            error: null,
            errorSource: null,
          });
        })
        .catch((legacyError: unknown) => {
          if (cancelled) return;
          // eslint-disable-next-line no-console
          console.error("[menu-config] legacy fetch failed:", legacyError);
          setState({
            mode: "error",
            navigation: null,
            legacyConfig: null,
            error: toErrorMessage(legacyError),
            errorSource: "legacy",
          });
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    };

    fetchNavigationConfig()
      .then((navigation) => {
        if (cancelled) return;
        setState({
          mode: "centers",
          navigation,
          legacyConfig: null,
          error: null,
          errorSource: null,
        });
        setLoading(false);
      })
      .catch((navError: unknown) => {
        if (cancelled) return;
        const status = readHttpStatus(navError);
        if (status === 404) {
          // 开关关闭（含旧后端无此路由）⇒ 回退旧壳；旧接口结果决定最终状态。
          loadLegacy();
          return;
        }
        // eslint-disable-next-line no-console
        console.error("[menu-config] navigation fetch failed:", navError);
        setState({
          mode: "error",
          navigation: null,
          legacyConfig: null,
          error: toErrorMessage(navError),
          errorSource: "centers",
        });
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [userId, reloadKey]);

  const legacySections = useMemo(
    () => buildNavigation(state.legacyConfig),
    [state.legacyConfig],
  );
  const reload = useCallback(() => setReloadKey((key) => key + 1), []);
  const warnings = state.navigation?.warnings ?? EMPTY_WARNINGS;

  return {
    mode: state.mode,
    loading,
    navigation: state.navigation,
    legacyConfig: state.legacyConfig,
    legacySections: state.legacyConfig ? legacySections : EMPTY_SECTIONS,
    warnings,
    error: state.error,
    errorSource: state.errorSource,
    reload,
  };
}
