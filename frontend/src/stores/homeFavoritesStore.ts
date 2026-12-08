/** 首页收藏（常用功能）共享状态（批 6 T9）。
 *
 * 侧栏 ☆ 与首页「常用功能」卡是**同一份**收藏：两处都订阅本 store，
 * 任一处的切换都会同步另一处（不互相打架）。
 *
 * - `PUT /home/favorites` 是**全量覆盖**：空数组 = 显式清空（后端哨兵行语义）。
 *   本 store 只负责把当前完整码列表送上去，不需要特殊处理空数组。
 * - 从未设置过的用户 `GET /home/favorites` 会回落默认组；这里不做本地兜底。
 * - 不可变：切换用 `filter` / 展开新数组，绝不原地改 `codes`。
 *
 * ⚠️ 并发正确性（2026-12-08 终审 IMPORTANT-4）：
 * 1. **toggle 串行化**：`toggleQueue` 保证下一次 toggle 等上一次请求**完成**后才
 *    读取最新 `codes` 计算增量。否则同 tick 连点两个 ☆ 都基于旧快照 ⇒ 后一次
 *    PUT 覆盖掉前一次（丢更新），且并发 PUT 可能撞唯一约束
 *    `uq_user_menu_favorite`。
 * 2. **ensureLoaded 代际**：发起时记录 `(userId, token)` 与 `favoritesEpoch`，
 *    resolve 时比对；换人 / `reset()` 后旧响应直接丢弃（不污染新用户数据）。
 *    `reset()` 递增 `favoritesEpoch`，同时让在飞的 toggle 结果作废。
 * 3. **setCodes 只做首份快照注入**：已有本地状态（已加载 / 正在拉取）时不再覆盖，
 *    避免首页 overview 的旧快照把用户刚做的切换冲掉。
 */
import { create } from "zustand";

import { fetchHomeFavorites, saveHomeFavorites } from "../api/home";
import { useAuthStore } from "./authStore";

interface HomeFavoritesState {
  /** 当前生效的收藏菜单码（顺序 = 用户点击顺序）。 */
  codes: string[];
  /** 是否已经成功取得过一次（GET 或 overview 注入）。 */
  loaded: boolean;
  /** GET 进行中守卫：避免 AppLayout 与首页重复拉取。 */
  loading: boolean;
  /** 首份快照注入（首页 overview）；已有本地状态时**不覆盖**（见文件头注释 3）。 */
  setCodes: (codes: string[]) => void;
  /** 首次拉取；失败时保持未加载，全局拦截器已提示错误。 */
  ensureLoaded: () => Promise<void>;
  /** 切换单个菜单码：串行全量保存，成功后用返回列表覆盖。失败原样保留并抛给调用方。 */
  toggle: (code: string) => Promise<void>;
  /** 换人 / 测试隔离：清空本地收藏状态并作废在飞请求。 */
  reset: () => void;
}

interface FavoritesIdentity {
  userId: number | null;
  token: string | null;
}

/** 本地状态代际：`reset()` / 换人时递增，用于丢弃在飞的旧响应。 */
let favoritesEpoch = 0;
/** toggle 串行链（始终 resolve，前一次失败不阻塞后一次）。 */
let toggleQueue: Promise<void> = Promise.resolve();

function currentIdentity(): FavoritesIdentity {
  const { token, user } = useAuthStore.getState();
  return { userId: user?.id ?? null, token };
}

function isSameIdentity(a: FavoritesIdentity, b: FavoritesIdentity): boolean {
  return a.userId === b.userId && a.token === b.token;
}

export const useHomeFavoritesStore = create<HomeFavoritesState>()((set, get) => ({
  codes: [],
  loaded: false,
  loading: false,

  setCodes: (codes) => {
    // 只接受「首份快照」：已加载（含用户切换过）或正在拉取 ⇒ 丢弃 overview 注入。
    if (get().loaded || get().loading) return;
    set({ codes, loaded: true });
  },

  ensureLoaded: async () => {
    if (get().loaded || get().loading) return;
    const startedIdentity = currentIdentity();
    const startedEpoch = favoritesEpoch;
    set({ loading: true });
    try {
      const codes = await fetchHomeFavorites();
      // 换人（reset 推进代际）或身份变更 ⇒ 旧响应作废，不覆盖新用户状态。
      if (startedEpoch !== favoritesEpoch) return;
      if (!isSameIdentity(startedIdentity, currentIdentity())) {
        set({ loading: false });
        return;
      }
      set({ codes, loaded: true, loading: false });
    } catch {
      // 拉取失败：保留 loaded=false 以便下次重试；错误已由拦截器提示。
      if (startedEpoch === favoritesEpoch) set({ loading: false });
    }
  },

  toggle: (code) => {
    const callEpoch = favoritesEpoch;
    const run = async (): Promise<void> => {
      // reset 在排队期间发生 ⇒ 这次点击属于旧用户，直接放弃。
      if (callEpoch !== favoritesEpoch) return;
      // 读「上一次完成后的最新 codes」计算增量（串行化的关键）。
      const current = get().codes;
      const next = current.includes(code)
        ? current.filter((item) => item !== code)
        : [...current, code];
      const saved = await saveHomeFavorites(next);
      // 请求在飞期间换人 / reset ⇒ 丢弃旧用户响应。
      if (callEpoch !== favoritesEpoch) return;
      set({ codes: saved, loaded: true });
    };
    const result = toggleQueue.then(run);
    // 链本身始终 resolve：一次失败不能把后续 toggle 永久卡住。
    toggleQueue = result.catch(() => undefined);
    return result;
  },

  reset: () => {
    favoritesEpoch += 1;
    // 让新的 toggle 不必等旧用户的在飞请求；旧 run 会因代际失配而丢弃结果。
    toggleQueue = Promise.resolve();
    set({ codes: [], loaded: false, loading: false });
  },
}));
