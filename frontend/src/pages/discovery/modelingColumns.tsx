/** ONT-08 · 建模候选表格的**列定义**与**四件套溯源**渲染。
 *
 * 拆成独立文件的理由：列定义带**渲染逻辑**（来源 / 理由 / 冲突 / 相似对象）
 * ⇒ 单独成文件后 ``ModelingPanel`` 只管数据与动作，两边都好读。
 *
 * ⚠️ 渲染**只带坐标**（表名 / 列名 / 文档 id + 版本）⇒ 界面上**不出现原文**。
 *
 * ⚠️ **面向一般用户**：内部标识（`class:PurOrder`、`table`）**保留**（要能反查）
 *    ⇒ 但**旁边必须给中文解释**（见 `modelingLabels.ts`）。
 */

import { QuestionCircleOutlined } from "@ant-design/icons";
import { Space, Tag, Tooltip, Typography } from "antd";
import type { ColumnType, ColumnsType } from "antd/es/table";
import type {
  ModelingCandidate,
  ModelingConflict,
  ModelingSimilarObject,
  ModelingSourceRef,
} from "../../api/ontologyModeling";
import {
  describeSourceCoordinate,
  explainTargetKey,
  sourceKindLabel,
  type Translate,
} from "./modelingLabels";

const { Text } = Typography;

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

/** 取词条；**缺词条时回退原值**（不把内部键裸露给用户）。 */
function labelOf(value: string, prefix: string, t: Translate): string {
  const key = `${prefix}.${value}`;
  const label = t(key);
  return label === key ? value : label;
}

/** 表头（标题 + 「这一列是什么」的说明）。 */
function columnTitle(label: string, hint: string): JSX.Element {
  return (
    <span>
      {label}
      <Text type="secondary" style={{ marginLeft: 4 }}>
        <Tooltip title={hint}>
          <QuestionCircleOutlined />
        </Tooltip>
      </Text>
    </span>
  );
}

/** 渲染**目标键**（中文解释 + 原始标识）。 */
export function renderTargetKey(
  targetKey: string,
  t: Translate,
): JSX.Element {
  const explained = explainTargetKey(targetKey, t);
  return (
    <Space direction="vertical" size={0}>
      <Text>
        {explained.detail
          ? `${explained.kindLabel} ${explained.detail}`
          : explained.kindLabel}
      </Text>
      <Text type="secondary" style={{ fontSize: 12 }}>
        {explained.raw}
      </Text>
    </Space>
  );
}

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
      {refs.map((ref, index) => {
        const coordinate = describeSourceCoordinate(ref);
        return (
          <Tag key={`${ref.kind ?? "ref"}-${index}`}>
            <Text type="secondary">{sourceKindLabel(ref.kind, t)}</Text>
            <Text>
              {" "}
              {coordinate || t("ontologyModeling.sourceNoCoordinate")}
            </Text>
          </Tag>
        );
      })}
    </Space>
  );
}

/** 渲染**冲突**（**中文说明在前**，冲突码作参考留在下面）。 */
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
          <Space direction="vertical" size={0}>
            <Text>{item.message ?? ""}</Text>
            {item.code ? (
              <Text type="secondary" style={{ fontSize: 12 }}>
                {item.code}
              </Text>
            ) : null}
          </Space>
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
      {items.map((item, index) => {
        const explained = explainTargetKey(item.objectKey, t);
        return (
          <Tag key={`${item.objectKey ?? "similar"}-${index}`}>
            <Text>{`${explained.kindLabel} ${explained.detail}`}</Text>
            {item.name ? <Text>（{item.name}）</Text> : null}
            <Text type="secondary" style={{ fontSize: 12 }}>
              {" "}
              {explained.raw}
            </Text>
          </Tag>
        );
      })}
    </Space>
  );
}

/** 处置动作回调集合（四个动作）。 */
type ModelingHandlers = {
  onAccept: (candidate: ModelingCandidate) => void;
  onModify: (candidate: ModelingCandidate) => void;
  onMerge: (candidate: ModelingCandidate) => void;
  onReject: (candidate: ModelingCandidate) => void;
};

/** 列：**类型**。 */
function typeColumn(t: Translate): ColumnType<ModelingCandidate> {
  return {
    title: columnTitle(t("ontologyModeling.type"), t("ontologyModeling.colHint.type")),
    dataIndex: "candidateType",
    key: "candidateType",
    width: 120,
    render: (value: string) => (
      <Tag color={TYPE_COLOR[value] ?? "default"}>
        {labelOf(value, "ontologyModeling.typeLabels", t)}
      </Tag>
    ),
  };
}

