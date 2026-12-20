/**
 * 对象实例 / 指标 / 知识 / 证据数据加载（ONT-04 · V1.4）。
 *
 * 三条纪律：
 * - **迟到响应不得覆写当前对象**（C11）：每类请求自增序号，只采纳最后一次；
 * - **切换用户清空旧结果**（T02）：身份变化时立即清空全部状态并重拉；
 * - **404 表示新入口未启用**（开关关闭），不是错误；403 表示无权且**不保留**旧结果。
 */
import { useCallback, useEffect, useRef, useState } from "react";
import {
  getObjectEvidence,
  getObjectKnowledge,
  getObjectMetricExplanation,
  isObjectKnowledgeForbidden,
  isObjectKnowledgeNotEnabled,
  listObjectInstances,
} from "../../api/objectKnowledge";
import { useAuthStore } from "../../stores/authStore";
import type {
  InstanceList,
  InstanceQueryParams,
  KnowledgePanel,
  MetricExplanation,
  WorkbenchEvidence,
} from "../../types/objectKnowledge";

export interface UseObjectKnowledgeResult {
  instances: InstanceList | null;
  instancesLoading: boolean;
  instancesError: string | null;
  instancesForbidden: boolean;
  knowledge: KnowledgePanel | null;
  knowledgeLoading: boolean;
  knowledgeError: string | null;
  metric: MetricExplanation | null;
  metricLoading: boolean;
  metricError: string | null;
  evidence: WorkbenchEvidence | null;
  evidenceLoading: boolean;
  evidenceError: string | null;
  evidenceForbidden: boolean;
  notEnabled: boolean;
  identityKey: string;
  loadInstances: (query?: InstanceQueryParams) => Promise<void>;
  loadKnowledge: () => Promise<void>;
  loadMetric: (metricCode: string, query?: InstanceQueryParams) => Promise<void>;
  loadEvidence: (evidenceId: number) => Promise<void>;
  clearEvidence: () => void;
}

function messageOf(cause: unknown): string {
  return cause instanceof Error ? cause.message : String(cause);
}

