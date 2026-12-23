/** 回答卡片的数据区（CHAT-01 · V1.5.1 A 线）：图 / 表切换 + 排序 + 分页。
 *
 * 规则：
 * - **图型由服务端决定**（`card.chartType`）——前端不发明图型，也不按维度自己选；
 *   服务端给出 `table` 就意味着「这张图画不出来，回退表格」（单位混合 / 非可比数据）。
 * - **表格可切换**：有图时可切到表格看明细（CHAT-01 T04「提供表格切换」）。
 * - **总量来自服务端**（`card.total`）：翻页**不改变总量**，也不由当前页行数推算。
 * - **排序与分页都回服务端**：本组件只发意图（`onSortChange` / `onPageChange`），
 *   不在本地对当前页做排序/切片（那会只排当前页 ⇒ 与服务端顺序不一致）。
 */

import { useMemo, useState } from "react";
import { Alert, Segmented, Table, Typography } from "antd";
import type { TablePaginationConfig } from "antd";
import { useTranslation } from "../../../i18n";
import { useTablePagination } from "../../../utils/useTablePagination";
import { hasAnswerChart } from "../../../utils/answerCard";
import ChartRenderer from "../ChartRenderer";
import type { AnswerCardModel } from "../../../types/answerCard";

const { Text } = Typography;

export interface AnswerDataViewProps {
  card: AnswerCardModel;
  /** 排序意图（字段 + 方向）；由上层转发服务端。 */
  onSortChange?: (field: string, order: "asc" | "desc") => void;
  /** 翻页意图（页码 + 页大小）；由上层转发服务端。 */
  onPageChange?: (page: number, pageSize: number) => void;
}

type ViewMode = "chart" | "table";

export function AnswerDataView({ card, onSortChange, onPageChange }: AnswerDataViewProps) {
  const { t } = useTranslation();
  const [view, setView] = useState<ViewMode>(hasAnswerChart(card) ? "chart" : "table");
  const { pagination, state, setPage } = useTablePagination({
    serverTotal: card.total ?? undefined,
  });

  const columns = useMemo(
    () =>
      card.columns.map((column) => ({
        title: column.label,
        dataIndex: column.field,
        key: column.field,
        sorter: true,
        sortOrder:
          card.sortBy === column.field
            ? card.sortOrder === "desc"
              ? ("descend" as const)
              : ("ascend" as const)
            : undefined,
      })),
    [card.columns, card.sortBy, card.sortOrder],
  );

  const tablePagination: TablePaginationConfig = {
    ...pagination,
    onChange: (page, pageSize) => {
      pagination.onChange?.(page, pageSize);
      setPage(page);
      onPageChange?.(page, pageSize);
    },
  };

  const showToggle = hasAnswerChart(card);

  return (
    <div data-testid="answer-data">
      {card.mixedUnits ? (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 8 }}
          data-testid="answer-mixed-units"
          message={t("answerCard.mixedUnits")}
        />
      ) : null}
      {showToggle ? (
        <Segmented
          size="small"
          style={{ marginBottom: 8 }}
          data-testid="answer-view-toggle"
          value={view}
          onChange={(value) => setView(value as ViewMode)}
          options={[
            { label: t("answerCard.view.chart"), value: "chart" },
            { label: t("answerCard.view.table"), value: "table" },
          ]}
        />
      ) : null}
      {view === "chart" && hasAnswerChart(card) ? (
        <div data-testid="answer-chart">
          <ChartRenderer
            chartType={card.chartType}
            chartOption={card.chartOption}
            tableOption={card.tableOption}
            visualRationale={card.visualRationale}
          />
        </div>
      ) : (
        <div data-testid="answer-table">
          <Table
            size="small"
            // 行键取服务端给的字段（没有则用行序号注入的 key）；**不引用 antd 的
            // index 形参**（antd 5 已弃用它，且跨页时序号会变 ⇒ 选中态漂移）。
            rowKey={(row) => String(row.key)}
            columns={columns}
            dataSource={card.rows.map((row, index) => ({ ...row, key: index }))}
            pagination={tablePagination}
            scroll={{ x: 720 }}
            onChange={(_pagination, _filters, sorter) => {
              const field = Array.isArray(sorter) ? sorter[0]?.columnKey : sorter?.columnKey;
              const order = Array.isArray(sorter) ? sorter[0]?.order : sorter?.order;
              if (typeof field !== "string" || !order) return;
              onSortChange?.(field, order === "descend" ? "desc" : "asc");
            }}
          />
        </div>
      )}
      {card.total !== null ? (
        <Text type="secondary" style={{ fontSize: 12 }} data-testid="answer-total">
          {t("answerCard.total", { total: card.total })}
          {state.current > 1 ? ` · ${t("answerCard.page", { page: state.current })}` : ""}
        </Text>
      ) : null}
    </div>
  );
}
