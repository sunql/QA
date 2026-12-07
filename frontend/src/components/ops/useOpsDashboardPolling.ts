/** 运行看板轮询 hook（批 5c T7）。
 *
 * 设计稿口径（非 setInterval）：
 * - **setTimeout 链**：上一次请求返回后才排下一次，慢请求不会叠加；
 * - **页面隐藏暂停**：`document.visibilityState === "hidden"` 时清掉计时器；
 *   恢复 visible 立即拉一次并恢复轮询；
 * - **手动刷新 / 窗口切换重置**：调用 `refresh()`（或 `load` 引用变化）会重建计时器，
 *   若当前无在途请求则立即拉一次；
 * - 卸载清理全部计时器与监听。
 *
 * 错误由调用方 `load` 自行呈现；hook 只负责调度，吞掉异常避免 unhandled rejection。
 */

import { useCallback, useEffect, useRef, useState } from "react";

export const OPS_POLL_INTERVAL_MS = 30_000;

export interface OpsDashboardPollingHandle {
  /** 手动刷新：重置计时器；空闲时立即拉一次。 */
  refresh: () => void;
}

export function useOpsDashboardPolling(
  load: () => Promise<void>,
  intervalMs: number = OPS_POLL_INTERVAL_MS,
): OpsDashboardPollingHandle {
  // refreshToken 自增即可让调度 effect 重建（清旧计时器 + 立即重取）。
  const [refreshToken, setRefreshToken] = useState(0);
  // 在途守卫：可见性恢复等触发点不会与未完成的请求叠加（手动 refresh 例外地重建 effect）。
  const inFlightRef = useRef(false);

  useEffect(() => {
    let disposed = false;
    let timer: number | null = null;

    const clearTimer = (): void => {
      if (timer !== null) {
        window.clearTimeout(timer);
        timer = null;
      }
    };

    const scheduleNext = (): void => {
      clearTimer();
      if (disposed || document.visibilityState === "hidden") return;
      timer = window.setTimeout(() => {
        void tick();
      }, intervalMs);
    };

    const tick = async (): Promise<void> => {
      clearTimer();
      if (disposed) return;
      if (inFlightRef.current) {
        scheduleNext();
        return;
      }
      inFlightRef.current = true;
      try {
        await load();
      } catch {
        // 调用方已把错误落到页面状态；这里只保证轮询链不断。
      } finally {
        inFlightRef.current = false;
        scheduleNext();
      }
    };

    const handleVisibility = (): void => {
      if (disposed) return;
      if (document.visibilityState === "hidden") {
        clearTimer();
        return;
      }
      if (inFlightRef.current) {
        scheduleNext();
        return;
      }
      void tick();
    };

    document.addEventListener("visibilitychange", handleVisibility);
    void tick();

    return () => {
      disposed = true;
      clearTimer();
      document.removeEventListener("visibilitychange", handleVisibility);
    };
    // load 变化 = 窗口切换 ⇒ 重建计时器并立即重取；refreshToken = 手动刷新。
  }, [load, intervalMs, refreshToken]);

  const refresh = useCallback((): void => {
    setRefreshToken((token) => token + 1);
  }, []);

  return { refresh };
}
