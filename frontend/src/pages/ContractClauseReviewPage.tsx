/** 合同条款候选复核页（批 4a 图谱试点 Task 7）。
 *
 * 业务：LLM 从合同里抽出的条款候选**只是未确认结论**，admin 在这里逐条
 * 确认（ACCEPT，发布入图）或拒绝（REJECT，永不入图）。列表整组 admin-only
 * （后端 `requireAdmin`）⇒ 非 admin 得 403，本页显示行内无权限提示。
 *
 * 口径：
 * - 状态五态过滤 + 服务端分页（`useTablePagination({ serverTotal })`，仓库模板）；
 * - 锚点跳原文**直调** `/source?versionId=`（3b 尾项教训：`/preview` 的 302 会丢
 *   query ⇒ 静默返回当前版）。业务编号来自 `evidenceRefs[0].documentId`，
 *   该值由后端抽取时写入（候选行顶层只有自增 `catalogId`）。
 */

import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "../i18n";
import PageHeader from "../components/layout/PageHeader";
import { useAuthStore } from "../stores/authStore";
import { fetchDocumentSource, statusOf } from "../api/document";
import { listContractClauses, reviewContractClause } from "../api/contractClauses";
import type {
  ContractClauseCandidate,
  ContractClauseDecision,
  ContractClauseStatus,
} from "../types/contractClause";
import { useTablePagination } from "../utils/useTablePagination";

const { Text } = Typography;

/** 五态展示顺序（与后端 CHECK 词表一致）。 */
const STATUS_ORDER: readonly ContractClauseStatus[] = [
  "CANDIDATE",
  "NEEDS_EVIDENCE",
  "ACCEPTED",
  "REJECTED",
  "MERGED",
];

const STATUS_COLOR: Record<ContractClauseStatus, string> = {
  CANDIDATE: "default",
  NEEDS_EVIDENCE: "warning",
  ACCEPTED: "success",
  REJECTED: "error",
  MERGED: "processing",
};

/** 403 = 非 admin 正常访问（后端整组 admin-only）⇒ 行内提示，不弹全局 toast。 */
const HTTP_FORBIDDEN = 403;

/** blob URL 延迟回收窗口（与 DocumentQaCitationList / DocumentsPage 同口径）。 */
const BLOB_REVOKE_DELAY_MS = 60_000;

const EM_DASH = "—";

interface ReviewTarget {
  row: ContractClauseCandidate;
  decision: ContractClauseDecision;
}

/** 页码展示：「第 N 页」；无页概念（null）显示破折号。 */
function formatPageNumber(
  pageNumber: number | null,
  pageLabel: (page: number) => string,
): string {
  return typeof pageNumber === "number" ? pageLabel(pageNumber) : EM_DASH;
}

/** 置信度：两位小数；模型未给（null）显示破折号。 */
function formatConfidence(value: number | null): string {
  return value === null ? EM_DASH : value.toFixed(2);
}

