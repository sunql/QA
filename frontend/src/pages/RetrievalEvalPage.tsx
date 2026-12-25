/** A5 检索评估只读页。
 *
 * - 列表：最近 N 次运行（`run_at` 倒序），五项指标百分比 + 通过/未达标标签
 * - 详情抽屉：元信息 + 指标实际值/门槛（未达标红色）+ 失败用例 id
 * - 对比抽屉：勾选恰好两次运行，展示 `delta = b − a`（正绿 / 负红 / 零中性）
 *
 * 只读页：不提供任何写操作；数据由 `scripts.eval.run_eval` 落表。
 */

import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Space, Table, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import type { TableRowSelection } from "antd/es/table/interface";
import { ReloadOutlined } from "@ant-design/icons";
import { useTranslation } from "../i18n";
import { pickErrorMessage } from "../api/document";
import {
  compareRetrievalEvals,
  getRetrievalEval,
  listRetrievalEvals,
  type RetrievalEvalCompare,
  type RetrievalEvalRow,
} from "../api/retrievalEval";
import {
  PassedTag,
  formatDateTime,
  formatPercent,
} from "../utils/retrievalEvalFormat";
import {
  RetrievalEvalCompareDrawer,
  RetrievalEvalDetailDrawer,
} from "../components/retrievalEval/RetrievalEvalDrawers";
import OpsFeedbackPanel from "../components/ops/OpsFeedbackPanel";

/** 对比只允许恰好两次运行。 */
const MAX_COMPARE_ROWS = 2;

/** git_sha 列展示的短哈希长度。 */
const SHORT_SHA_LEN = 12;

/**
 * 勾选的两行按 `runAt` 排序：**旧的 = a（基准），新的 = b（新运行）**。
 *
 * 列表是 run_at 降序，若按勾选顺序取 a/b，用户先点最新行就会把 a/b 语义
 * 翻转 —— 真实改善会显示成红色负 delta。这里用 runAt 归一方向。
 */
export function orderComparePair(
  rows: RetrievalEvalRow[],
  selectedIds: number[],
): [number, number] | null {
  const selected = selectedIds
    .map((id) => rows.find((row) => row.id === id))
    .filter((row): row is RetrievalEvalRow => row !== undefined);
  if (selected.length !== MAX_COMPARE_ROWS) return null;
  const atA = Date.parse(selected[0].runAt);
  const atB = Date.parse(selected[1].runAt);
  // NaN（非法时间）时保持勾选顺序，避免比较结果为 false 造成意外翻转。
  const aIsOlder = Number.isFinite(atA) && Number.isFinite(atB) ? atA <= atB : true;
  return aIsOlder
    ? [selected[0].id, selected[1].id]
    : [selected[1].id, selected[0].id];
}

