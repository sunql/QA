/** ONT-08 · 候选处置弹窗（接受 / 修改 / 合并 / 驳回共用）。
 *
 * ⚠️ 单独成文件的理由：弹窗是**自解释**的展示（正在处置哪一条 + 这一步会做什么 +
 * 每个输入项归哪一块管），与面板的取数 / 提交无关 ⇒ 拆出来后面板更小。
 */

import { Input, Modal, Space, Typography } from "antd";
import type { ModelingCandidate } from "../../api/ontologyModeling";
import { ModelingFieldLabel } from "./modelingFieldLabel";
import { explainTargetKey, type Translate } from "./modelingLabels";

const { Text } = Typography;

/** 处置动作（模态框类型）。 */
export type ActionKind = "accept" | "modify" | "merge" | "reject" | "rule";

/** 正在处置的候选。 */
export interface ActionTarget {
  kind: ActionKind;
  candidate: ModelingCandidate;
}

/** 处置动作标题。 */
function actionTitle(kind: ActionKind, t: Translate): string {
  if (kind === "accept") return t("ontologyModeling.accept");
  if (kind === "modify") return t("ontologyModeling.modify");
  if (kind === "merge") return t("ontologyModeling.merge");
  if (kind === "rule") return t("ontologyModeling.convertRule");
  return t("ontologyModeling.reject");
}

/** 目标键的**中文说明 + 原键**。 */
function describeTargetKey(targetKey: string, t: Translate): string {
  const explained = explainTargetKey(targetKey, t);
  return `${explained.kindLabel} ${explained.detail} · ${explained.raw}`;
}

/** 正在处置的候选（顶部摘要 + 动作后果一句话）。 */
function ActionTargetSummary(props: {
  target: ActionTarget;
  t: Translate;
}): JSX.Element {
  const { target, t } = props;
  return (
    <>
      <Text>
        <Text strong>{t("ontologyModeling.actionTargetLabel")}</Text>
        {" "}
        {describeTargetKey(target.candidate.targetKey, t)}
      </Text>
      <Text type="secondary">
        {t(`ontologyModeling.actionModalHint.${target.kind}`)}
      </Text>
    </>
  );
}

/** 「并入目标键」输入项（只在合并时出现）。 */
function MergeTargetField(props: {
  value: string;
  t: Translate;
  onChange: (value: string) => void;
}): JSX.Element {
  const { value, t, onChange } = props;
  return (
    <>
      <ModelingFieldLabel
        label={t("ontologyModeling.mergeTarget")}
        belongs={t("ontologyModeling.fieldBelongs.mergeTarget")}
      />
      <Input
        value={value}
        placeholder="class:PurOrderExisting"
        onChange={(event) => onChange(event.target.value)}
      />
    </>
  );
}

/** 「载荷补丁」输入项（只在修改时出现）。 */
function PatchField(props: {
  value: string;
  t: Translate;
  onChange: (value: string) => void;
}): JSX.Element {
  const { value, t, onChange } = props;
  return (
    <>
      <ModelingFieldLabel
        label={t("ontologyModeling.patchHint")}
        belongs={t("ontologyModeling.fieldBelongs.patch")}
      />
      <Input.TextArea
        rows={8}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </>
  );
}

/** 「备注」输入项（四种动作都有）。 */
function NoteField(props: {
  value: string;
  t: Translate;
  onChange: (value: string) => void;
}): JSX.Element {
  const { value, t, onChange } = props;
  return (
    <>
      <ModelingFieldLabel
        label={t("ontologyModeling.note")}
        belongs={t("ontologyModeling.fieldBelongs.note")}
      />
      <Input.TextArea
        rows={3}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </>
  );
}

/** 处置弹窗。 */
export function ModelingActionModal(props: {
  target: ActionTarget | null;
  note: string;
  patchText: string;
  mergedIntoKey: string;
  busy: boolean;
  t: Translate;
  onCancel: () => void;
  onConfirm: () => void;
  onNoteChange: (value: string) => void;
  onPatchTextChange: (value: string) => void;
  onMergedIntoKeyChange: (value: string) => void;
}): JSX.Element {
  const { target, note, patchText, mergedIntoKey, busy, t } = props;
  return (
    <Modal
      open={target !== null}
      title={target ? actionTitle(target.kind, t) : ""}
      onCancel={props.onCancel}
      onOk={props.onConfirm}
      // ⚠️ 不用 `confirmLoading`：antd 的 handleCancel 在 confirmLoading 时会吞掉取消
      // （用户被卡住、无法切换候选取消迟到响应）⇒ 用 okButtonProps.loading 给忙态。
      okButtonProps={{ loading: busy }}
      okText={
        target?.kind === "rule"
          ? t("ontologyModeling.convertRule")
          : t("common.confirm")
      }
      cancelText={t("common.cancel")}
    >
      <Space direction="vertical" size={8} style={{ width: "100%" }}>
        {target ? <ActionTargetSummary target={target} t={t} /> : null}
        {target?.kind === "merge" ? (
          <MergeTargetField
            value={mergedIntoKey}
            t={t}
            onChange={props.onMergedIntoKeyChange}
          />
        ) : null}
        {target?.kind === "modify" ? (
          <PatchField
            value={patchText}
            t={t}
            onChange={props.onPatchTextChange}
          />
        ) : null}
        {target?.kind !== "rule" ? (
          <NoteField value={note} t={t} onChange={props.onNoteChange} />
        ) : null}
      </Space>
    </Modal>
  );
}
