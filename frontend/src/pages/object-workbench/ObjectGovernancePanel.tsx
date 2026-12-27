/**
 * 对象工作台的「发布治理」面板（ONT-03 · V1.4）。
 *
 * 三段：**待办**（跳回原审批页）/ **版本差异**（生效快照 vs 待审候选）/
 * **影响面**（服务端核验 + 服务端裁剪）。
 *
 * ⚠️ **禁用激活的判据在服务端**（`impact.blocksActivation`）：前端只负责
 * 把「影响未知 / 不完整 / 被截断」如实显示出来并**解释禁用**，
 * 不靠按钮置灰保证安全。
 *
 * ⚠️ 面向非本体专家：枚举（待办种类 / 状态 / 变更类型 / 严重度 / 影响结论）
 * 一律走 i18n 中文标签；每一列都有「这一列是什么」的提示。
 */
import {
  Alert,
  Button,
  Descriptions,
  Empty,
  Space,
  Table,
  Tag,
  Tooltip,
} from "antd";
import { useTranslation } from "../../i18n";
import type {
  GovernanceChange,
  GovernanceDiff,
  GovernanceImpact,
  GovernanceImpactItem,
  GovernanceTodo,
} from "../../types/ontologyGovernance";
import { enumLabel } from "./objectWorkbenchLabels";
import { columnTitle } from "./objectWorkbenchUi";
import { useObjectGovernance } from "./useObjectGovernance";

export interface ObjectGovernancePanelProps {
  code: string;
}

const SEVERITY_COLOR: Readonly<Record<string, string>> = {
  BREAKING: "red",
  ADDITIVE: "green",
  COSMETIC: "default",
};

const IMPACT_STATE_COLOR: Readonly<Record<string, string>> = {
  VERIFIED_NO_IMPACT: "green",
  IMPACTED: "gold",
  UNKNOWN: "red",
  INCOMPLETE: "red",
  TRUNCATED: "red",
};

export default function ObjectGovernancePanel({
  code,
}: ObjectGovernancePanelProps): JSX.Element {
  const { t } = useTranslation();
  const { panel, loading, error } = useObjectGovernance(code);

  if (loading) {
    return <span>{t("objectWorkbench.releaseGovernance.loading")}</span>;
  }
  if (error) {
    return (
      <Alert
        type="error"
        showIcon
        message={t("objectWorkbench.releaseGovernance.loadFailed", {
          detail: error,
        })}
        description={t("objectWorkbench.releaseGovernance.loadFailedHint")}
      />
    );
  }
  if (!panel) {
    return (
      <Empty description={t("objectWorkbench.releaseGovernance.empty")} />
    );
  }

  return (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Alert
        type="info"
        showIcon
        message={t("objectWorkbench.releaseGovernance.coverage", {
          note: panel.coverageNote,
        })}
        description={t("objectWorkbench.releaseGovernance.readOnlyHint")}
      />
      <TodoSection todos={panel.todos} />
      <DiffSection diff={panel.diff} />
      <ImpactSection impact={panel.impact} />
    </Space>
  );
}

function TodoSection({ todos }: { todos: GovernanceTodo[] }) {
  const { t } = useTranslation();
  return (
    <Space direction="vertical" style={{ width: "100%" }} size={8}>
      <h3 style={{ margin: 0 }}>
        {t("objectWorkbench.releaseGovernance.todoTitle", {
          count: todos.length,
        })}
      </h3>
      <Table<GovernanceTodo>
        size="small"
        rowKey="stableKey"
        pagination={false}
        dataSource={todos}
        locale={{ emptyText: t("objectWorkbench.releaseGovernance.todoEmpty") }}
        columns={[
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.todoKind"),
              t("objectWorkbench.colHint.todoKind"),
            ),
            dataIndex: "kind",
            render: (value: string) => (
              <Tag>{enumLabel(t, "governanceTodoKind", value)}</Tag>
            ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.todoTitleColumn"),
              t("objectWorkbench.colHint.todoTitle"),
            ),
            dataIndex: "title",
          },
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.todoStatus"),
              t("objectWorkbench.colHint.todoStatus"),
            ),
            dataIndex: "status",
            render: (value: string) =>
              enumLabel(t, "governanceTodoStatus", value),
          },
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.todoOwner"),
              t("objectWorkbench.colHint.todoOwner"),
            ),
            dataIndex: "ownerState",
            render: (value: string, row: GovernanceTodo) =>
              row.owner ? (
                row.owner
              ) : (
                <Tooltip
                  title={t("objectWorkbench.releaseGovernance.ownerHidden")}
                >
                  <Tag color="orange">
                    {value === "ASSIGNED"
                      ? t("objectWorkbench.releaseGovernance.ownerAssigned")
                      : t("objectWorkbench.releaseGovernance.ownerPending")}
                  </Tag>
                </Tooltip>
              ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.todoAction"),
              t("objectWorkbench.colHint.todoAction"),
            ),
            key: "action",
            render: (_: unknown, row: GovernanceTodo) => (
              <Tooltip title={t("objectWorkbench.colHint.todoAction")}>
                <Button
                  href={row.href}
                  target="_blank"
                  rel="noreferrer"
                  size="small"
                >
                  {t("objectWorkbench.releaseGovernance.openApproval")}
                </Button>
              </Tooltip>
            ),
          },
        ]}
      />
    </Space>
  );
}

