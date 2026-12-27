/** 草稿详情 · 变更明细（按对象类型分组）与预检结果（只读）。 */

import { Alert, Card, Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "../../../i18n";
import type {
  DraftPreflightResult,
  KnowledgeDraftItem,
} from "../../../api/knowledgeDrafts";
import {
  groupDraftItems,
  kindLabelKey,
  operationLabelKey,
} from "./draftLabels";

const { Text } = Typography;

const OPERATION_COLOR: Record<string, string> = {
  CREATE: "green",
  UPDATE: "blue",
  DELETE: "red",
};

function operationText(
  operation: string,
  t: (key: string) => string,
): string {
  const key = operationLabelKey(operation);
  const translated = t(key);
  return translated === key ? operation : translated;
}

/** 变更前展示：草稿读接口只给基线摘要（无基线段原文）⇒ 如实标注，不伪造。 */
function baselineText(
  item: KnowledgeDraftItem,
  t: (key: string, vars?: Record<string, string | number>) => string,
): string {
  if (item.operation === "CREATE") {
    return t("ontologyDrafts.detail.beforeCreate");
  }
  if (!item.baseDigest) {
    return t("ontologyDrafts.detail.baselineMissing");
  }
  return t("ontologyDrafts.detail.baselineDigestOnly", {
    digest: item.baseDigest.slice(0, 12),
  });
}

function payloadText(payload: Record<string, unknown>): string {
  try {
    return JSON.stringify(payload ?? {}, null, 2);
  } catch {
    return String(payload);
  }
}

export function DraftChangesPanel({
  items,
}: {
  items: KnowledgeDraftItem[];
}): JSX.Element {
  const { t } = useTranslation();
  const groups = groupDraftItems(items);
  if (groups.length === 0) {
    return (
      <Alert
        type="info"
        showIcon
        message={t("ontologyDrafts.detail.changesEmpty")}
      />
    );
  }
  const columns: ColumnsType<KnowledgeDraftItem> = [
    {
      title: t("ontologyDrafts.detail.colOrder"),
      dataIndex: "itemOrder",
      width: 60,
    },
    {
      title: t("ontologyDrafts.detail.colOperation"),
      dataIndex: "operation",
      width: 140,
      render: (value: string) => (
        <span>
          <Tag color={OPERATION_COLOR[value] ?? "default"}>
            {operationText(value, t)}
          </Tag>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {value}
          </Text>
        </span>
      ),
    },
    {
      title: t("ontologyDrafts.detail.colTarget"),
      dataIndex: "targetId",
      width: 110,
      render: (value: number | null) =>
        value == null ? t("ontologyDrafts.detail.targetNew") : `#${value}`,
    },
    {
      title: t("ontologyDrafts.detail.colBefore"),
      dataIndex: "baseDigest",
      render: (_: unknown, item: KnowledgeDraftItem) => (
        <Text type={item.operation === "DELETE" ? "danger" : undefined}>
          {baselineText(item, t)}
        </Text>
      ),
    },
    {
      title: t("ontologyDrafts.detail.colAfter"),
      dataIndex: "payload",
      render: (payload: Record<string, unknown>) => (
        <pre style={{ margin: 0, whiteSpace: "pre-wrap", fontSize: 12 }}>
          {payloadText(payload)}
        </pre>
      ),
    },
  ];

  return (
    <div data-testid="draft-changes-panel">
      {groups.map((group) => {
        const deletes = group.items.filter(
          (item) => item.operation === "DELETE",
        );
        const kindKey = kindLabelKey(group.kind);
        const kindLabel = t(kindKey) === kindKey ? group.kind : t(kindKey);
        return (
          <Card
            key={group.kind}
            size="small"
            style={{ marginBottom: 10 }}
            title={
              <span>
                {kindLabel}
                <Text type="secondary" style={{ marginLeft: 8, fontSize: 12 }}>
                  {group.kind} · {group.items.length}
                </Text>
              </span>
            }
          >
            {deletes.length > 0 ? (
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 8 }}
                message={t("ontologyDrafts.detail.deleteHighlight", {
                  count: deletes.length,
                })}
              />
            ) : null}
            <Table<KnowledgeDraftItem>
              rowKey="id"
              size="small"
              dataSource={group.items}
              columns={columns}
              pagination={false}
              scroll={{ x: 760 }}
            />
          </Card>
        );
      })}
    </div>
  );
}

/** 预检结果表（按 itemOrder / field / code / fixHint 定位）。 */
export function DraftPreflightPanel({
  result,
  loading,
  error,
}: {
  result: DraftPreflightResult | null;
  loading: boolean;
  error: string;
}): JSX.Element {
  const { t } = useTranslation();
  if (loading) {
    return (
      <Alert
        type="info"
        showIcon
        message={t("ontologyDrafts.detail.preflightLoading")}
      />
    );
  }
  if (error) {
    return (
      <Alert
        type="error"
        showIcon
        message={t("ontologyDrafts.errors.loadFailed", { message: error })}
      />
    );
  }
  if (!result) {
    return (
      <Alert
        type="info"
        showIcon
        message={t("ontologyDrafts.detail.preflightIdle")}
      />
    );
  }
  if (result.ok) {
    return (
      <Alert
        type="success"
        showIcon
        message={t("ontologyDrafts.detail.preflightOk")}
      />
    );
  }
  const columns: ColumnsType<DraftPreflightResult["issues"][number]> = [
    {
      title: t("ontologyDrafts.detail.colOrder"),
      dataIndex: "itemOrder",
      width: 60,
      render: (value: number | null | undefined) => value ?? "—",
    },
    {
      title: t("ontologyDrafts.detail.colField"),
      dataIndex: "field",
      width: 130,
      render: (value: string | null | undefined) => value ?? "—",
    },
    {
      title: t("ontologyDrafts.detail.colCode"),
      dataIndex: "code",
      width: 220,
    },
    {
      title: t("ontologyDrafts.detail.colMessage"),
      dataIndex: "message",
    },
    {
      title: t("ontologyDrafts.detail.colFixHint"),
      dataIndex: "fixHint",
      render: (value: string | null | undefined) => value ?? "—",
    },
  ];
  return (
    <div data-testid="draft-preflight-issues">
      <Alert
        type="error"
        showIcon
        style={{ marginBottom: 8 }}
        message={t("ontologyDrafts.detail.preflightFailed", {
          count: result.issues.length,
        })}
      />
      <Table
        rowKey={(row) => `${row.itemOrder ?? "-"}-${row.field ?? "-"}-${row.code}-${row.message}`}
        size="small"
        dataSource={result.issues}
        columns={columns}
        pagination={false}
        scroll={{ x: 720 }}
      />
    </div>
  );
}