export default function RetrievalEvalPage() {
  const { t } = useTranslation();

  const [rows, setRows] = useState<RetrievalEvalRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedKeys, setSelectedKeys] = useState<number[]>([]);
  const [detailId, setDetailId] = useState<number | null>(null);
  const [detail, setDetail] = useState<RetrievalEvalRow | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [compare, setCompare] = useState<RetrievalEvalCompare | null>(null);
  const [compareOpen, setCompareOpen] = useState(false);
  const [comparing, setComparing] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      setRows(await listRetrievalEvals());
    } catch (error: unknown) {
      setRows([]);
      setLoadError(pickErrorMessage(error) ?? t("retrievalEval.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const openDetail = useCallback(
    async (id: number) => {
      setDetailId(id);
      setDetail(null);
      setDetailLoading(true);
      try {
        setDetail(await getRetrievalEval(id));
      } catch (error: unknown) {
        setDetailId(null);
        void message.error(pickErrorMessage(error) ?? t("retrievalEval.loadFailed"));
      } finally {
        setDetailLoading(false);
      }
    },
    [t],
  );

  const closeDetail = useCallback(() => {
    setDetailId(null);
    setDetail(null);
  }, []);

  const handleCompare = useCallback(async () => {
    const pair = orderComparePair(rows, selectedKeys);
    if (!pair) return;
    const [a, b] = pair;
    setComparing(true);
    try {
      setCompare(await compareRetrievalEvals(a, b));
      setCompareOpen(true);
    } catch (error: unknown) {
      void message.error(pickErrorMessage(error) ?? t("retrievalEval.compareFailed"));
    } finally {
      setComparing(false);
    }
  }, [rows, selectedKeys, t]);

  const rowSelection: TableRowSelection<RetrievalEvalRow> = {
    selectedRowKeys: selectedKeys,
    onChange: (keys) => setSelectedKeys(keys.map((key) => Number(key))),
    getCheckboxProps: (record) => ({
      disabled:
        selectedKeys.length >= MAX_COMPARE_ROWS && !selectedKeys.includes(record.id),
    }),
  };

  const columns: ColumnsType<RetrievalEvalRow> = [
    {
      title: t("retrievalEval.runAt"),
      dataIndex: "runAt",
      width: 160,
      render: (value: string) => formatDateTime(value),
    },
    {
      title: t("retrievalEval.goldenVersion"),
      dataIndex: "goldenVersion",
      width: 150,
      ellipsis: true,
      render: (value: string | null) => value ?? "—",
    },
    {
      title: t("retrievalEval.gitSha"),
      dataIndex: "gitSha",
      width: 140,
      ellipsis: true,
      render: (value: string | null) =>
        value ? value.slice(0, SHORT_SHA_LEN) : "—",
    },
    {
      title: t("retrievalEval.metricNames.hitAt3"),
      key: "hitAt3",
      width: 90,
      render: (_: unknown, row: RetrievalEvalRow) => formatPercent(row.metrics.hitAt3),
    },
    {
      title: t("retrievalEval.metricNames.hitAt5"),
      key: "hitAt5",
      width: 90,
      render: (_: unknown, row: RetrievalEvalRow) => formatPercent(row.metrics.hitAt5),
    },
    {
      title: t("retrievalEval.metricNames.mrr"),
      key: "mrr",
      width: 90,
      render: (_: unknown, row: RetrievalEvalRow) => formatPercent(row.metrics.mrr),
    },
    {
      title: t("retrievalEval.metricNames.pageHitRate"),
      key: "pageHitRate",
      width: 110,
      render: (_: unknown, row: RetrievalEvalRow) =>
        formatPercent(row.metrics.pageHitRate),
    },
    {
      title: t("retrievalEval.metricNames.negativeRejectRate"),
      key: "negativeRejectRate",
      width: 130,
      render: (_: unknown, row: RetrievalEvalRow) =>
        formatPercent(row.metrics.negativeRejectRate),
    },
    {
      title: t("retrievalEval.status"),
      dataIndex: "passed",
      width: 100,
      render: (passed: boolean) => (
        <PassedTag
          passed={passed}
          label={t(passed ? "retrievalEval.passed" : "retrievalEval.failed")}
        />
      ),
    },
    {
      title: t("retrievalEval.actions"),
      key: "actions",
      width: 110,
      render: (_: unknown, row: RetrievalEvalRow) => (
        <Button size="small" onClick={() => void openDetail(row.id)}>
          {t("retrievalEval.viewDetail")}
        </Button>
      ),
    },
  ];

  return (
    <div>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: 16,
        }}
      >
        <Space>
          <strong>{t("retrievalEval.title")}</strong>
          <span style={{ color: "#888", fontSize: 12 }}>
            {t("retrievalEval.compareHint")}
          </span>
        </Space>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => void load()} loading={loading}>
            {t("common.refresh")}
          </Button>
          <Button
            type="primary"
            disabled={selectedKeys.length !== MAX_COMPARE_ROWS}
            loading={comparing}
            onClick={() => void handleCompare()}
          >
            {t("retrievalEval.compare")}
          </Button>
        </Space>
      </div>

      {loadError && (
        <Alert type="error" showIcon message={loadError} style={{ marginBottom: 16 }} />
      )}

      <Table<RetrievalEvalRow>
        rowKey="id"
        size="small"
        loading={loading}
        dataSource={rows}
        columns={columns}
        rowSelection={rowSelection}
        pagination={false}
        scroll={{ x: 1260 }}
        locale={{ emptyText: t("retrievalEval.empty") }}
      />

      <RetrievalEvalDetailDrawer
        open={detailId !== null}
        detail={detail}
        loading={detailLoading}
        onClose={closeDetail}
      />
      <RetrievalEvalCompareDrawer
        open={compareOpen}
        compare={compare}
        onClose={() => setCompareOpen(false)}
      />

      {/* OPS-01 · V1.5.1 D 线：反馈闭环（题目审批 / 争议裁定 / 正式分母）。 */}
      <div style={{ marginTop: 16 }}>
        <OpsFeedbackPanel />
      </div>
    </div>
  );
}