export function useObjectKnowledge(code: string): UseObjectKnowledgeResult {
  const token = useAuthStore((state) => state.token);
  const userId = useAuthStore((state) => state.user?.id ?? null);
  const username = useAuthStore((state) => state.user?.username ?? null);
  const identityKey = `${token ?? ""}:${userId ?? ""}:${username ?? ""}`;

  const [instances, setInstances] = useState<InstanceList | null>(null);
  const [instancesLoading, setInstancesLoading] = useState(false);
  const [instancesError, setInstancesError] = useState<string | null>(null);
  const [instancesForbidden, setInstancesForbidden] = useState(false);

  const [knowledge, setKnowledge] = useState<KnowledgePanel | null>(null);
  const [knowledgeLoading, setKnowledgeLoading] = useState(false);
  const [knowledgeError, setKnowledgeError] = useState<string | null>(null);

  const [metric, setMetric] = useState<MetricExplanation | null>(null);
  const [metricLoading, setMetricLoading] = useState(false);
  const [metricError, setMetricError] = useState<string | null>(null);

  const [evidence, setEvidence] = useState<WorkbenchEvidence | null>(null);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);
  const [evidenceForbidden, setEvidenceForbidden] = useState(false);
  const [notEnabled, setNotEnabled] = useState(false);

  const instancesSeq = useRef(0);
  const knowledgeSeq = useRef(0);
  const metricSeq = useRef(0);
  const evidenceSeq = useRef(0);

  const loadInstances = useCallback(
    async (query: InstanceQueryParams = {}) => {
      const seq = ++instancesSeq.current;
      setInstancesLoading(true);
      setInstancesError(null);
      setInstancesForbidden(false);
      try {
        const data = await listObjectInstances(code, query);
        if (seq !== instancesSeq.current) return;
        setInstances(data);
        setNotEnabled(false);
      } catch (cause: unknown) {
        if (seq !== instancesSeq.current) return;
        setInstances(null);
        if (isObjectKnowledgeNotEnabled(cause)) {
          setNotEnabled(true);
          return;
        }
        if (isObjectKnowledgeForbidden(cause)) {
          setInstancesForbidden(true);
          return;
        }
        setInstancesError(messageOf(cause));
      } finally {
        if (seq === instancesSeq.current) setInstancesLoading(false);
      }
    },
    [code],
  );

  const loadKnowledge = useCallback(async () => {
    const seq = ++knowledgeSeq.current;
    setKnowledgeLoading(true);
    setKnowledgeError(null);
    try {
      const data = await getObjectKnowledge(code);
      if (seq !== knowledgeSeq.current) return;
      setKnowledge(data);
      setNotEnabled(false);
    } catch (cause: unknown) {
      if (seq !== knowledgeSeq.current) return;
      setKnowledge(null);
      if (isObjectKnowledgeNotEnabled(cause)) {
        setNotEnabled(true);
        return;
      }
      setKnowledgeError(messageOf(cause));
    } finally {
      if (seq === knowledgeSeq.current) setKnowledgeLoading(false);
    }
  }, [code]);

  const loadMetric = useCallback(
    async (metricCode: string, query: InstanceQueryParams = {}) => {
      const seq = ++metricSeq.current;
      setMetricLoading(true);
      setMetricError(null);
      try {
        const data = await getObjectMetricExplanation(code, metricCode, query);
        if (seq !== metricSeq.current) return;
        setMetric(data);
        setNotEnabled(false);
      } catch (cause: unknown) {
        if (seq !== metricSeq.current) return;
        setMetric(null);
        if (isObjectKnowledgeNotEnabled(cause)) {
          setNotEnabled(true);
          return;
        }
        setMetricError(messageOf(cause));
      } finally {
        if (seq === metricSeq.current) setMetricLoading(false);
      }
    },
    [code],
  );

  const loadEvidence = useCallback(
    async (evidenceId: number) => {
      const seq = ++evidenceSeq.current;
      setEvidenceLoading(true);
      setEvidenceError(null);
      setEvidenceForbidden(false);
      try {
        const data = await getObjectEvidence(code, evidenceId);
        if (seq !== evidenceSeq.current) return;
        setEvidence(data);
        setNotEnabled(false);
      } catch (cause: unknown) {
        if (seq !== evidenceSeq.current) return;
        setEvidence(null);
        if (isObjectKnowledgeNotEnabled(cause)) {
          setNotEnabled(true);
          return;
        }
        if (isObjectKnowledgeForbidden(cause)) {
          setEvidenceForbidden(true);
          return;
        }
        setEvidenceError(messageOf(cause));
      } finally {
        if (seq === evidenceSeq.current) setEvidenceLoading(false);
      }
    },
    [code],
  );

  const clearEvidence = useCallback(() => {
    evidenceSeq.current += 1;
    setEvidence(null);
    setEvidenceError(null);
    setEvidenceForbidden(false);
    setEvidenceLoading(false);
  }, []);

  // 对象或身份变化 ⇒ 清空旧结果（切换用户不得看到上一用户的旧面板）并重拉实例。
  useEffect(() => {
    instancesSeq.current += 1;
    knowledgeSeq.current += 1;
    metricSeq.current += 1;
    evidenceSeq.current += 1;
    setInstances(null);
    setInstancesError(null);
    setInstancesForbidden(false);
    setKnowledge(null);
    setKnowledgeError(null);
    setMetric(null);
    setMetricError(null);
    setEvidence(null);
    setEvidenceError(null);
    setEvidenceForbidden(false);
    void loadInstances({});
  }, [code, identityKey, loadInstances]);

  return {
    instances,
    instancesLoading,
    instancesError,
    instancesForbidden,
    knowledge,
    knowledgeLoading,
    knowledgeError,
    metric,
    metricLoading,
    metricError,
    evidence,
    evidenceLoading,
    evidenceError,
    evidenceForbidden,
    notEnabled,
    identityKey,
    loadInstances,
    loadKnowledge,
    loadMetric,
    loadEvidence,
    clearEvidence,
  };
}
