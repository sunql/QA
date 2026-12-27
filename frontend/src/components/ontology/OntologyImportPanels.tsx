/** ONT-09 导入弹窗的展示面板（模板目录 / 差异摘要 / 问题 / 差异明细 / 草稿回执）。 */

import {
  Alert,
  Button,
  Descriptions,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { DownloadOutlined, CheckCircleOutlined, ExportOutlined } from "@ant-design/icons";
import { useTranslation } from "../../i18n";
import { AppNavLink } from "../AppNavLink";
import {
  buildDraftManagementPath,
  isKnowledgeDraftKey,
} from "../../utils/draftLinks";
import type {
  OntologyTemplateSummary,
  TemplateApplyResult,
  TemplateChangeItem,
  TemplateDiffCounts,
  TemplateIssue,
} from "../../types/ontologyImport";

const { Text } = Typography;

export const IMPORT_ENTITY_KEYS = ["classes", "properties", "joins", "relations"] as const;
const SUMMARY_LABEL_KEY: Record<(typeof IMPORT_ENTITY_KEYS)[number], string> = {
  classes: "forms.ontology.import.entityClass",
  properties: "forms.ontology.import.entityProperty",
  joins: "forms.ontology.import.entityJoin",
  relations: "forms.ontology.import.entityRelation",
};
const STATUS_COLOR: Record<string, string> = {
  added: "green",
  modified: "blue",
  conflict: "red",
  unchanged: "default",
};

export function hasConflicts(summary: Record<string, TemplateDiffCounts>): boolean {
  return IMPORT_ENTITY_KEYS.some((key) => (summary[key]?.conflict ?? 0) > 0);
}

function locationText(issue: TemplateIssue | TemplateChangeItem): string {
  if ("path" in issue) {
    const parts = [
      issue.file,
      issue.sheet,
      issue.row != null ? `row ${issue.row}` : null,
      issue.column,
      issue.path,
    ];
    return parts.filter(Boolean).join(" / ") || "-";
  }
  const parts = [issue.sheet, issue.row != null ? `row ${issue.row}` : null];
  return parts.filter(Boolean).join(" / ") || "-";
}

export interface TemplatesSectionProps {
  templates: OntologyTemplateSummary[];
  loading: boolean;
  onDownload: (code: string, format: "json" | "xlsx") => void;
  onExport: (format: "json" | "xlsx") => void;
}

export function TemplatesSection({
  templates,
  loading,
  onDownload,
  onExport,
}: TemplatesSectionProps) {
  const { t } = useTranslation();
  const columns: ColumnsType<OntologyTemplateSummary> = [
    {
      title: t("forms.ontology.import.colTemplate"),
      dataIndex: "templateName",
      render: (_, row) => (
        <Space direction="vertical" size={0}>
          <Text strong>{row.templateName}</Text>
          <Text type="secondary">{`${row.templateCode} @ ${row.templateVersion}`}</Text>
        </Space>
      ),
    },
    { title: t("forms.ontology.import.colCounts"), dataIndex: "classCount", render: (_, row) =>
      t("forms.ontology.import.templateCounts", {
        classes: row.classCount,
        properties: row.propertyCount,
        joins: row.joinCount,
        relations: row.relationCount,
      }),
    },
    {
      title: t("forms.ontology.import.colActions"),
      key: "actions",
      width: 170,
      render: (_, row) => (
        <Space size="small">
          <Button size="small" icon={<DownloadOutlined />} onClick={() => onDownload(row.templateCode, "json")}>
            {t("forms.ontology.import.downloadJson")}
          </Button>
          <Button size="small" icon={<DownloadOutlined />} onClick={() => onDownload(row.templateCode, "xlsx")}>
            {t("forms.ontology.import.downloadXlsx")}
          </Button>
        </Space>
      ),
    },
  ];
  return (
    <section aria-label={t("forms.ontology.import.templatesTitle")}>
      <Space style={{ marginBottom: 8 }} wrap>
        <Text strong>{t("forms.ontology.import.templatesTitle")}</Text>
        <Button size="small" icon={<ExportOutlined />} onClick={() => onExport("json")}>
          {t("forms.ontology.import.exportCurrentJson")}
        </Button>
        <Button size="small" icon={<ExportOutlined />} onClick={() => onExport("xlsx")}>
          {t("forms.ontology.import.exportCurrentXlsx")}
        </Button>
      </Space>
      <Table
        rowKey="templateCode"
        size="small"
        loading={loading}
        dataSource={templates}
        columns={columns}
        pagination={false}
        locale={{ emptyText: t("forms.ontology.import.templatesEmpty") }}
      />
    </section>
  );
}

export function SummaryTable({ summary }: { summary: Record<string, TemplateDiffCounts> }) {
  const { t } = useTranslation();
  const rows = IMPORT_ENTITY_KEYS.map((key) => ({
    key,
    label: t(SUMMARY_LABEL_KEY[key]),
    counts: summary[key] ?? { added: 0, modified: 0, conflict: 0, unchanged: 0, total: 0 },
  }));
  const columns: ColumnsType<(typeof rows)[number]> = [
    { title: t("forms.ontology.import.colEntity"), dataIndex: "label" },
    { title: t("forms.ontology.import.colAdded"), dataIndex: ["counts", "added"] },
    { title: t("forms.ontology.import.colModified"), dataIndex: ["counts", "modified"] },
    { title: t("forms.ontology.import.colConflict"), dataIndex: ["counts", "conflict"] },
    { title: t("forms.ontology.import.colUnchanged"), dataIndex: ["counts", "unchanged"] },
    { title: t("forms.ontology.import.colTotal"), dataIndex: ["counts", "total"] },
  ];
  return <Table rowKey="key" size="small" dataSource={rows} columns={columns} pagination={false} />;
}

export function IssuesTable({ issues }: { issues: TemplateIssue[] }) {
  const { t } = useTranslation();
  const columns: ColumnsType<TemplateIssue> = [
    {
      title: t("forms.ontology.import.colSeverity"),
      dataIndex: "severity",
      width: 76,
      render: (v: string) => (
        <Tag color={v === "error" ? "red" : "orange"}>{t(`forms.ontology.import.severity.${v}`)}</Tag>
      ),
    },
    { title: t("forms.ontology.import.colCode"), dataIndex: "code", width: 190 },
    {
      title: t("forms.ontology.import.colLocation"),
      key: "location",
      width: 190,
      render: (_, row) => locationText(row),
    },
    { title: t("forms.ontology.import.colField"), dataIndex: "field", width: 120 },
    { title: t("forms.ontology.import.colMessage"), dataIndex: "message" },
    { title: t("forms.ontology.import.colFixHint"), dataIndex: "fixHint" },
  ];
  return (
    <Table
      rowKey={(row) => `${row.code}-${row.row ?? row.path ?? ""}-${row.message}`}
      size="small"
      dataSource={issues}
      columns={columns}
      pagination={false}
      scroll={{ x: 960 }}
      locale={{ emptyText: t("forms.ontology.import.issuesEmpty") }}
    />
  );
}

export function ChangesTable({ changes }: { changes: TemplateChangeItem[] }) {
  const { t } = useTranslation();
  const columns: ColumnsType<TemplateChangeItem> = [
    {
      title: t("forms.ontology.import.colEntityType"),
      dataIndex: "entityType",
      width: 92,
      render: (v: string) => t(`forms.ontology.import.entity.${v}`),
    },
    { title: t("forms.ontology.import.colCode"), dataIndex: "code", width: 180 },
    {
      title: t("forms.ontology.import.colStatus"),
      dataIndex: "status",
      width: 92,
      render: (v: string) => (
        <Tag color={STATUS_COLOR[v] ?? "default"}>
          {t(`forms.ontology.import.changeStatus.${v}`)}
        </Tag>
      ),
    },
    {
      title: t("forms.ontology.import.colLocation"),
      key: "location",
      width: 140,
      render: (_, row) => locationText(row),
    },
    {
      title: t("forms.ontology.import.colFields"),
      key: "fields",
      render: (_, row) =>
        row.fields.length === 0
          ? "-"
          : row.fields.map((field) => (
              <div key={field.field}>
                {`${field.field}: ${String(field.before ?? "-")} → ${String(field.after ?? "-")}`}
              </div>
            )),
    },
    { title: t("forms.ontology.import.colReason"), dataIndex: "reason", width: 200 },
    { title: t("forms.ontology.import.colFixHint"), dataIndex: "fixHint", width: 200 },
  ];
  return (
    <Table
      rowKey={(row) => `${row.entityType}-${row.code}`}
      size="small"
      dataSource={changes}
      columns={columns}
      pagination={false}
      scroll={{ x: 980 }}
      locale={{ emptyText: t("forms.ontology.import.changesEmpty") }}
    />
  );
}

export function ApplyResultPanel({ result }: { result: TemplateApplyResult }) {
  const { t } = useTranslation();
  const title = result.created
    ? t("forms.ontology.import.applySuccessTitle")
    : result.status === "NO_CHANGES"
      ? t("forms.ontology.import.applyNoChangesTitle")
      : t("forms.ontology.import.applyIdempotentTitle");
  const kindSummary = Object.entries(result.itemsByKind)
    .map(([kind, count]) => `${kind}×${count}`)
    .join("、");
  return (
    <Alert
      type={result.created ? "success" : "info"}
      showIcon
      icon={<CheckCircleOutlined />}
      style={{ marginTop: 12 }}
      message={title}
      description={
        <Descriptions size="small" column={1}>
          <Descriptions.Item label={t("forms.ontology.import.applyDraftKey")}>
            {result.draftKey ?? "-"}
            {isKnowledgeDraftKey(result.draftKey) ? (
              <AppNavLink
                to={buildDraftManagementPath(result.draftKey)}
                testId="ontology-import-open-draft-management"
                style={{ marginLeft: 8 }}
              >
                {t("forms.ontology.import.openDraftManagement")}
              </AppNavLink>
            ) : null}
          </Descriptions.Item>
          <Descriptions.Item label={t("forms.ontology.import.applyStatus")}>
            {result.status}
          </Descriptions.Item>
          <Descriptions.Item label={t("forms.ontology.import.applyItems")}>
            {`${result.itemCount}${kindSummary ? `（${kindSummary}）` : ""}`}
          </Descriptions.Item>
          {result.releaseId != null && (
            <Descriptions.Item label={t("forms.ontology.import.applyRelease")}>
              {result.releaseId}
            </Descriptions.Item>
          )}
          <Descriptions.Item label={t("forms.ontology.import.applyMessage")}>
            {result.message ?? "-"}
          </Descriptions.Item>
        </Descriptions>
      }
    />
  );
}
