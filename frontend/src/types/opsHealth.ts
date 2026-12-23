// OPS-02 服务健康 / 容量 / 恢复监控（与后端 ops_health_schemas 对齐）

/** 五态状态词（与后端 vocabulary SSOT 一致）。 */
export type OpsHealthStatus =
  | "normal"
  | "abnormal"
  | "unknown"
  | "not_configured"
  | "disabled";

/** 报告模式：实时探测 / 只读快照。 */
export type OpsHealthMode = "live" | "snapshot";

export interface OpsHealthProbe {
  key: string;
  group: string;
  required: boolean;
  status: OpsHealthStatus;
  latencyMs: number | null;
  value: number | null;
  detail: string | null;
  /** 最近一次**正常**的时间（从未正常过 ⇒ null）。 */
  lastSuccessAt: string | null;
  sampleAgeSeconds: number | null;
  /** 采样已过期（失联）⇒ true，此时状态必为 unknown。 */
  isStale: boolean;
  threshold: number | null;
  thresholdUnit: string;
  thresholdSource: string;
  /** 处置建议（运维手册级文字）。 */
  remediation: string;
  owner: string;
  description: string;
}

export interface OpsHealthEpisode {
  probeKey: string;
  episodeNo: number;
  isOpen: boolean;
  openedAt: string;
  closedAt: string | null;
  lastStatus: string | null;
  lastDetail: string | null;
  alertCount: number;
  recoveryCount: number;
  /** 外发次数（未获准外发 ⇒ 恒为 0）。 */
  externalDeliveryCount: number;
  alertNotifiedAt: string | null;
  recoveryNotifiedAt: string | null;
}

export interface OpsHealthNotification {
  approvedChannels: string[];
  externalDeliveryCount: number;
}

export interface OpsHealthReport {
  generatedAt: string;
  mode: OpsHealthMode;
  siteStatus: OpsHealthStatus;
  /** 异常但不判全站故障的可选组件。 */
  degradedOptional: string[];
  probes: OpsHealthProbe[];
  episodes: OpsHealthEpisode[];
  notification: OpsHealthNotification;
}
