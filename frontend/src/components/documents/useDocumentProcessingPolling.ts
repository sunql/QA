/**
 * 文档处理进度轮询（批 0 异步上传）。
 *
 * 每个文档一行独立轮询 `GET /documents/{id}/processing`：
 * - 1s 起步、指数退避（×2）、上限 10s；
 * - 终态（SUCCEEDED / FAILED）停止；
 * - 404 = 该文档没有处理任务（仅归档 / 旧同步上传）、403 = 无密级权限
 *   ⇒ 同样是**终态**（不再轮询，也不当作错误弹窗）；
 * - 网络抖动 ⇒ 继续按退避重试；
 * - 组件卸载 / 列表变化 ⇒ 清理定时器（页面离开即停止）。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import {
  getDocumentProcessing,
  statusOf,
  type ProcessingStatus,
} from "../../api/document";

/** 首次轮询后的等待间隔。 */
export const PROCESSING_POLL_BASE_MS = 1_000;
/** 退避上限。 */
export const PROCESSING_POLL_MAX_MS = 10_000;
/** 退避倍数。 */
export const PROCESSING_POLL_BACKOFF_FACTOR = 2;

/** 处理状态的归一化视图。 */
export type ProcessingOutcome =
  | { kind: "none" }
  | { kind: "running"; stage: string; state: string; versionNo: number | null }
  | { kind: "succeeded"; stage: string; versionNo: number | null }
  | {
      kind: "failed";
      stage: string;
      versionNo: number | null;
      errorCode: string | null;
      errorMessage: string | null;
    };

export type ProcessingOutcomeMap = Record<number, ProcessingOutcome>;

export interface ProcessingPollingResult {
  /** 文档 id → 处理状态（尚未拉到结果的行不在表里）。 */
  outcomes: ProcessingOutcomeMap;
  /** 重新开始轮询某文档（重试任务后调用）。 */
  restart: (catalogId: number) => void;
}

/** 后端状态 → 前端视图。非终态一律按「处理中」看待（继续轮询）。 */
export function toProcessingOutcome(status: ProcessingStatus): ProcessingOutcome {
  const versionNo = status.versionNo ?? null;
  if (status.state === "SUCCEEDED") {
    return { kind: "succeeded", stage: status.stage, versionNo };
  }
  if (status.state === "FAILED") {
    return {
      kind: "failed",
      stage: status.stage,
      versionNo,
      errorCode: status.errorCode ?? null,
      errorMessage: status.errorMessage ?? null,
    };
  }
  return { kind: "running", stage: status.stage, state: status.state, versionNo };
}

function nextDelay(current: number): number {
  return Math.min(current * PROCESSING_POLL_BACKOFF_FACTOR, PROCESSING_POLL_MAX_MS);
}

/** 无处理任务（404）/ 无权限（403）⇒ 终态，停止轮询。 */
function isTerminalLookupFailure(error: unknown): boolean {
  const status = statusOf(error);
  return status === 404 || status === 403;
}

export function useDocumentProcessingPolling(
  catalogIds: number[],
): ProcessingPollingResult {
  const [outcomes, setOutcomes] = useState<ProcessingOutcomeMap>({});
  /** 已到终态的文档：不再重复轮询（直到 restart）。 */
  const terminalIdsRef = useRef<Set<number>>(new Set());
  /** 在飞行的定时器（id → handle），卸载/重跑时统一清理。 */
  const timersRef = useRef<Map<number, number>>(new Map());
  const mountedRef = useRef(true);
  /** 触发轮询重跑（restart 时自增）。 */
  const [restartToken, setRestartToken] = useState(0);

  const idsKey = catalogIds.join(",");

  const restart = useCallback((catalogId: number) => {
    terminalIdsRef.current.delete(catalogId);
    setRestartToken((token) => token + 1);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      timersRef.current.forEach((handle) => window.clearTimeout(handle));
      timersRef.current.clear();
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    /** 每个文档当前的等待间隔（毫秒）。 */
    const delays = new Map<number, number>();

    const clearTimer = (catalogId: number) => {
      const handle = timersRef.current.get(catalogId);
      if (handle === undefined) return;
      window.clearTimeout(handle);
      timersRef.current.delete(catalogId);
    };

    const schedule = (catalogId: number, delay: number) => {
      clearTimer(catalogId);
      const handle = window.setTimeout(() => {
        timersRef.current.delete(catalogId);
        void pollOnce(catalogId);
      }, delay);
      timersRef.current.set(catalogId, handle);
    };

    const finish = (catalogId: number, outcome: ProcessingOutcome) => {
      terminalIdsRef.current.add(catalogId);
      setOutcomes((prev) => ({ ...prev, [catalogId]: outcome }));
    };

    const scheduleNext = (catalogId: number) => {
      const current = delays.get(catalogId) ?? PROCESSING_POLL_BASE_MS;
      schedule(catalogId, current);
      delays.set(catalogId, nextDelay(current));
    };

    const pollOnce = async (catalogId: number) => {
      try {
        const status = await getDocumentProcessing(catalogId);
        if (cancelled || !mountedRef.current) return;
        const outcome = toProcessingOutcome(status);
        if (outcome.kind === "running") {
          setOutcomes((prev) => ({ ...prev, [catalogId]: outcome }));
          scheduleNext(catalogId);
        } else {
          finish(catalogId, outcome);
        }
      } catch (error: unknown) {
        if (cancelled || !mountedRef.current) return;
        if (isTerminalLookupFailure(error)) {
          finish(catalogId, { kind: "none" });
          return;
        }
        // 网络抖动 ⇒ 按退避继续重试，不打断用户。
        scheduleNext(catalogId);
      }
    };

    const ids = idsKey.length > 0 ? idsKey.split(",").map(Number) : [];
    ids.forEach((catalogId) => {
      if (terminalIdsRef.current.has(catalogId)) return;
      delays.set(catalogId, PROCESSING_POLL_BASE_MS);
      void pollOnce(catalogId);
    });

    return () => {
      cancelled = true;
      timersRef.current.forEach((handle) => window.clearTimeout(handle));
      timersRef.current.clear();
    };
  }, [idsKey, restartToken]);

  return { outcomes, restart };
}
