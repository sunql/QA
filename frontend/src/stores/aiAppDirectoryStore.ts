/** APP-02 · 普通用户应用目录共享缓存（首页与智能问答选择器共用）。
 *
 * - 按身份隔离：identityKey = 用户 ID + 用户名 + 组织列表；换账号 / 切组织 /
 *   登出时清理（onUserSwitch + hook 里的 identityKey 变化）。
 * - 同身份并发只发一次请求（in-flight promise 去重），迟到回包按代次丢弃。
 * - 404 = 能力关闭（隐藏入口）；其他错误显式进入 error 态，由用户点击重试。
 * - 目录卡片只是列表展示；打开应用时必须另行 `GET resolve` 重新解析，不能拿
 *   卡片上的旧版本号当授权/版本依据。
 */

import { create } from "zustand";

import { listMyAiApplications } from "../api/aiApplications";
import type { MyAiApplicationItem } from "../types/aiApplications";
import { classifyAppError } from "../utils/aiAppRuntime";
import { useAuthStore } from "./authStore";
import { onUserSwitch } from "./userSwitch";

export type AiAppDirectoryStatus = "idle" | "loading" | "ready" | "disabled" | "error";

export interface AiAppIdentityUser {
  id: number;
  username: string;
  organizations?: string[];
}

/** 身份键：未取到用户（/auth/me 未回）时返回 null（等待，避免重复加载）。 */
export function appIdentityKeyOf(
  user: AiAppIdentityUser | null,
  token: string | null,
): string | null {
  if (!user) return null;
  if (!token && !user.username) return null;
  const orgs = Array.isArray(user.organizations) ? user.organizations.slice().sort() : [];
  return `${user.id}:${user.username}:${orgs.join(",")}`;
}

export function currentAppIdentityKey(): string | null {
  const state = useAuthStore.getState();
  return appIdentityKeyOf(state.user, state.token);
}

interface AiAppDirectoryState {
  status: AiAppDirectoryStatus;
  items: MyAiApplicationItem[];
  total: number;
  error: string | null;
  identityKey: string | null;
  ensureLoaded: (force?: boolean) => Promise<void>;
  retry: () => Promise<void>;
  reset: () => void;
}

let loadPromise: Promise<void> | null = null;
let loadSeq = 0;

export const useAiAppDirectoryStore = create<AiAppDirectoryState>()((set, get) => ({
  status: "idle",
  items: [],
  total: 0,
  error: null,
  identityKey: null,

  ensureLoaded: async (force = false) => {
    const key = currentAppIdentityKey();
    if (!key) return;
    const state = get();
    if (
      !force &&
      state.identityKey === key &&
      (state.status === "ready" || state.status === "disabled")
    ) {
      return;
    }
    if (!force && loadPromise && state.identityKey === key) {
      return loadPromise;
    }
    const seq = ++loadSeq;
    const sameIdentity = state.identityKey === key;
    set({
      status: "loading",
      identityKey: key,
      items: sameIdentity ? state.items : [],
      total: sameIdentity ? state.total : 0,
      error: null,
    });
    loadPromise = (async () => {
      try {
        const res = await listMyAiApplications({ limit: 100, offset: 0 });
        if (seq !== loadSeq || get().identityKey !== key) return;
        set({
          status: "ready",
          items: Array.isArray(res.items) ? res.items : [],
          total: typeof res.total === "number" ? res.total : 0,
          error: null,
        });
      } catch (err) {
        if (seq !== loadSeq || get().identityKey !== key) return;
        const classified = classifyAppError(err);
        if (classified.isAbort) return;
        if (classified.status === 404) {
          // 能力关闭：隐藏入口（不提示错误，不影响首页其他组件与通用问答）
          set({ status: "disabled", items: [], total: 0, error: null });
          return;
        }
        set({
          status: "error",
          items: [],
          total: 0,
          error: classified.message || "加载失败，请重试",
        });
      } finally {
        if (seq === loadSeq) loadPromise = null;
      }
    })();
    return loadPromise;
  },

  retry: () => get().ensureLoaded(true),

  reset: () => {
    loadSeq += 1;
    loadPromise = null;
    set({
      status: "idle",
      items: [],
      total: 0,
      error: null,
      identityKey: null,
    });
  },
}));

onUserSwitch(() => {
  useAiAppDirectoryStore.getState().reset();
});
