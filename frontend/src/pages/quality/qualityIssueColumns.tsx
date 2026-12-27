/**
 * GOV-01 · 质量联查台账的**列定义**（从面板拆出，保持组件文件 ≤ 800 行）。
 *
 * 每一列都有中文提示（《界面可用性与可理解性规范》§2.3），
 * 枚举（严重度 / 状态 / 扫描状态 / 事件类型）经 `qualityEnumLabel` 中文化。
 */

import type { ReactNode } from "react";
import { Button, Space, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import {
  formatQualityTimestamp,
  qualityEnumLabel,
} from "./GovernanceQualityIssueDetail";
import type {
  GovQualityIssue,
  GovQualityIssueEvent,
  GovQualityScanBatch,
} from "../../types/governanceQuality";

export type Translate = (
  key: string,
  vars?: Readonly<Record<string, string | number | boolean>>,
) => string;

const ISSUE_STATUS_COLOR: Record<string, string> = {
  OPEN: "red",
  IN_PROGRESS: "blue",
  RESOLVED: "cyan",
  CLOSED: "green",
};

const SEVERITY_COLOR: Record<string, string> = {
  HIGH: "red",
  MEDIUM: "orange",
  LOW: "blue",
  INFO: "default",
};

function columnTitle(t: Translate, labelKey: string, hintKey: string): ReactNode {
  return (
    <Tooltip title={t(hintKey)}>
      <span>{t(labelKey)}</span>
    </Tooltip>
  );
}

export interface IssueColumnHandlers {
  isAdmin: boolean;
  onOpenDetail: (issueId: number) => void;
  onNavigate: (path: string) => void;
  onShowEvents: (issue: GovQualityIssue) => void;
  onAcknowledge: (issue: GovQualityIssue) => void;
  onResolve: (issue: GovQualityIssue) => void;
  onRecheck: (issue: GovQualityIssue) => void;
}

/** 问题台账列（状态 / 严重度中文，动作带一句话说明）。 */
export function buildIssueColumns(
  t: Translate,
  handlers: IssueColumnHandlers,
): ColumnsType<GovQualityIssue> {
  return [
    {
      title: columnTitle(
        t,
        "governanceQuality.column.category",
        "governanceQuality.columnHint.category",
      ),
      dataIndex: "categoryTitle",
      key: "categoryTitle",
      render: (value: string, row: GovQualityIssue) => (
        <Space direction="vertical" size={0}>
          <span>{value || row.category}</span>
          <Tag style={{ marginInlineEnd: 0 }}>{row.ruleKey}</Tag>
        </Space>
      ),
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.object",
        "governanceQuality.columnHint.object",
      ),
      dataIndex: "objectKey",
      key: "objectKey",
      render: (value: string, row: GovQualityIssue) => (
        <Space direction="vertical" size={0}>
          <span>{value}</span>
          <span style={{ fontSize: 12, color: "rgba(0,0,0,0.45)" }}>
            {row.versionKey}
          </span>
        </Space>
      ),
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.severity",
        "governanceQuality.columnHint.severity",
      ),
      dataIndex: "severity",
      key: "severity",
      width: 96,
      render: (value: string) => (
        <Tag color={SEVERITY_COLOR[value] ?? "default"}>
          {qualityEnumLabel(t, "severity", value)}
        </Tag>
      ),
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.status",
        "governanceQuality.columnHint.status",
      ),
      dataIndex: "status",
      key: "status",
      width: 110,
      render: (value: string) => (
        <Tag color={ISSUE_STATUS_COLOR[value] ?? "default"}>
          {qualityEnumLabel(t, "issueStatus", value)}
        </Tag>
      ),
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.owner",
        "governanceQuality.columnHint.owner",
      ),
      dataIndex: "owner",
      key: "owner",
      width: 150,
      render: (value: string | null, row: GovQualityIssue) => (
        <Space direction="vertical" size={0}>
          <span>{value ?? t("governanceQuality.unassigned")}</span>
          <span style={{ fontSize: 12, color: "rgba(0,0,0,0.45)" }}>
            {row.responsibleUser ?? t("governanceQuality.unassigned")}
          </span>
        </Space>
      ),
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.hitCount",
        "governanceQuality.columnHint.hitCount",
      ),
      dataIndex: "occurrenceCount",
      key: "occurrenceCount",
      width: 90,
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.lastSeen",
        "governanceQuality.columnHint.lastSeen",
      ),
      dataIndex: "lastSeenAt",
      key: "lastSeenAt",
      width: 170,
      render: (value: string) => formatQualityTimestamp(value),
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.actions",
        "governanceQuality.columnHint.actions",
      ),
      key: "actions",
      width: 300,
      render: (_value: unknown, row: GovQualityIssue) => (
        <Space wrap size={4}>
          <Button
            size="small"
            onClick={() => handlers.onOpenDetail(row.id)}
            data-testid={`govq-detail-${row.id}`}
            title={t("governanceQuality.actionHint.detail")}
          >
            {t("governanceQuality.action.detail")}
          </Button>
          {row.maintenancePath ? (
            <Button
              size="small"
              onClick={() => handlers.onNavigate(row.maintenancePath)}
              data-testid={`govq-maintenance-${row.id}`}
              title={t("governanceQuality.actionHint.maintenance")}
            >
              {t("governanceQuality.action.maintenance")}
            </Button>
          ) : null}
          <Button
            size="small"
            onClick={() => handlers.onShowEvents(row)}
            data-testid={`govq-events-${row.id}`}
            title={t("governanceQuality.actionHint.events")}
          >
            {t("governanceQuality.action.events")}
          </Button>
          {handlers.isAdmin ? (
            <>
              <Button
                size="small"
                onClick={() => handlers.onAcknowledge(row)}
                title={t("governanceQuality.actionHint.acknowledge")}
              >
                {t("governanceQuality.action.acknowledge")}
              </Button>
              <Button
                size="small"
                onClick={() => handlers.onResolve(row)}
                title={t("governanceQuality.actionHint.resolve")}
              >
                {t("governanceQuality.action.resolve")}
              </Button>
              <Button
                size="small"
                onClick={() => handlers.onRecheck(row)}
                title={t("governanceQuality.actionHint.recheck")}
              >
                {t("governanceQuality.action.recheck")}
              </Button>
            </>
          ) : null}
        </Space>
      ),
    },
  ];
}

