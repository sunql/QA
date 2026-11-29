/** 文档版本历史抽屉（批 1）。
 *
 * 打开时拉一次 `GET /documents/{catalogId}/versions`（version_no 降序），
 * 展示 现行 / 处理中 / 已被替换 三态；不轮询，需要最新状态时点「刷新」。
 */

import { useCallback, useEffect, useState } from "react";
import { Button, Drawer, Space, Table, Tag, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { ReloadOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import {
  listDocumentVersions,
  pickErrorMessage,
  type DocumentVersionRow,
  type DocumentVersionStatus,
} from "../../api/document";

/** 版本状态 → 标签颜色 / 中文。 */
const VERSION_STATUS_TAG: Record<DocumentVersionStatus, { color: string; label: string }> = {
  PUBLISHED: { color: "green", label: "现行" },
  PENDING: { color: "blue", label: "处理中" },
  SUPERSEDED: { color: "default", label: "已被替换" },
};

const BYTE_PER_KB = 1024;
const BYTE_PER_MB = 1024 * 1024;
/** 版本标签最大长度（与后端契约一致）。 */
const VERSION_LABEL_MAX_LEN = 20;

/** 字节数 → 人读文件大小（null / 非法值显示 —）。 */
export function formatFileSize(bytes: number | null): string {
  if (bytes == null || !Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < BYTE_PER_KB) return `${bytes} B`;
  if (bytes < BYTE_PER_MB) return `${(bytes / BYTE_PER_KB).toFixed(1)} KB`;
  return `${(bytes / BYTE_PER_MB).toFixed(1)} MB`;
}

function formatDate(value: string | null): string {
  if (!value) return "—";
  const parsed = dayjs(value);
  return parsed.isValid() ? parsed.format("YYYY-MM-DD") : value;
}

function formatDateTime(value: string | null): string {
  if (!value) return "—";
  const parsed = dayjs(value);
  return parsed.isValid() ? parsed.format("YYYY-MM-DD HH:mm") : value;
}

export interface DocumentVersionDrawerProps {
  open: boolean;
  /** 目标文档目录 id；null = 未选择（不发请求）。 */
  catalogId: number | null;
  /** 文档名称（抽屉标题用）。 */
  documentName?: string | null;
  onClose: () => void;
}

const COLUMNS: ColumnsType<DocumentVersionRow> = [
  { title: "版本号", dataIndex: "versionNo", width: 80 },
  {
    title: "版本标签",
    dataIndex: "versionLabel",
    width: 140,
    ellipsis: true,
  },
  {
    title: "状态",
    dataIndex: "status",
    width: 110,
    render: (status: DocumentVersionStatus) => {
      const tag = VERSION_STATUS_TAG[status] ?? { color: "default", label: status };
      return <Tag color={tag.color}>{tag.label}</Tag>;
    },
  },
  {
    title: "文件大小",
    dataIndex: "fileSize",
    width: 100,
    render: (size: number | null) => formatFileSize(size),
  },
  {
    title: "生效日期",
    dataIndex: "effectiveAt",
    width: 110,
    render: (value: string | null) => formatDate(value),
  },
  {
    title: "创建人",
    dataIndex: "createdBy",
    width: 110,
    render: (value: string | null) => value ?? "—",
  },
  {
    title: "创建时间",
    dataIndex: "createdAt",
    width: 160,
    render: (value: string | null) => formatDateTime(value),
  },
];

export default function DocumentVersionDrawer({
  open,
  catalogId,
  documentName,
  onClose,
}: DocumentVersionDrawerProps) {
  const [rows, setRows] = useState<DocumentVersionRow[]>([]);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (catalogId == null) {
      setRows([]);
      return;
    }
    setLoading(true);
    try {
      setRows(await listDocumentVersions(catalogId));
    } catch (error: unknown) {
      setRows([]);
      void message.error(pickErrorMessage(error) ?? "加载版本历史失败");
    } finally {
      setLoading(false);
    }
  }, [catalogId]);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  const title = documentName ? `版本历史：${documentName}` : "版本历史";

  return (
    <Drawer
      title={title}
      open={open}
      onClose={onClose}
      width={720}
      destroyOnHidden
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => void load()} loading={loading}>
            刷新
          </Button>
        </Space>
      }
    >
      <Table
        rowKey="id"
        size="small"
        loading={loading}
        dataSource={rows}
        columns={COLUMNS}
        pagination={false}
        scroll={{ x: 820 }}
        locale={{ emptyText: "暂无版本记录" }}
      />
      <div style={{ marginTop: 8, color: "#888", fontSize: 12 }}>
        版本标签最长 {VERSION_LABEL_MAX_LEN} 字符；「处理中」表示后台正在解析 / 索引，
        成功后才切换为现行版本。
      </div>
    </Drawer>
  );
}