function DiffSection({ diff }: { diff: GovernanceDiff | null }) {
  const { t } = useTranslation();
  if (!diff) {
    return (
      <Empty description={t("objectWorkbench.releaseGovernance.diffEmpty")} />
    );
  }
  return (
    <Space direction="vertical" style={{ width: "100%" }} size={8}>
      <h3 style={{ margin: 0 }}>
        {t("objectWorkbench.releaseGovernance.diffTitle")}
      </h3>
      <Descriptions
        size="small"
        column={2}
        items={[
          {
            key: "baseline",
            label: t("objectWorkbench.releaseGovernance.baseline"),
            children: diff.baselineVersion ?? t("common.dash"),
          },
          {
            key: "candidate",
            label: t("objectWorkbench.releaseGovernance.candidate"),
            children: diff.candidateVersion ?? t("common.dash"),
          },
          {
            key: "changes",
            label: t("objectWorkbench.releaseGovernance.changeCount"),
            children: String(diff.changeCount),
          },
          {
            key: "breaking",
            label: t("objectWorkbench.releaseGovernance.breakingCount"),
            children: String(diff.breakingCount),
          },
        ]}
      />
      {diff.partial ? (
        <Alert
          type="warning"
          showIcon
          message={t("objectWorkbench.releaseGovernance.partial", {
            sections: diff.uncoveredSections
              .map((section) => enumLabel(t, "governanceSection", section))
              .join("、"),
          })}
        />
      ) : null}
      <Table<GovernanceChange>
        size="small"
        rowKey={(row) => `${row.section}:${row.target}:${row.kind}:${row.field ?? ""}`}
        pagination={false}
        dataSource={diff.changes}
        locale={{ emptyText: t("objectWorkbench.releaseGovernance.diffEmpty") }}
        columns={[
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.changeTarget"),
              t("objectWorkbench.colHint.changeTarget"),
            ),
            dataIndex: "target",
          },
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.changeKind"),
              t("objectWorkbench.colHint.changeKind"),
            ),
            dataIndex: "kind",
            render: (value: string) =>
              enumLabel(t, "governanceChangeKind", value),
          },
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.changeSeverity"),
              t("objectWorkbench.colHint.changeSeverity"),
            ),
            dataIndex: "severity",
            render: (value: string) => (
              <Tag color={SEVERITY_COLOR[value] ?? "default"}>
                {enumLabel(t, "governanceSeverity", value)}
              </Tag>
            ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.changeField"),
              t("objectWorkbench.colHint.changeField"),
            ),
            dataIndex: "field",
            render: (value: string | null | undefined) => value ?? "-",
          },
        ]}
      />
    </Space>
  );
}

function ImpactSection({ impact }: { impact: GovernanceImpact | null }) {
  const { t } = useTranslation();
  if (!impact) {
    return (
      <Empty description={t("objectWorkbench.releaseGovernance.impactEmpty")} />
    );
  }
  return (
    <Space direction="vertical" style={{ width: "100%" }} size={8}>
      <h3 style={{ margin: 0 }}>
        {t("objectWorkbench.releaseGovernance.impactTitle")}
      </h3>
      <Space wrap>
        <Tag color={IMPACT_STATE_COLOR[impact.state] ?? "default"}>
          {enumLabel(t, "governanceImpactState", impact.state)}
        </Tag>
        {impact.blocksActivation ? (
          <Tag color="red">
            {t("objectWorkbench.releaseGovernance.activationBlocked")}
          </Tag>
        ) : null}
        <Tag>
          {t("objectWorkbench.releaseGovernance.covered", {
            dimensions: impact.coveredDimensions
              .map((dimension) => enumLabel(t, "governanceDimension", dimension))
              .join("、"),
          })}
        </Tag>
        {impact.pendingDimensions.length > 0 ? (
          <Tag color="orange">
            {t("objectWorkbench.releaseGovernance.pending", {
              dimensions: impact.pendingDimensions
                .map((dimension) => enumLabel(t, "governanceDimension", dimension))
                .join("、"),
            })}
          </Tag>
        ) : null}
        {impact.redactedCount > 0 ? (
          <Tag color="orange">
            {t("objectWorkbench.releaseGovernance.redacted", {
              count: impact.redactedCount,
            })}
          </Tag>
        ) : null}
      </Space>
      <span>{impact.detail}</span>
      <Table<GovernanceImpactItem>
        size="small"
        rowKey={(row) => `${row.kind}:${row.key}`}
        pagination={false}
        dataSource={impact.items}
        locale={{ emptyText: t("objectWorkbench.releaseGovernance.impactEmpty") }}
        columns={[
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.impactKind"),
              t("objectWorkbench.colHint.impactKind"),
            ),
            dataIndex: "kind",
            render: (value: string) =>
              enumLabel(t, "governanceImpactKind", value),
          },
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.impactLabel"),
              t("objectWorkbench.colHint.impactLabel"),
            ),
            dataIndex: "label",
          },
          {
            title: columnTitle(
              t("objectWorkbench.releaseGovernance.impactAction"),
              t("objectWorkbench.colHint.impactAction"),
            ),
            key: "action",
            render: (_: unknown, row: GovernanceImpactItem) => (
              <Button href={row.path} target="_blank" rel="noreferrer" size="small">
                {t("objectWorkbench.releaseGovernance.openTarget")}
              </Button>
            ),
          },
        ]}
      />
    </Space>
  );
}