/** 列：**目标键**（中文解释 + 原键）。 */
function targetKeyColumn(t: Translate): ColumnType<ModelingCandidate> {
  return {
    title: columnTitle(
      t("ontologyModeling.targetKey"),
      t("ontologyModeling.colHint.targetKey"),
    ),
    dataIndex: "targetKey",
    key: "targetKey",
    width: 220,
    render: (value: string) => renderTargetKey(value, t),
  };
}

/** 列：**来源**。 */
function sourceColumn(t: Translate): ColumnType<ModelingCandidate> {
  return {
    title: columnTitle(
      t("ontologyModeling.source"),
      t("ontologyModeling.colHint.source"),
    ),
    key: "sourceRefs",
    width: 200,
    render: (_: unknown, row: ModelingCandidate) =>
      renderSourceRefs(row.sourceRefs ?? [], t),
  };
}

/** 列：**理由**。 */
function reasonColumn(t: Translate): ColumnType<ModelingCandidate> {
  return {
    title: columnTitle(
      t("ontologyModeling.reason"),
      t("ontologyModeling.colHint.reason"),
    ),
    dataIndex: "reason",
    key: "reason",
    width: 220,
    render: (value: string) => (
      <Tooltip title={value}>
        <Text style={{ wordBreak: "break-all" }}>{value || "—"}</Text>
      </Tooltip>
    ),
  };
}

/** 列：**冲突**。 */
function conflictColumn(t: Translate): ColumnType<ModelingCandidate> {
  return {
    title: columnTitle(
      t("ontologyModeling.conflict"),
      t("ontologyModeling.colHint.conflict"),
    ),
    key: "conflicts",
    width: 180,
    render: (_: unknown, row: ModelingCandidate) =>
      renderConflicts(row.conflicts ?? [], t),
  };
}

/** 列：**相似对象**。 */
function similarColumn(t: Translate): ColumnType<ModelingCandidate> {
  return {
    title: columnTitle(
      t("ontologyModeling.similar"),
      t("ontologyModeling.colHint.similar"),
    ),
    key: "similarObjects",
    width: 180,
    render: (_: unknown, row: ModelingCandidate) =>
      renderSimilarObjects(row.similarObjects ?? [], t),
  };
}

/** 列：**状态**。 */
function statusColumn(t: Translate): ColumnType<ModelingCandidate> {
  return {
    title: columnTitle(
      t("ontologyModeling.status"),
      t("ontologyModeling.colHint.status"),
    ),
    dataIndex: "status",
    key: "status",
    width: 110,
    render: (value: string, row: ModelingCandidate) => (
      <Tooltip title={row.invalidReason ?? row.decisionNote ?? ""}>
        <Tag color={STATUS_COLOR[value] ?? "default"}>
          {labelOf(value, "ontologyModeling.statusLabels", t)}
        </Tag>
      </Tooltip>
    ),
  };
}

/** 列：**操作**。 */
function actionColumn(
  t: Translate,
  handlers: ModelingHandlers,
): ColumnType<ModelingCandidate> {
  return {
    title: columnTitle(
      t("ontologyModeling.action"),
      t("ontologyModeling.colHint.action"),
    ),
    key: "actions",
    width: 220,
    render: (_: unknown, row: ModelingCandidate) => (
      <ModelingActions candidate={row} t={t} handlers={handlers} />
    ),
  };
}

/**
 * 构表列（**每一列都是一个小函数** ⇒ 单个函数不超 50 行）。
 *
 * @param t 翻译函数。
 * @param handlers 四个处置动作的回调。
 */
export function buildModelingColumns(
  t: Translate,
  handlers: ModelingHandlers,
): ColumnsType<ModelingCandidate> {
  return [
    typeColumn(t),
    targetKeyColumn(t),
    sourceColumn(t),
    reasonColumn(t),
    conflictColumn(t),
    similarColumn(t),
    statusColumn(t),
    actionColumn(t, handlers),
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
  const hint = (action: "accept" | "modify" | "merge" | "reject"): string =>
    notDraftable && (action === "accept" || action === "modify")
      ? t("ontologyModeling.notDraftableHint")
      : t(`ontologyModeling.actionHint.${action}`);
  return (
    <Space size={4} wrap>
      <Tooltip title={hint("accept")}>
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
      <Tooltip title={hint("modify")}>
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
      <Tooltip title={hint("merge")}>
        <a
          role="button"
          aria-disabled={decided}
          onClick={() => {
            if (!decided) handlers.onMerge(candidate);
          }}
        >
          {t("ontologyModeling.merge")}
        </a>
      </Tooltip>
      <Tooltip title={hint("reject")}>
        <a
          role="button"
          aria-disabled={decided}
          onClick={() => {
            if (!decided) handlers.onReject(candidate);
          }}
        >
          {t("ontologyModeling.reject")}
        </a>
      </Tooltip>
    </Space>
  );
}