export default function ContractClauseReviewPage() {
  const { t } = useTranslation();
  const user = useAuthStore((state) => state.user);
  const isAdmin = (user?.roles ?? []).includes("admin");

  const [rows, setRows] = useState<ContractClauseCandidate[]>([]);
  const [total, setTotal] = useState(0);
  const [statusFilter, setStatusFilter] = useState<ContractClauseStatus | undefined>();
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [target, setTarget] = useState<ReviewTarget | null>(null);
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // 服务端分页：limit/offset 由模板 state 计算，total 来自后端信封。
  const { pagination, setPage, state } = useTablePagination({ serverTotal: total });
  const limit = state.pageSize;
  const offset = (state.current - 1) * state.pageSize;

  const load = useCallback(async (): Promise<void> => {
    setLoading(true);
    try {
      const page = await listContractClauses({ status: statusFilter, limit, offset });
      setRows(page.rows);
      setTotal(page.total);
      setLoadError(null);
    } catch (error: unknown) {
      setRows([]);
      setTotal(0);
      setLoadError(
        statusOf(error) === HTTP_FORBIDDEN
          ? t("contractClauses.forbidden")
          : t("contractClauses.loadFailed"),
      );
    } finally {
      setLoading(false);
    }
  }, [statusFilter, limit, offset, t]);

  useEffect(() => {
    void load();
  }, [load]);

  /** 打开候选原文：业务编号来自 evidenceRefs，取不到再退回数字 catalogId（/source 也认）。 */
  const openSource = useCallback(async (row: ContractClauseCandidate): Promise<void> => {
    const evidence = row.evidenceRefs[0];
    const documentKey = evidence?.documentId ?? row.catalogId;
    const versionId = evidence?.versionId ?? row.versionId;
    try {
      const { url, filename, revoke } = await fetchDocumentSource(
        documentKey,
        "inline",
        versionId,
      );
      const opened = window.open(url, "_blank");
      if (!opened) {
        // 弹窗被拦 ⇒ 退化成下载（与 DocumentQaCitationList 同口径）。
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = filename;
        anchor.click();
      }
      window.setTimeout(() => revoke(), BLOB_REVOKE_DELAY_MS);
    } catch {
      // handled by interceptor
    }
  }, []);

  const openReview = (row: ContractClauseCandidate, decision: ContractClauseDecision): void => {
    setTarget({ row, decision });
    setNote("");
  };

  const closeReview = (): void => {
    setTarget(null);
    setNote("");
  };

  const submitReview = async (): Promise<void> => {
    if (!target) return;
    setSubmitting(true);
    try {
      await reviewContractClause(target.row.id, {
        decision: target.decision,
        note: note.trim() || null,
      });
      message.success(t("contractClauses.reviewed"));
      closeReview();
      await load();
    } catch {
      // handled by interceptor
    } finally {
      setSubmitting(false);
    }
  };

  const baseColumns: ColumnsType<ContractClauseCandidate> = [
    {
      title: t("contractClauses.clauseNo"),
      dataIndex: "clauseNo",
      width: 100,
      render: (value: string | null) => value ?? EM_DASH,
    },
    {
      title: t("contractClauses.clauseTitle"),
      dataIndex: "title",
      render: (value: string) => <Text>{value}</Text>,
    },
    {
      title: t("contractClauses.clauseType"),
      dataIndex: "clauseType",
      width: 130,
    },
    {
      title: t("contractClauses.pageNumber"),
      dataIndex: "pageNumber",
      width: 100,
      render: (value: number | null) =>
        formatPageNumber(value, (page) => t("contractClauses.pageLabel", { page })),
    },
    {
      title: t("contractClauses.confidence"),
      dataIndex: "confidence",
      width: 100,
      render: (value: number | null) => formatConfidence(value),
    },
    {
      title: t("contractClauses.status"),
      dataIndex: "status",
      width: 140,
      render: (value: ContractClauseStatus) => (
        <Tag color={STATUS_COLOR[value] ?? "default"}>{value}</Tag>
      ),
    },
    {
      title: t("contractClauses.reviewedBy"),
      dataIndex: "reviewedBy",
      width: 130,
      render: (value: string | null) => value ?? EM_DASH,
    },
    {
      title: t("contractClauses.source"),
      width: 110,
      render: (_, row) => (
        <Button size="small" onClick={() => void openSource(row)}>
          {t("contractClauses.openSource")}
        </Button>
      ),
    },
  ];

  // 操作列仅 admin 可见（非 admin 连按钮都不渲染，不只是 disabled）。
  const actionColumns: ColumnsType<ContractClauseCandidate> = isAdmin
    ? [
        {
          title: t("contractClauses.actions"),
          width: 170,
          render: (_, row) => (
            <Space wrap>
              <Button
                size="small"
                type="primary"
                onClick={() => openReview(row, "ACCEPT")}
              >
                {t("contractClauses.accept")}
              </Button>
              <Button size="small" danger onClick={() => openReview(row, "REJECT")}>
                {t("contractClauses.reject")}
              </Button>
            </Space>
          ),
        },
      ]
    : [];

  const columns = [...baseColumns, ...actionColumns];

  return (
    <div>
      <PageHeader title={t("contractClauses.title")} />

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
            onChange={(value: string) => {
              setStatusFilter(value === "" ? undefined : (value as ContractClauseStatus));
              setPage(1);
            }}
            options={[
              { value: "", label: t("contractClauses.allStatuses") },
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
      />

      <Modal
        title={
          target?.decision === "REJECT"
            ? t("contractClauses.rejectTitle")
            : t("contractClauses.acceptTitle")
        }
        open={target !== null}
        onCancel={closeReview}
        onOk={() => void submitReview()}
        confirmLoading={submitting}
        okText={
          target?.decision === "REJECT"
            ? t("contractClauses.submitReject")
            : t("contractClauses.submitAccept")
        }
        okButtonProps={{ danger: target?.decision === "REJECT" }}
        cancelText={t("common.cancel")}
        destroyOnHidden
      >
        <Space direction="vertical" size="small" style={{ width: "100%" }}>
          <Text type="secondary">
            {target?.row.clauseNo ?? EM_DASH} · {target?.row.title ?? EM_DASH}
          </Text>
          <Input.TextArea
            rows={3}
            value={note}
            placeholder={t("contractClauses.notePlaceholder")}
            onChange={(event) => setNote(event.target.value)}
          />
        </Space>
      </Modal>
    </div>
  );
}
