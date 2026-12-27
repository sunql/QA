/** ONT-08 · 「发起建模」弹窗（选发现源 + 可选指定表 / 文档）。
 *
 * ⚠️ 单独成文件的理由：自解释表单（每个输入项标了归属），与面板取数无关。
 */

import { Input, Modal, Select, Space, Typography } from "antd";
import type { DiscoverySource } from "../../api/discoveryAdmin";
import { ModelingFieldLabel } from "./modelingFieldLabel";
import type { Translate } from "./modelingLabels";

const { Text } = Typography;

/** 「发起建模」弹窗。 */
export function ModelingStartModal(props: {
  open: boolean;
  sources: DiscoverySource[];
  sourceId: number | undefined;
  tableNamesText: string;
  documentIdsText: string;
  starting: boolean;
  t: Translate;
  onCancel: () => void;
  onOk: () => void;
  onSourceChange: (value: number | undefined) => void;
  onTableNamesChange: (value: string) => void;
  onDocumentIdsChange: (value: string) => void;
}): JSX.Element {
  const {
    open,
    sources,
    sourceId,
    tableNamesText,
    documentIdsText,
    starting,
    t,
  } = props;
  return (
    <Modal
      open={open}
      title={t("ontologyModeling.startTitle")}
      onCancel={props.onCancel}
      onOk={props.onOk}
      confirmLoading={starting}
      okText={t("ontologyModeling.start")}
      cancelText={t("common.cancel")}
    >
      <Space direction="vertical" size={8} style={{ width: "100%" }}>
        <ModelingFieldLabel
          label={t("ontologyModeling.source")}
          belongs={t("ontologyModeling.fieldBelongs.source")}
        />
        <Select
          data-testid="ontology-modeling-source"
          style={{ width: "100%" }}
          placeholder={t("ontologyModeling.sourcePlaceholder")}
          value={sourceId}
          options={sources.map((source) => ({
            value: source.id,
            label: `${source.name} (#${source.id})`,
          }))}
          onChange={(value: number | undefined) => props.onSourceChange(value)}
        />
        <ModelingFieldLabel
          label={t("ontologyModeling.tableNames")}
          belongs={t("ontologyModeling.fieldBelongs.tableNames")}
        />
        <Input
          data-testid="ontology-modeling-tables"
          placeholder={t("ontologyModeling.tableNamesPlaceholder")}
          value={tableNamesText}
          onChange={(event) => props.onTableNamesChange(event.target.value)}
        />
        <Text type="secondary">{t("ontologyModeling.tableNamesHint")}</Text>
        <ModelingFieldLabel
          label={t("ontologyModeling.documentIds")}
          belongs={t("ontologyModeling.fieldBelongs.documentIds")}
        />
        <Input
          data-testid="ontology-modeling-documents"
          placeholder={t("ontologyModeling.documentIdsPlaceholder")}
          value={documentIdsText}
          onChange={(event) => props.onDocumentIdsChange(event.target.value)}
        />
        <Text type="secondary">{t("ontologyModeling.documentIdsHint")}</Text>
      </Space>
    </Modal>
  );
}
