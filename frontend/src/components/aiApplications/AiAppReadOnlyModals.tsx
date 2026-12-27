/** AI 应用详情 · **只读弹窗**（版本差异 / 操作历史）。
 *
 * 规范 §2.3：表格每一列都要有「这一列是什么」的说明；
 * 规范 §1.2 / §1.3：清单字段路径保留原键 + 中文解释，载荷原文配说明。
 *
 * ⚠️ 单独成文件：`AiApplicationDetailPanel.tsx` 已接近 800 行上限。
 */
import { Button, Empty, Modal, Select, Space, Table, Tag, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { auditActionLabel, auditEventLabel, manifestPathLabel, type Translate } from "./aiAppLabels";
import type {
  AiApplicationAuditEntry,
  AiApplicationVersionDiff,
} from "../../types/aiApplications";

export interface AiAppReadOnlyModalsProps {
  t: Translate;
  versionOptions: { value: number; label: string }[];
  fromVersionNo: number | null;
  toVersionNo: number | null;
  onFromVersionChange: (value: number) => void;
  onToVersionChange: (value: number) => void;
  diffOpen: boolean;
  diffLoading: boolean;
  diff: AiApplicationVersionDiff | null;
  onOpenDiff: () => void;
  onCloseDiff: () => void;
  historyOpen: boolean;
  historyLoading: boolean;
  historyRows: AiApplicationAuditEntry[];
  onCloseHistory: () => void;
}

/** 表头带「这一列是什么」的说明（规范 §2.3）。 */
function header(title: string, hint: string) {
  return (
    <Tooltip title={hint}>
      <span data-hint={hint}>{title}</span>
    </Tooltip>
  );
}

/** 载荷原文的可读展示（`undefined` ⇒ 占位符）。 */
function formatValue(value: unknown): string {
  if (value === undefined) return "—";
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

export default function AiAppReadOnlyModals({
  t,
  versionOptions,
  fromVersionNo,
  toVersionNo,
  onFromVersionChange,
  onToVersionChange,
  diffOpen,
  diffLoading,
  diff,
  onOpenDiff,
  onCloseDiff,
  historyOpen,
  historyLoading,
  historyRows,
  onCloseHistory,
}: AiAppReadOnlyModalsProps) {
  const diffColumns: ColumnsType<AiApplicationVersionDiff["changes"][number]> = [
    {
      title: header(t("aiApplications.diffPath"), t("aiApplications.columnHints.diffPath")),
      dataIndex: "path",
      // ⚠️ 保留原键（便于反查清单）**并**给出中文解释（规范 §1.2 / §1.3）。
      render: (value: string) => `${manifestPathLabel(t, value)}（${value}）`,
    },
    {
      title: header(t("aiApplications.diffBefore"), t("aiApplications.columnHints.diffBefore")),
      dataIndex: "before",
      render: (value: unknown) => formatValue(value),
    },
    {
      title: header(t("aiApplications.diffAfter"), t("aiApplications.columnHints.diffAfter")),
      dataIndex: "after",
      render: (value: unknown) => formatValue(value),
    },
  ];

  const historyColumns: ColumnsType<AiApplicationAuditEntry> = [
    {
      title: header(t("aiApplications.historyTime"), t("aiApplications.columnHints.historyTime")),
      dataIndex: "createdAt",
    },
    {
      title: header(t("aiApplications.historyAction"), t("aiApplications.columnHints.historyAction")),
      dataIndex: "action",
      // ⚠️ 审计动作原本直接显示 `published` 等裸英文 ⇒ 走 i18n 标签。
      render: (value: string) => <Tag>{auditActionLabel(t, value)}</Tag>,
    },
    {
      title: header(t("aiApplications.historyActor"), t("aiApplications.columnHints.historyActor")),
      dataIndex: "actor",
    },
    {
      title: header(t("aiApplications.historyEvent"), t("aiApplications.columnHints.historyEvent")),
      dataIndex: "eventType",
      render: (value: string) => (
        <Typography.Text type="secondary">{auditEventLabel(t, value)}</Typography.Text>
      ),
    },
  ];

  return (
    <>
      <Modal
        open={diffOpen}
        width={760}
        title={t("aiApplications.diffTitle")}
        footer={null}
        onCancel={onCloseDiff}
      >
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          <Typography.Text type="secondary">
            {t("aiApplications.diffHint")}
          </Typography.Text>
          <Space wrap>
            <Select<number>
              aria-label={t("aiApplications.fromVersion")}
              style={{ width: 120 }}
              value={fromVersionNo ?? undefined}
              options={versionOptions}
              onChange={onFromVersionChange}
            />
            <Typography.Text>→</Typography.Text>
            <Select<number>
              aria-label={t("aiApplications.toVersion")}
              style={{ width: 120 }}
              value={toVersionNo ?? undefined}
              options={versionOptions}
              onChange={onToVersionChange}
            />
            <Button size="small" loading={diffLoading} onClick={onOpenDiff}>
              {t("aiApplications.compare")}
            </Button>
          </Space>
          {diff && diff.changes.length === 0 ? (
            <Empty description={t("aiApplications.diffEmpty")} />
          ) : null}
          {diff && diff.changes.length > 0 ? (
            <Table
              rowKey={(row) => row.path}
              size="small"
              pagination={false}
              scroll={{ x: 620 }}
              columns={diffColumns}
              dataSource={diff.changes}
            />
          ) : null}
        </Space>
      </Modal>

      <Modal
        open={historyOpen}
        width={760}
        title={t("aiApplications.historyTitle")}
        footer={null}
        onCancel={onCloseHistory}
      >
        <Table<AiApplicationAuditEntry>
          rowKey="id"
          size="small"
          loading={historyLoading}
          pagination={false}
          scroll={{ x: 620 }}
          columns={historyColumns}
          dataSource={historyRows}
          locale={{
            emptyText: <Empty description={t("aiApplications.historyEmpty")} />,
          }}
        />
      </Modal>
    </>
  );
}
