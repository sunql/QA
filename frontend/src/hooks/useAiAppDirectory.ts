/** APP-02 · 首页与选择器共享的目录加载 hook（按身份隔离）。 */

import { useEffect } from "react";

import { useAuthStore } from "../stores/authStore";
import {
  appIdentityKeyOf,
  useAiAppDirectoryStore,
} from "../stores/aiAppDirectoryStore";
import type { AiAppDirectoryStatus } from "../stores/aiAppDirectoryStore";
import type { MyAiApplicationItem } from "../types/aiApplications";

export interface AiAppDirectoryView {
  status: AiAppDirectoryStatus;
  items: MyAiApplicationItem[];
  total: number;
  error: string | null;
  retry: () => Promise<void>;
}

export function useAiAppDirectory(): AiAppDirectoryView {
  const token = useAuthStore((s) => s.token);
  const user = useAuthStore((s) => s.user);
  const identityKey = appIdentityKeyOf(user, token);
  const status = useAiAppDirectoryStore((s) => s.status);
  const items = useAiAppDirectoryStore((s) => s.items);
  const total = useAiAppDirectoryStore((s) => s.total);
  const error = useAiAppDirectoryStore((s) => s.error);
  const retry = useAiAppDirectoryStore((s) => s.retry);

  useEffect(() => {
    const store = useAiAppDirectoryStore.getState();
    if (!identityKey) {
      if (store.status !== "idle" || store.identityKey !== null) store.reset();
      return;
    }
    if (store.identityKey !== null && store.identityKey !== identityKey) {
      store.reset();
    }
    void useAiAppDirectoryStore.getState().ensureLoaded();
  }, [identityKey]);

  return { status, items, total, error, retry };
}