/** 扫描批次列（状态中文）。 */
export function buildBatchColumns(t: Translate): ColumnsType<GovQualityScanBatch> {
  return [
    {
      title: columnTitle(
        t,
        "governanceQuality.column.batchNo",
        "governanceQuality.columnHint.batchNo",
      ),
      dataIndex: "batchNo",
      key: "batchNo",
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.actor",
        "governanceQuality.columnHint.actor",
      ),
      dataIndex: "actor",
      key: "actor",
      width: 140,
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.startedAt",
        "governanceQuality.columnHint.startedAt",
      ),
      dataIndex: "startedAt",
      key: "startedAt",
      width: 180,
      render: (value: string) => formatQualityTimestamp(value),
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.status",
        "governanceQuality.columnHint.status",
      ),
      dataIndex: "status",
      key: "status",
      width: 110,
      render: (value: string) => (
        <Tag>{qualityEnumLabel(t, "scanStatus", value)}</Tag>
      ),
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.counts",
        "governanceQuality.columnHint.counts",
      ),
      key: "counts",
      render: (_value: unknown, row: GovQualityScanBatch) => {
        const counts = row.issueCounts ?? {};
        return (
          <span>
            {`+${counts.created ?? 0} / ↻${counts.refreshed ?? 0} / ✓${counts.closed ?? 0} / ↺${counts.reopened ?? 0}`}
          </span>
        );
      },
    },
  ];
}

/** 问题状态流水列（事件类型中文）。 */
export function buildEventColumns(
  t: Translate,
): ColumnsType<GovQualityIssueEvent> {
  return [
    {
      title: columnTitle(
        t,
        "governanceQuality.column.eventType",
        "governanceQuality.columnHint.eventType",
      ),
      dataIndex: "eventType",
      key: "eventType",
      render: (value: string) => qualityEnumLabel(t, "eventType", value),
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.batchNo",
        "governanceQuality.columnHint.batchNo",
      ),
      dataIndex: "batchNo",
      key: "batchNo",
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.actor",
        "governanceQuality.columnHint.actor",
      ),
      dataIndex: "actor",
      key: "actor",
    },
    {
      title: columnTitle(
        t,
        "governanceQuality.column.createdAt",
        "governanceQuality.columnHint.createdAt",
      ),
      dataIndex: "createdTime",
      key: "createdTime",
      render: (value: string) => formatQualityTimestamp(value),
    },
  ];
}
