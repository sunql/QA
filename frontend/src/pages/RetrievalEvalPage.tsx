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

/** 对比只允许恰好两次运行。 */
const MAX_COMPARE_ROWS = 2;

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
    if (selectedKeys.length !== MAX_COMPARE_ROWS) return;
    const [a, b] = selectedKeys;
    setComparing(true);
    try {
      setCompare(await compareRetrievalEvals(a, b));
      setCompareOpen(true);
    } catch (error: unknown) {
      void message.error(pickErrorMessage(error) ?? t("retrievalEval.compareFailed"));
    } finally {
      setComparing(false);
    }
  }, [selectedKeys, t]);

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
        scroll={{ x: 1120 }}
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
    </div>
  );
}
