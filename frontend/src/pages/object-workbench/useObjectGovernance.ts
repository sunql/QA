/**
 * 治理面板数据加载（ONT-03 · V1.4）。
 *
 * **迟到响应不得覆写当前对象**（验收 C10）：每次请求带自增序号，只有最后一次
 * 发起的响应才会被采纳（切换对象后，先前对象慢到的响应被丢弃）。
 *
 * **404 ≠ 错误**：服务端开关关闭时整组路由不存在 ⇒ `notEnabled=true` ⇒
 * 工作台回落到原页面（不显示治理页签）。
 */
import { useCallback, useEffect, useRef, useState } from "react";
import {
  getObjectGovernancePanel,
  isGovernanceNotEnabled,
} from "../../api/ontologyGovernance";
import type { GovernancePanel } from "../../types/ontologyGovernance";

export interface UseObjectGovernanceResult {
  panel: GovernancePanel | null;
  loading: boolean;
  error: string | null;
  /** 新入口未启用（服务端开关关闭）⇒ 工作台回落原页面。 */
  notEnabled: boolean;
  reload: () => Promise<void>;
}

export function useObjectGovernance(code: string): UseObjectGovernanceResult {
  const [panel, setPanel] = useState<GovernancePanel | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notEnabled, setNotEnabled] = useState(false);
  // 请求序号：只接受最后一次发起的响应（防竞态回写旧对象）。
  const seqRef = useRef(0);

  const reload = useCallback(async () => {
    const seq = ++seqRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await getObjectGovernancePanel(code);
      if (seq !== seqRef.current) return;
      setPanel(data);
      setNotEnabled(false);
    } catch (cause: unknown) {
      if (seq !== seqRef.current) return;
      if (isGovernanceNotEnabled(cause)) {
        setPanel(null);
        setNotEnabled(true);
        setError(null);
        return;
      }
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      if (seq === seqRef.current) setLoading(false);
    }
  }, [code]);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { panel, loading, error, notEnabled, reload };
}
