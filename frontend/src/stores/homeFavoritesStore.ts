/** 首页收藏（常用功能）共享状态（批 6 T9）。
 *
 * 侧栏 ☆ 与首页「常用功能」卡是**同一份**收藏：两处都订阅本 store，
 * 任一处的切换都会同步另一处（不互相打架）。
 *
 * - `PUT /home/favorites` 是**全量覆盖**：空数组 = 显式清空（后端哨兵行语义）。
 *   本 store 只负责把当前完整码列表送上去，不需要特殊处理空数组。
 * - 从未设置过的用户 `GET /home/favorites` 会回落默认组；这里不做本地兜底。
 * - 不可变：切换用 `filter` / 展开新数组，绝不原地改 `codes`。
 */
import { create } from "zustand";

import { fetchHomeFavorites, saveHomeFavorites } from "../api/home";

interface HomeFavoritesState {
  /** 当前生效的收藏菜单码（顺序 = 用户点击顺序）。 */
  codes: string[];
  /** 是否已经成功取得过一次（GET 或 overview 注入）。 */
  loaded: boolean;
  /** GET 进行中守卫：避免 AppLayout 与首页重复拉取。 */
  loading: boolean;
  /** 用后端返回的完整列表覆盖（首页 overview 也可作为初始快照注入）。 */
  setCodes: (codes: string[]) => void;
  /** 首次拉取；失败时保持未加载，全局拦截器已提示错误。 */
  ensureLoaded: () => Promise<void>;
  /** 切换单个菜单码：先全量保存，成功后用返回列表覆盖。失败原样保留并抛给调用方。 */
  toggle: (code: string) => Promise<void>;
  /** 换人 / 测试隔离：清空本地收藏状态。 */
  reset: () => void;
}

export const useHomeFavoritesStore = create<HomeFavoritesState>()((set, get) => ({
  codes: [],
  loaded: false,
  loading: false,

  setCodes: (codes) => set({ codes, loaded: true }),

  ensureLoaded: async () => {
    if (get().loaded || get().loading) return;
    set({ loading: true });
    try {
      const codes = await fetchHomeFavorites();
      set({ codes, loaded: true, loading: false });
    } catch {
      // 拉取失败：保留 loaded=false 以便下次重试；错误已由拦截器提示。
      set({ loading: false });
    }
  },

  toggle: async (code) => {
    const current = get().codes;
    const next = current.includes(code)
      ? current.filter((item) => item !== code)
      : [...current, code];
    const saved = await saveHomeFavorites(next);
    set({ codes: saved, loaded: true });
  },

  reset: () => set({ codes: [], loaded: false, loading: false }),
}));
