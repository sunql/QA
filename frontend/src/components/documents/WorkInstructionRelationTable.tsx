/** 作业指导书复核页的右栏：图文关系候选表（批 2b-iii-b Task 6）。
 *
 * 表结构 = 左右对照的右半边：图号 / 角色 / 匹配依据 / 对应证据位置 / 复核状态，
 * admin 额外有「确认 / 拒绝」列与多选（批量决策用）。
 */

import { Button, Empty, Space, Table, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "../../i18n";
import { useTablePagination } from "../../utils/useTablePagination";
import type {
  WorkbookEvidenceRow,
  WorkbookRelationRow,
} from "../../api/workbookReview";

/** 关系复核状态 → 标签色。 */
const RELATION_STATUS_COLOR: Record<string, string> = {
  CANDIDATE: "default",
  CONFIRMED: "green",
  REJECTED: "red",
};

export interface WorkInstructionRelationTableProps {
  relations: WorkbookRelationRow[];
  /** 证据 id → 证据行（用于把关系落到「工作表!单元格区间」）。 */
  evidenceById: Map<number, WorkbookEvidenceRow>;
  loading: boolean;
  /** admin 才能逐条确认 / 拒绝（后端决策端点 admin-only）。 */
  canDecide: boolean;
  /** 提交中（按钮禁用，避免重复提交）。 */
  busy: boolean;
  /** 已选中的关系 id（批量决策的输入）。 */
  selectedIds: number[];
  onSelectedIdsChange: (ids: number[]) => void;
  onDecide: (relation: WorkbookRelationRow, action: "CONFIRM" | "REJECT") => void;
}

export default function WorkInstructionRelationTable({
  relations,
  evidenceById,
  loading,
  canDecide,
  busy,
  selectedIds,
  onSelectedIdsChange,
  onDecide,
}: WorkInstructionRelationTableProps) {
  const { t } = useTranslation();
  const { pagination } = useTablePagination();

  const columns: ColumnsType<WorkbookRelationRow> = [
    {
      title: t("workbookReview.figureNo"),
      dataIndex: "figureNo",
      width: 90,
      render: (value: string | null) => value ?? "—",
    },
    {
      title: t("workbookReview.role"),
      dataIndex: "role",
      width: 110,
      render: (value: string | null) => value ?? "—",
    },
    {
      title: t("workbookReview.matchBasis"),
      dataIndex: "matchBasis",
      width: 180,
      ellipsis: true,
      render: (value: string | null) => value ?? "—",
    },
    {
      title: t("workbookReview.evidenceLocation"),
      key: "evidence",
      width: 200,
      render: (_: unknown, row: WorkbookRelationRow) => {
        const evidence = evidenceById.get(row.evidenceId ?? -1);
        if (!evidence) return "—";
        return `${evidence.sheetName}!${evidence.cellRange}`;
      },
    },
    {
      title: t("workbookReview.reviewStatus"),
      dataIndex: "reviewStatus",
      width: 100,
      render: (value: string) => (
        <Tag color={RELATION_STATUS_COLOR[value] ?? "default"}>{value}</Tag>
      ),
    },
  ];

  if (canDecide) {
    columns.push({
      title: t("workbookReview.action"),
      key: "action",
      width: 150,
      render: (_: unknown, row: WorkbookRelationRow) => {
        // 终局行（CONFIRMED / REJECTED）不再给判定按钮：后端对这些行只会回 409。
        if (row.reviewStatus !== "CANDIDATE") return "—";
        return (
          <Space size={4}>
            <Button
              size="small"
              type="primary"
              disabled={busy}
              // aria-label 带图号 ⇒ 多行时按钮可区分（"确认 图5" vs "确认 图6"），
              // 也避免与页面上的「批量确认」按钮撞名。
              aria-label={`${t("workbookReview.confirm")} ${row.figureNo ?? row.id}`}
              onClick={() => onDecide(row, "CONFIRM")}
            >
              {t("workbookReview.confirm")}
            </Button>
            <Button
              size="small"
              danger
              disabled={busy}
              aria-label={`${t("workbookReview.reject")} ${row.figureNo ?? row.id}`}
              onClick={() => onDecide(row, "REJECT")}
            >
              {t("workbookReview.reject")}
            </Button>
          </Space>
        );
      },
    });
  }

  if (relations.length === 0) {
    return <Empty description={t("workbookReview.relationsEmpty")} />;
  }

  return (
    <Table
      rowKey="id"
      size="small"
      loading={loading}
      dataSource={relations}
      columns={columns}
      pagination={pagination}
      rowSelection={
        canDecide
          ? {
              selectedRowKeys: selectedIds,
              onChange: (keys) => onSelectedIdsChange(keys.map((key) => Number(key))),
              // 终局行不可批量选中：后端对它们只会回 409。
              getCheckboxProps: (row: WorkbookRelationRow) => ({
                disabled: row.reviewStatus !== "CANDIDATE",
              }),
            }
          : undefined
      }
    />
  );
}
