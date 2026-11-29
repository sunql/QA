/** 动态菜单获取 hook（从旧 AppLayout useEffect 抽出，语义不变）。
 *
 * 关键语义（回归资产，见 AppLayout.test）：
 * - 菜单**只来自** fetchMenuConfig()，没有静态兜底。
 * - fetchError 仅在接口真正失败时设置；`sections: []` 是合法授权结果，
 *   不是错误（admin 没给该用户授权）。
 * - 切换用户 ⇒ 清理旧菜单（config 置空）并重新获取；请求竞态用
 *   cancelled 标志丢弃（旧请求晚到不得覆盖新用户菜单）。
 * - reload 供失败重试。
 *
 * 注意：旧实现只用 effect 自身的 cancelled 清理。用户切换时组件并不卸载
 * （AppLayout 不重挂），所以必须把 user id 纳入依赖并主动清空 config，
 * 否则下一个用户会看到上一个用户的授权菜单。
 */
import { useCallback, useEffect, useMemo, useState } from "react";

import { fetchMenuConfig } from "../api/menuConfig";
import { buildNavigation } from "../navigation/navigationAdapter";
import { useAuthStore } from "../stores/authStore";
import type { MenuConfig, MenuSection } from "../types/menuConfig";

interface UseMenuConfigResult {
  config: MenuConfig | null;
  sections: MenuSection[];
  loading: boolean;
  error: string | null;
  reload: () => void;
}

function toErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function useMenuConfig(): UseMenuConfigResult {
  const [config, setConfig] = useState<MenuConfig | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [reloadKey, setReloadKey] = useState(0);

  // 换人信号：身份变化 ⇒ 旧菜单作废（getState 读取会错过渲染更新，订阅才是响应式）。
  const userId = useAuthStore((state) => state.user?.id ?? null);

  useEffect(() => {
    let cancelled = false;
    // 每次（重）取前清空旧结果：失败重试与换人都不允许残留上一条菜单。
    setConfig(null);
    setError(null);
    setLoading(true);

    fetchMenuConfig()
      .then((cfg) => {
        if (cancelled) return;
        setConfig(cfg);
        setError(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        // 永远从 DB 拿；任何失败都明确暴露（不留静默兜底，避免出现
        // 「与权限不符的扁平菜单」误导用户）。
        // eslint-disable-next-line no-console
        console.error("[menu-config] fetch failed:", err);
        setError(toErrorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [userId, reloadKey]);

  const sections = useMemo(() => buildNavigation(config), [config]);
  const reload = useCallback(() => setReloadKey((key) => key + 1), []);

  return { config, sections, loading, error, reload };
}
