/** 拉取字典项（运行时优先，失败降级到静态兜底常量）。 */

import { useCallback, useEffect, useState } from "react";
import { listDictionaryItems } from "../api/dictionaries";

export interface DictionaryOption {
  value: string;
  label: string;
}

export interface UseDictionaryItemsResult {
  items: DictionaryOption[];
  loading: boolean;
  error: string | null;
  reload: () => void;
}

/** 拉字典项；失败时降级到 fallback（保证下拉不为空，与后端「读取失败不毁页面」一致）。 */
export function useDictionaryItems(
  dictType: string,
  fallback: readonly DictionaryOption[],
): UseDictionaryItemsResult {
  const [items, setItems] = useState<DictionaryOption[]>([...fallback]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  const reload = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    listDictionaryItems(dictType)
      .then((rows) => {
        if (cancelled) return;
        setItems(rows.map((r) => ({ value: r.itemCode, label: r.itemName })));
        setError(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : String(err));
        setItems([...fallback]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [dictType, tick]);

  return { items, loading, error, reload };
}
