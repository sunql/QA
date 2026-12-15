/**
 * 对象工作台数据加载（ONT-02.T04）。
 *
 * **迟到响应不得覆写当前对象**：每次请求带自增序号，只有最后一次发起的响应
 * 才会被采纳（切换对象后，先前对象慢到的响应被丢弃）。
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { getObjectWorkbench } from "../../api/objectWorkbench";
import type { ObjectWorkbench } from "../../types/objectWorkbench";

export interface UseObjectWorkbenchResult {
  workbench: ObjectWorkbench | null;
  loading: boolean;
  error: string | null;
  reload: () => Promise<void>;
}

export function useObjectWorkbench(code: string): UseObjectWorkbenchResult {
  const [workbench, setWorkbench] = useState<ObjectWorkbench | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // 请求序号：只接受最后一次发起的响应（防竞态回写旧对象）。
  const seqRef = useRef(0);

  const reload = useCallback(async () => {
    const seq = ++seqRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await getObjectWorkbench(code);
      if (seq !== seqRef.current) return;
      setWorkbench(data);
    } catch (cause: unknown) {
      if (seq !== seqRef.current) return;
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      if (seq === seqRef.current) setLoading(false);
    }
  }, [code]);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { workbench, loading, error, reload };
}
