/** 作业指导书复核页的展示面板（批 2b-iii-b Task 6）。
 *
 * 纯展示组件（状态与写操作都在页面里）：
 * - `WorkInstructionEvidenceList`：左栏绘图证据（工作表!单元格区间 + 提取文本）；
 * - `WorkInstructionIssuesList`：问题代码清单（红/黄高亮 + admin 关闭按钮）。
 */

import { Button, Empty, List, Space, Tag, Typography } from "antd";
import { useTranslation } from "../../i18n";
import type {
  WorkbookEvidenceRow,
  WorkbookIssueCode,
  WorkbookIssueRow,
} from "../../api/workbookReview";

const { Text } = Typography;

/** 提取文本的最大展示长度（超长截断，避免整段撑开列表）。 */
const EXTRACTED_TEXT_MAX = 120;

/**
 * 问题代码 → 标签色。
 *
 * 红 = 内容级问题（关键字段缺失 / 图文不符 / 参数冲突）⇒ 需人工修正；
 * 黄 = 页码与版式层面的提示（可能缺页 / 重复页码 / 版式未知）⇒ 提示核查。
 */
const ISSUE_CODE_COLOR: Record<WorkbookIssueCode, string> = {
  MISSING_FIELD: "red",
  IMAGE_MISMATCH: "red",
  PARAM_CONFLICT: "red",
  POSSIBLE_MISSING_PAGE: "gold",
  DUPLICATE_PAGE: "gold",
  UNKNOWN_TEMPLATE: "gold",
};

/** 证据确认状态 → 标签色。 */
const EVIDENCE_STATUS_COLOR: Record<string, string> = {
  AUTO: "default",
  CONFIRMED: "green",
  REJECTED: "red",
};

/** JSONB 问题详情 → 单行可读文本。 */
function formatIssueDetail(detail: Record<string, unknown> | null): string {
  if (!detail || Object.keys(detail).length === 0) return "—";
  return JSON.stringify(detail);
}

export interface WorkInstructionEvidenceListProps {
  evidence: WorkbookEvidenceRow[];
  /**
   * 证据 id → 该证据上命中的关系**匹配依据**（spec §前端最小复核页：
   * 左栏「绘图对象 + 单元格区间 + 匹配依据」）。
   */
  matchBasisByEvidenceId: Map<number, string[]>;
}

/** 左栏：绘图证据列表（缩略图占位 + 单元格区间 + 匹配依据）。 */
export function WorkInstructionEvidenceList({
  evidence,
  matchBasisByEvidenceId,
}: WorkInstructionEvidenceListProps) {
  const { t } = useTranslation();
  if (evidence.length === 0) {
    return <Empty description={t("workbookReview.evidenceEmpty")} />;
  }
  return (
    <List
      size="small"
      dataSource={evidence}
      renderItem={(row) => {
        const bases = matchBasisByEvidenceId.get(row.id) ?? [];
        return (
          <List.Item>
            <List.Item.Meta
              title={
                <Space size={4} wrap>
                  <Text code>
                    {row.sheetName}!{row.cellRange}
                  </Text>
                  <Tag
                    color={
                      EVIDENCE_STATUS_COLOR[row.confirmationStatus] ?? "default"
                    }
                  >
                    {row.confirmationStatus}
                  </Tag>
                </Space>
              }
              description={
                <>
                  <div>
                    {t("workbookReview.extractedText")}：
                    {row.extractedText
                      ? row.extractedText.length > EXTRACTED_TEXT_MAX
                        ? `${row.extractedText.slice(0, EXTRACTED_TEXT_MAX)}…`
                        : row.extractedText
                      : "—"}
                  </div>
                  {bases.length > 0 && (
                    <div>
                      {t("workbookReview.matchBasis")}：
                      {bases.join(" / ")}
                    </div>
                  )}
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {t("workbookReview.objectRole")}：{row.objectRole ?? "—"} ·{" "}
                    {t("workbookReview.sourceType")}：{row.sourceType}
                  </Text>
                </>
              }
            />
          </List.Item>
        );
      }}
    />
  );
}

export interface WorkInstructionIssuesListProps {
  issues: WorkbookIssueRow[];
  /** admin 才能关闭问题（后端 resolve 端点 admin-only）。 */
  canResolve: boolean;
  /** 提交中（关闭按钮禁用，避免重复提交）。 */
  busy: boolean;
  onResolve: (issue: WorkbookIssueRow) => void;
}

/** 问题代码清单（红/黄高亮 + admin 关闭）。 */
export function WorkInstructionIssuesList({
  issues,
  canResolve,
  busy,
  onResolve,
}: WorkInstructionIssuesListProps) {
  const { t } = useTranslation();
  if (issues.length === 0) {
    return <Empty description={t("workbookReview.issuesEmpty")} />;
  }
  return (
    <List
      size="small"
      dataSource={issues}
      renderItem={(row) => (
        <List.Item
          actions={
            canResolve && row.reviewStatus === "OPEN"
              ? [
                  <Button
                    key="resolve"
                    size="small"
                    disabled={busy}
                    // aria-label 带问题代码 ⇒ 多条问题时按钮可区分。
                    aria-label={`${t("workbookReview.resolveIssue")} ${row.issueCode}`}
                    onClick={() => onResolve(row)}
                  >
                    {t("workbookReview.resolveIssue")}
                  </Button>,
                ]
              : []
          }
        >
          <List.Item.Meta
            title={
              <Space size={4}>
                <Tag color={ISSUE_CODE_COLOR[row.issueCode] ?? "default"}>
                  {row.issueCode}
                </Tag>
                <Tag>{row.reviewStatus}</Tag>
              </Space>
            }
            description={formatIssueDetail(row.detail)}
          />
        </List.Item>
      )}
    />
  );
}
