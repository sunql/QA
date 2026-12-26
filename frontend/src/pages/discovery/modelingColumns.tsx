/** ONT-08 · 建模候选表格的**列定义**与**四件套溯源**渲染。
 *
 * 拆成独立文件的理由：列定义带**渲染逻辑**（来源 / 理由 / 冲突 / 相似对象）
 * ⇒ 单独成文件后 ``ModelingPanel`` 只管数据与动作，两边都好读。
 *
 * ⚠️ 渲染**只带坐标**（表名 / 列名 / 文档 id + 版本）⇒ 界面上**不出现原文**。
 */

import { Space, Tag, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import type {
  ModelingCandidate,
  ModelingConflict,
  ModelingSimilarObject,
  ModelingSourceRef,
} from "../../api/ontologyModeling";

const { Text } = Typography;

type Translate = (key: string, vars?: Record<string, string | number | boolean>) => string;

/** 候选类型 ⇒ 徽标配色。 */
const TYPE_COLOR: Record<string, string> = {
  OBJECT: "blue",
  PROPERTY: "cyan",
  RELATION: "purple",
  TERM: "gold",
  METRIC_LINK: "geekblue",
  DESCRIPTION: "default",
  RULE: "magenta",
};

/** 候选状态 ⇒ 徽标配色。 */
const STATUS_COLOR: Record<string, string> = {
  PROPOSED: "processing",
  INVALID: "error",
  ACCEPTED: "success",
  MODIFIED: "warning",
  MERGED: "default",
  REJECTED: "error",
  VOID: "default",
};

/** 渲染**来源**（坐标；无原文）。 */
export function renderSourceRefs(
  refs: ModelingSourceRef[],
  t: Translate,
): JSX.Element {
  if (!refs || refs.length === 0) {
    return <Text type="danger">{t("ontologyModeling.noSource")}</Text>;
  }
  return (
    <Space direction="vertical" size={2}>
      {refs.map((ref, index) => (
        <Tag key={`${ref.kind ?? "ref"}-${index}`}>
          {describeRef(ref, t)}
        </Tag>
      ))}
    </Space>
  );
}

function describeRef(ref: ModelingSourceRef, t: Translate): string {
  const parts: string[] = [];
  if (ref.tableName) parts.push(ref.tableName);
  if (ref.columnName) parts.push(ref.columnName);
  if (ref.documentId) {
    parts.push(
      ref.documentVersion
        ? `${ref.documentId}@${ref.documentVersion}`
        : ref.documentId,
    );
  }
  if (parts.length === 0) return String(ref.kind ?? t("ontologyModeling.source"));
  return parts.join(".");
}

/** 渲染**冲突**。 */
export function renderConflicts(
  conflicts: ModelingConflict[],
  t: Translate,
): JSX.Element {
  if (!conflicts || conflicts.length === 0) {
    return <Text type="secondary">{t("ontologyModeling.noConflict")}</Text>;
  }
  return (
    <Space direction="vertical" size={2}>
      {conflicts.map((item, index) => (
        <Tag key={`${item.code ?? "conflict"}-${index}`} color="warning">
          {item.code ? `${item.code}：` : ""}
          {item.message ?? ""}
        </Tag>
      ))}
    </Space>
  );
}

/** 渲染**相似对象**（可能重复的既有对象）。 */
export function renderSimilarObjects(
  items: ModelingSimilarObject[],
  t: Translate,
): JSX.Element {
  if (!items || items.length === 0) {
    return <Text type="secondary">{t("ontologyModeling.noSimilar")}</Text>;
  }
  return (
    <Space direction="vertical" size={2}>
      {items.map((item, index) => (
        <Tag key={`${item.objectKey ?? "similar"}-${index}`}>
          {item.objectKey ?? ""}
          {item.name ? `（${item.name}）` : ""}
        </Tag>
      ))}
    </Space>
  );
}

/** 构表列。
 *
 * @param t 翻译函数。
 * @param onAccept 接受回调。
 * @param onModify 修改回调。
 * @param onMerge 合并回调。
 * @param onReject 驳回回调。
 */
export function buildModelingColumns(
  t: Translate,
  handlers: {
    onAccept: (candidate: ModelingCandidate) => void;
    onModify: (candidate: ModelingCandidate) => void;
    onMerge: (candidate: ModelingCandidate) => void;
    onReject: (candidate: ModelingCandidate) => void;
  },
): ColumnsType<ModelingCandidate> {
  return [
    {
      title: t("ontologyModeling.type"),
      dataIndex: "candidateType",
      key: "candidateType",
      width: 120,
      render: (value: string) => (
        <Tag color={TYPE_COLOR[value] ?? "default"}>
          {t(`ontologyModeling.typeLabels.${value}`) === `ontologyModeling.typeLabels.${value}`
            ? value
            : t(`ontologyModeling.typeLabels.${value}`)}
        </Tag>
      ),
    },
    {
      title: t("ontologyModeling.targetKey"),
      dataIndex: "targetKey",
      key: "targetKey",
      width: 220,
      render: (value: string) => (
        <Text style={{ wordBreak: "break-all" }}>{value}</Text>
      ),
    },
    {
      title: t("ontologyModeling.source"),
      key: "sourceRefs",
      width: 200,
      render: (_: unknown, row: ModelingCandidate) =>
        renderSourceRefs(row.sourceRefs ?? [], t),
    },
    {
      title: t("ontologyModeling.reason"),
      dataIndex: "reason",
      key: "reason",
      width: 220,
      render: (value: string) => (
        <Tooltip title={value}>
          <Text style={{ wordBreak: "break-all" }}>{value || "—"}</Text>
        </Tooltip>
      ),
    },
    {
      title: t("ontologyModeling.conflict"),
      key: "conflicts",
      width: 180,
      render: (_: unknown, row: ModelingCandidate) =>
        renderConflicts(row.conflicts ?? [], t),
    },
    {
      title: t("ontologyModeling.similar"),
      key: "similarObjects",
      width: 180,
      render: (_: unknown, row: ModelingCandidate) =>
        renderSimilarObjects(row.similarObjects ?? [], t),
    },
    {
      title: t("ontologyModeling.status"),
      dataIndex: "status",
      key: "status",
      width: 110,
      render: (value: string, row: ModelingCandidate) => (
        <Tooltip title={row.invalidReason ?? row.decisionNote ?? ""}>
          <Tag color={STATUS_COLOR[value] ?? "default"}>
            {t(`ontologyModeling.statusLabels.${value}`) === `ontologyModeling.statusLabels.${value}`
              ? value
              : t(`ontologyModeling.statusLabels.${value}`)}
          </Tag>
        </Tooltip>
      ),
    },
    {
      title: t("ontologyModeling.action"),
      key: "actions",
      width: 220,
      render: (_: unknown, row: ModelingCandidate) => (
        <ModelingActions candidate={row} t={t} handlers={handlers} />
      ),
    },
  ];
}

/** 行内动作按钮。
 *
 * ⚠️ **无来源候选不给「接受」**（后端会 409）⇒ 前端提前挡住；
 * ⚠️ **已决候选不再给动作**（决定不可覆盖）。
 */
function ModelingActions(props: {
  candidate: ModelingCandidate;
  t: Translate;
  handlers: {
    onAccept: (candidate: ModelingCandidate) => void;
    onModify: (candidate: ModelingCandidate) => void;
    onMerge: (candidate: ModelingCandidate) => void;
    onReject: (candidate: ModelingCandidate) => void;
  };
}): JSX.Element {
  const { candidate, t, handlers } = props;
  const decided = candidate.status !== "PROPOSED";
  const noSource =
    candidate.status === "INVALID" ||
    !candidate.sourceRefs ||
    candidate.sourceRefs.length === 0;
  // ⚠️ **RELATION / RULE 候选不可落草稿**（后端 `ONT08_EDIT_NOT_DRAFTABLE`）：
  // INT-02 草稿类型只覆盖类 / 属性 / 说明 / 文档关联 / 术语待审 ⇒
  // 这两类**接受 / 修改**必然 409（2026-12-26 用户实测 RULE 候选 409）。
  // ⇒ 前端提前挡住并说明（**合并 / 驳回不受影响**：两者只记事件，不落草稿）。
  const notDraftable =
    candidate.candidateType === "RELATION" ||
    candidate.candidateType === "RULE";
  const acceptDisabled = decided || noSource || notDraftable;
  return (
    <Space size={4} wrap>
      <Tooltip title={notDraftable ? t("ontologyModeling.notDraftableHint") : ""}>
        <a
          role="button"
          aria-disabled={acceptDisabled}
          onClick={() => {
            if (!acceptDisabled) handlers.onAccept(candidate);
          }}
        >
          {t("ontologyModeling.accept")}
        </a>
      </Tooltip>
      <Tooltip title={notDraftable ? t("ontologyModeling.notDraftableHint") : ""}>
        <a
          role="button"
          aria-disabled={acceptDisabled}
          onClick={() => {
            if (!acceptDisabled) handlers.onModify(candidate);
          }}
        >
          {t("ontologyModeling.modify")}
        </a>
      </Tooltip>
      <a
        role="button"
        aria-disabled={decided}
        onClick={() => {
          if (!decided) handlers.onMerge(candidate);
        }}
      >
        {t("ontologyModeling.merge")}
      </a>
      <a
        role="button"
        aria-disabled={decided}
        onClick={() => {
          if (!decided) handlers.onReject(candidate);
        }}
      >
        {t("ontologyModeling.reject")}
      </a>
    </Space>
  );
}
