/** APP-01 · 设计器「问题清单」区块。
 *
 * 数据来源有二（形状相同）：
 * - 预览 **200**：`validation.errors`（含「待维护 / 硬错误」两类）；
 * - 预览 **422**：`details.errors[]`（此前被 `normalizeError` 丢弃 ⇒ 清单空白）。
 *
 * 区块**有清单就渲染** ⇒ 「见下方问题清单」不再空白。
 *
 * 可读性（规范 §1.1 / §1.2）：字段路径与原因码**保留原键**（便于反查），
 * 但**旁边给中文解释**（不再是裸英文）。
 */
import { Table, Tooltip, Typography } from "antd";
import { useTranslation } from "../../i18n";
import { manifestPathLabel, reasonCodeLabel } from "./aiAppLabels";
import type { AiApplicationValidationIssue } from "../../types/aiApplications";

const SEVERITY_INCOMPLETE = "INCOMPLETE";

export interface AiAppDesignerIssueListProps {
  issues: AiApplicationValidationIssue[];
  /** 警告区块不显示「严重度」列（警告不是「错误」）。 */
  showSeverity?: boolean;
  /** 标题与 data-testid（错误清单 / 警告清单各一个，避免 testid 重复）。 */
  title?: string;
  testId?: string;
}

export default function AiAppDesignerIssueList({
  issues,
  showSeverity = true,
  title,
  testId = "ai-designer-issues",
}: AiAppDesignerIssueListProps) {
  const { t } = useTranslation();
  if (issues.length === 0) return null;

  const columns = [
    {
      title: (
        <Tooltip title={t("aiApplications.issueFieldHint")}>
          <span>{t("aiApplications.field")}</span>
        </Tooltip>
      ),
      dataIndex: "field",
      // 中文解释 + 保留原键（反查接口 / 日志要用原键）。
      render: (value: unknown) => {
        const raw = String(value ?? "");
        return raw === "" ? "—" : `${manifestPathLabel(t, raw)}（${raw}）`;
      },
    },
    {
      title: (
        <Tooltip title={t("aiApplications.issueReasonHint")}>
          <span>{t("aiApplications.reason")}</span>
        </Tooltip>
      ),
      dataIndex: "reason",
      render: (value: unknown) => {
        const raw = String(value ?? "");
        return raw === "" ? "—" : `${reasonCodeLabel(t, raw)}（${raw}）`;
      },
    },
    ...(showSeverity
      ? [
          {
            title: (
              <Tooltip title={t("aiApplications.issueSeverityHint")}>
                <span>{t("aiApplications.designer.issueSeverity")}</span>
              </Tooltip>
            ),
            dataIndex: "severity",
            render: (value: unknown) =>
              t(
                `aiApplications.designer.severityLabels.${
                  value === SEVERITY_INCOMPLETE ? SEVERITY_INCOMPLETE : "INVALID"
                }`,
              ),
          },
        ]
      : []),
    {
      title: (
        <Tooltip title={t("aiApplications.issueMessageHint")}>
          <span>{t("aiApplications.designer.issueMessage")}</span>
        </Tooltip>
      ),
      dataIndex: "message",
      render: (value: unknown) => String(value ?? ""),
    },
  ];

  return (
    <div data-testid={testId}>
      <Typography.Text strong>
        {title ?? t("aiApplications.validationErrors")}
      </Typography.Text>
      <Table<AiApplicationValidationIssue>
        // ⚠️ 同一 (field, reason) 可能有多条（两个工具同时停用）⇒ 用下标做 key
        rowKey={(_row, index) => `${index}-${_row.field}:${_row.reason}`}
        size="small"
        pagination={false}
        columns={columns}
        dataSource={issues}
      />
    </div>
  );
}
