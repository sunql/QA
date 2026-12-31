/** 文档↔本体自动关联待复核确认页（批 1 Task 1.3 的 admin 前端面）。
 *
 * 业务：Worker 发布文档后自动抽取「这篇文档讲哪些本体对象」。高置信（≥0.85）
 * 直接写生效关联；低置信进入本页的待复核队列，admin 逐条接受/否决。
 *
 * 口径：
 * - 列表整组 admin-only（后端 `getAdminOnlyActor`）⇒ 非 admin 得 403，行内提示；
 * - 列表是纯数组（后端 `response_model=list[...]`），无服务端分页 ⇒ 用仓库
 *   通用分页模板做客户端分页；
 * - 置信度视觉：≥0.85 绿（可直接自动转正的档位）/ <0.85 橙（需人工判断）。
 */

import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Card, Select, Space, Table, Tag, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "../i18n";
import PageHeader from "../components/layout/PageHeader";
import { useAuthStore } from "../stores/authStore";
import {
  listDocumentRelationCandidates,
  reviewDocumentRelationCandidate,
} from "../api/documentRelationsReview";
import type {
  DocumentRelationCandidate,
  DocumentRelationCandidateStatus,
} from "../api/documentRelationsReview";
import { statusOf } from "../api/document";
import { useTablePagination } from "../utils/useTablePagination";

const { Text } = Typography;

/** 与后端 `AUTO_RELATION_THRESHOLD` 一致：≥0.85 = 可自动转正档位。 */
const HIGH_CONFIDENCE_THRESHOLD = 0.85;

const STATUS_ORDER: readonly DocumentRelationCandidateStatus[] = [
  "PENDING",
  "ACCEPTED",
  "REJECTED",
];

const STATUS_COLOR: Record<DocumentRelationCandidateStatus, string> = {
  PENDING: "warning",
  ACCEPTED: "success",
  REJECTED: "error",
};

/** 403 = 非 admin 正常访问 ⇒ 行内提示，不弹全局 toast。 */
const HTTP_FORBIDDEN = 403;

const EM_DASH = "—";

/** 各列固定宽度合计（160+150+260+170+110+320+130+170）⇒ 容器窄时横向滚动，
 *  不让「对象」列被 reason 长文本挤成竖排单字符。 */
const TABLE_SCROLL_X = 1470;

function formatConfidence(value: number): string {
  return value.toFixed(2);
}

export default function DocumentRelationReviewPage() {
  const { t } = useTranslation();
  const user = useAuthStore((state) => state.user);
  const isAdmin = (user?.roles ?? []).includes("admin");

  const [rows, setRows] = useState<DocumentRelationCandidate[]>([]);
  const [statusFilter, setStatusFilter] = useState<
    DocumentRelationCandidateStatus | undefined
  >("PENDING");
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reviewingId, setReviewingId] = useState<number | null>(null);

  const { pagination } = useTablePagination();

  const load = useCallback(async (): Promise<void> => {
    setLoading(true);
    try {
      const data = await listDocumentRelationCandidates(statusFilter);
      setRows(data);
      setLoadError(null);
    } catch (error: unknown) {
      setRows([]);
      setLoadError(
        statusOf(error) === HTTP_FORBIDDEN
          ? t("documentRelationReview.forbidden")
          : t("documentRelationReview.loadFailed"),
      );
    } finally {
      setLoading(false);
    }
  }, [statusFilter, t]);

  useEffect(() => {
    void load();
  }, [load]);

  const review = async (
    row: DocumentRelationCandidate,
    accept: boolean,
  ): Promise<void> => {
    setReviewingId(row.id);
    try {
      await reviewDocumentRelationCandidate(row.id, accept);
      message.success(t("documentRelationReview.reviewed"));
      await load();
    } catch {
      // handled by interceptor（403/网络错误已提示；本页只保持旧列表）
    } finally {
      setReviewingId(null);
    }
  };

  const columns: ColumnsType<DocumentRelationCandidate> = [
    {
      title: t("documentRelationReview.documentId"),
      dataIndex: "documentId",
      width: 160,
    },
    {
      title: t("documentRelationReview.entityType"),
      dataIndex: "entityType",
      width: 150,
    },
    {
      title: t("documentRelationReview.entityKey"),
      dataIndex: "entityKey",
      width: 260,
      ellipsis: true,
      render: (value: string) => <Text title={value}>{value}</Text>,
    },
    {
      title: t("documentRelationReview.relationType"),
      dataIndex: "relationType",
      width: 170,
    },
    {
      title: t("documentRelationReview.confidence"),
      dataIndex: "confidence",
      width: 110,
      render: (value: number) => (
        <Tag color={value >= HIGH_CONFIDENCE_THRESHOLD ? "green" : "orange"}>
          {formatConfidence(value)}
        </Tag>
      ),
    },
    {
      title: t("documentRelationReview.reason"),
      dataIndex: "reason",
      width: 320,
      ellipsis: true,
      render: (value: string | null) => (
        <span title={value ?? undefined}>{value ?? EM_DASH}</span>
      ),
    },
    {
      title: t("documentRelationReview.status"),
      dataIndex: "status",
      width: 130,
      render: (value: DocumentRelationCandidateStatus) => (
        <Tag color={STATUS_COLOR[value] ?? "default"}>{value}</Tag>
      ),
    },
  ];

  // 操作列仅 admin 可见；已终态的行不再给按钮（后端终态不可逆 ⇒ 409）。
  if (isAdmin) {
    columns.push({
      title: t("documentRelationReview.actions"),
      width: 170,
      render: (_, row) =>
        row.status === "PENDING" ? (
          <Space wrap>
            <Button
              size="small"
              type="primary"
              loading={reviewingId === row.id}
              onClick={() => void review(row, true)}
            >
              {t("documentRelationReview.accept")}
            </Button>
            <Button
              size="small"
              danger
              loading={reviewingId === row.id}
              onClick={() => void review(row, false)}
            >
              {t("documentRelationReview.reject")}
            </Button>
          </Space>
        ) : (
          EM_DASH
        ),
    });
  }

  return (
    <div>
      <PageHeader title={t("documentRelationReview.title")} />

      {loadError && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={loadError}
        />
      )}

      <Card size="small" style={{ marginBottom: 16 }}>
        <Space wrap>
          <Select
            style={{ width: 220 }}
            value={statusFilter ?? ""}
            onChange={(value: string) =>
              setStatusFilter(
                value === ""
                  ? undefined
                  : (value as DocumentRelationCandidateStatus),
              )
            }
            options={[
              { value: "", label: t("documentRelationReview.allStatuses") },
              ...STATUS_ORDER.map((status) => ({ value: status, label: status })),
            ]}
          />
          <Button onClick={() => void load()}>{t("common.refresh")}</Button>
        </Space>
      </Card>

      <Table
        rowKey="id"
        size="small"
        loading={loading}
        dataSource={rows}
        columns={columns}
        pagination={pagination}
        scroll={{ x: TABLE_SCROLL_X }}
      />
    </div>
  );
}
