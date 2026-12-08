/** 首页收藏状态 hook（批 6 T9）：侧栏与首页卡共用的最小订阅面。 */
import { useHomeFavoritesStore } from "../stores/homeFavoritesStore";

interface UseHomeFavoritesResult {
  codes: string[];
  loaded: boolean;
  setCodes: (codes: string[]) => void;
  ensureLoaded: () => Promise<void>;
  toggle: (code: string) => Promise<void>;
}

export function useHomeFavorites(): UseHomeFavoritesResult {
  const codes = useHomeFavoritesStore((state) => state.codes);
  const loaded = useHomeFavoritesStore((state) => state.loaded);
  const setCodes = useHomeFavoritesStore((state) => state.setCodes);
  const ensureLoaded = useHomeFavoritesStore((state) => state.ensureLoaded);
  const toggle = useHomeFavoritesStore((state) => state.toggle);

  return { codes, loaded, setCodes, ensureLoaded, toggle };
}
