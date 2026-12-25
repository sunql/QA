/** APP-01 · 设计器「问题清单」区块。
 *
 * 数据来源有二（形状相同）：
 * - 预览 **200**：`validation.errors`（含「待维护 / 硬错误」两类）；
 * - 预览 **422**：`details.errors[]`（此前被 `normalizeError` 丢弃 ⇒ 清单空白）。
 *
 * 区块**有清单就渲染** ⇒ 「见下方问题清单」不再空白。
 */
import { Table, Typography } from "antd";
import { useTranslation } from "../../i18n";
import type { AiApplicationValidationIssue } from "../../types/aiApplications";

const SEVERITY_INCOMPLETE = "INCOMPLETE";

export interface AiAppDesignerIssueListProps {
  issues: AiApplicationValidationIssue[];
}

export default function AiAppDesignerIssueList({
  issues,
}: AiAppDesignerIssueListProps) {
  const { t } = useTranslation();
  if (issues.length === 0) return null;

  const columns = [
    { title: t("aiApplications.field"), dataIndex: "field" },
    { title: t("aiApplications.reason"), dataIndex: "reason" },
    {
      title: t("aiApplications.designer.issueSeverity"),
      dataIndex: "severity",
      render: (value: unknown) =>
        t(
          `aiApplications.designer.severityLabels.${
            value === SEVERITY_INCOMPLETE ? SEVERITY_INCOMPLETE : "INVALID"
          }`,
        ),
    },
    {
      title: t("aiApplications.designer.issueMessage"),
      dataIndex: "message",
      render: (value: unknown) => String(value ?? ""),
    },
  ];

  return (
    <div data-testid="ai-designer-issues">
      <Typography.Text strong>{t("aiApplications.validationErrors")}</Typography.Text>
      <Table<AiApplicationValidationIssue>
        rowKey={(row) => `${row.field}:${row.reason}`}
        size="small"
        pagination={false}
        columns={columns}
        dataSource={issues}
      />
    </div>
  );
}
