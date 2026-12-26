/**
 * 「实例与知识」面板的**表格列定义**。
 *
 * 为什么要抽出来：`ObjectKnowledgePanel.tsx` 原本 740 行，加上「每一列是什么」
 * 的说明会顶破 800 行红线 ⇒ 按《工程结构规范》拆出。
 *
 * ⚠️ 面向非本体专家：
 * - 每一列都有「这一列是什么」的提示；
 * - 枚举（依据状态 / 候选状态 / 关系类型 / 证据状态）走 i18n，未知值回退原值；
 * - 契约标识符（对象键 / 文档键）保留原键，旁注中文解释。
 */

import { Button, Space, Tag, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import type {
  InstanceRow,
  KnowledgeCandidate,
  KnowledgeRelation,
} from "../../types/objectKnowledge";
import { enumLabel, type Translate } from "./objectWorkbenchLabels";
import { columnTitle } from "./objectWorkbenchUi";

const { Text } = Typography;

/** 数量的本地化展示（最多 3 位小数）。 */
export function fmtQty(value: number | null | undefined): string {
  if (value === null || value === undefined) return "-";
  return new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 3 }).format(value);
}

/** 实例清单的列。 */
export function buildInstanceColumns(
  t: Translate,
  onOpenRow: (row: InstanceRow) => void,
): ColumnsType<InstanceRow> {
  return [
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.org"),
        t("objectWorkbench.colHint.instOrg"),
      ),
      dataIndex: "orgCode",
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.poNo"),
        t("objectWorkbench.colHint.instPoNo"),
      ),
      dataIndex: "poNo",
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.poLine"),
        t("objectWorkbench.colHint.instPoLine"),
      ),
      dataIndex: "poLine",
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.supplier"),
        t("objectWorkbench.colHint.instSupplier"),
      ),
      dataIndex: "supplierCode",
      render: (value: string | null, row: InstanceRow) =>
        row.supplierHref ? (
          <a href={row.supplierHref} target="_blank" rel="noreferrer">
            {row.supplierName || value || "-"}
          </a>
        ) : (
          row.supplierName || value || "-"
        ),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.material"),
        t("objectWorkbench.colHint.instMaterial"),
      ),
      dataIndex: "materialCode",
      render: (value: string | null, row: InstanceRow) =>
        row.materialDesc || value || "-",
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.openQty"),
        t("objectWorkbench.colHint.instOpenQty"),
      ),
      dataIndex: "openQty",
      render: (value: number | null) => fmtQty(value),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.expectedDate"),
        t("objectWorkbench.colHint.instExpectedDate"),
      ),
      dataIndex: "expectedDate",
      render: (value: string | null) =>
        value ?? t("objectWorkbench.objectKnowledge.dateMissing"),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.overdueDays"),
        t("objectWorkbench.colHint.instOverdueDays"),
      ),
      dataIndex: "overdueDays",
      render: (value: number | null, row: InstanceRow) =>
        row.isOverdue ? (
          <Tag color="red">{value ?? "-"}</Tag>
        ) : (
          value ?? "-"
        ),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.status"),
        t("objectWorkbench.colHint.instStatus"),
      ),
      dataIndex: "lineStatus",
      render: (value: string | null) => enumLabel(t, "instanceLineStatus", value),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.amount"),
        t("objectWorkbench.colHint.instAmount"),
      ),
      dataIndex: "amount",
      render: (value: number | null) => fmtQty(value),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.col.action"),
        t("objectWorkbench.colHint.instAction"),
      ),
      key: "action",
      render: (_: unknown, row: InstanceRow) => (
        <Button
          size="small"
          aria-label={t("objectWorkbench.objectKnowledge.rowDetailLabel", {
            key: row.rowKey,
          })}
          onClick={() => onOpenRow(row)}
        >
          {t("objectWorkbench.objectKnowledge.rowDetail")}
        </Button>
      ),
    },
  ];
}

/** 正式制度依据的列。 */
export function buildFormalColumns(t: Translate): ColumnsType<KnowledgeRelation> {
  return [
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.document"),
        t("objectWorkbench.colHint.knowledgeDocument"),
      ),
      dataIndex: "documentName",
      render: (_: unknown, row: KnowledgeRelation) => (
        <Space direction="vertical" size={0}>
          <Text>{row.documentName || row.documentKey}</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {row.documentKey}
          </Text>
        </Space>
      ),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.version"),
        t("objectWorkbench.colHint.knowledgeVersion"),
      ),
      dataIndex: "versionLabel",
      render: (_: unknown, row: KnowledgeRelation) => row.versionLabel ?? "-",
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.relationType"),
        t("objectWorkbench.colHint.knowledgeRelationType"),
      ),
      dataIndex: "relationType",
      render: (value: string) =>
        enumLabel(t, "knowledgeRelationType", value),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.appliesTo"),
        t("objectWorkbench.colHint.knowledgeAppliesTo"),
      ),
      dataIndex: "appliesTo",
      render: (value: string[]) => value.join("；"),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.basisStatus"),
        t("objectWorkbench.colHint.knowledgeBasisStatus"),
      ),
      dataIndex: "basisStatus",
      render: (value: string) => (
        <Tag>{enumLabel(t, "basisStatus", value)}</Tag>
      ),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.original"),
        t("objectWorkbench.colHint.knowledgeOriginal"),
      ),
      key: "original",
      render: (_: unknown, row: KnowledgeRelation) => {
        const href = previewHref(row.documentKey, row.versionId);
        return href ? (
          <a href={href} target="_blank" rel="noreferrer">
            {t("objectWorkbench.objectKnowledge.knowledge.openPreview")}
          </a>
        ) : (
          "-"
        );
      },
    },
  ];
}

/** 待复核候选的列。 */
export function buildCandidateColumns(
  t: Translate,
): ColumnsType<KnowledgeCandidate> {
  return [
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.document"),
        t("objectWorkbench.colHint.candidateDocument"),
      ),
      dataIndex: "documentKey",
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.entityKey"),
        t("objectWorkbench.colHint.candidateEntityKey"),
      ),
      dataIndex: "entityKey",
      render: (value: string) => (
        <Tooltip title={t("objectWorkbench.idKind.technicalName")}>
          <span>{value}</span>
        </Tooltip>
      ),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.relationType"),
        t("objectWorkbench.colHint.candidateRelationType"),
      ),
      dataIndex: "relationType",
      render: (value: string) =>
        enumLabel(t, "knowledgeRelationType", value),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.confidence"),
        t("objectWorkbench.colHint.candidateConfidence"),
      ),
      dataIndex: "confidence",
      render: (value: number) => value.toFixed(2),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.candidateStatus"),
        t("objectWorkbench.colHint.candidateStatus"),
      ),
      dataIndex: "status",
      render: (value: string) =>
        enumLabel(t, "knowledgeCandidateStatus", value),
    },
    {
      title: columnTitle(
        t("objectWorkbench.objectKnowledge.knowledge.review"),
        t("objectWorkbench.colHint.candidateReview"),
      ),
      key: "review",
      render: (_: unknown, row: KnowledgeCandidate) => (
        <a href={row.reviewHref} target="_blank" rel="noreferrer">
          {t("objectWorkbench.objectKnowledge.knowledge.openReview")}
        </a>
      ),
    },
  ];
}

/** 站内预览地址（原件必须经鉴权页打开）。 */
export function previewHref(
  documentKey: string | null,
  versionId: number | null,
): string | null {
  if (!documentKey) return null;
  const query = new URLSearchParams({ documentKey });
  if (versionId !== null) query.set("versionId", String(versionId));
  return `/preview?${query.toString()}`;
}
