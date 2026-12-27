/**
 * 建模向导的**字段表**（已有字段只读表 + 新增字段可编辑表）。
 *
 * 为什么要抽出来：`ObjectModelingWizard.tsx` 原本 673 行，再加「列说明 / 归属模块 /
 * 枚举中文化」会顶破 800 行红线 ⇒ 按《工程结构规范》拆成独立文件。
 *
 * ⚠️ 面向非本体专家：
 * - 数据类型下拉显示**中文**（文本 / 整数 / 小数 / 日期时间 / 是否），不再直出 `STRING`；
 * - 每一列都有「这一列是什么」的提示；
 * - 技术标识 / 源列是**契约标识符** ⇒ 保留原键，旁注中文解释。
 */

import { Button, Input, Select, Space, Table, Tooltip } from "antd";
import type { OntologyProperty } from "../../types/ontology";
import { enumLabel } from "./objectWorkbenchLabels";
import { columnTitle } from "./objectWorkbenchUi";

/** 字段可选的数据类型（值域与后端一致；显示走 i18n）。 */
export const DATA_TYPE_OPTIONS: readonly string[] = [
  "STRING",
  "INT",
  "DECIMAL",
  "DATETIME",
  "BOOLEAN",
];

/** 数据类型下拉的选项（中文标签 + 原值）。 */
export function dataTypeOptions(t: (key: string) => string): {
  value: string;
  label: string;
}[] {
  return DATA_TYPE_OPTIONS.map((item) => ({
    value: item,
    label: enumLabel(t, "dataType", item),
  }));
}

export interface ExistingFieldsTableProps {
  t: (key: string) => string;
  fields: OntologyProperty[];
}

/** 已绑定本体类的**已有字段**（只读；不会被重复创建）。 */
export function ExistingFieldsTable({
  t,
  fields,
}: ExistingFieldsTableProps): JSX.Element {
  return (
    <Table
      size="small"
      rowKey={(row: { id: number }) => String(row.id)}
      pagination={false}
      dataSource={fields}
      columns={[
        {
          title: columnTitle(
            t("objectWorkbench.wizard.fieldName"),
            t("objectWorkbench.colHint.wizardFieldName"),
          ),
          dataIndex: "propertyName",
        },
        {
          title: columnTitle(
            t("objectWorkbench.wizard.fieldAlias"),
            t("objectWorkbench.colHint.wizardFieldAlias"),
          ),
          dataIndex: "propertyAlias",
        },
        {
          title: columnTitle(
            t("objectWorkbench.wizard.fieldType"),
            t("objectWorkbench.colHint.wizardFieldType"),
          ),
          dataIndex: "dataType",
          render: (value: string) => enumLabel(t, "dataType", value),
        },
        {
          title: columnTitle(
            t("objectWorkbench.wizard.fieldSource"),
            t("objectWorkbench.colHint.wizardFieldSource"),
          ),
          dataIndex: "sourceColumn",
        },
      ]}
    />
  );
}

/** 向导里的一条待建字段。 */
export interface WizardFieldRow {
  key: string;
  propertyName: string;
  propertyAlias: string;
  dataType: string;
  sourceColumn: string;
  unit: string;
}

export interface WizardFieldsTableProps {
  t: (key: string) => string;
  fields: WizardFieldRow[];
  onChangeField: (key: string, patch: Partial<WizardFieldRow>) => void;
  onAddField: () => void;
}

/** 新增字段的可编辑表。 */
export function WizardFieldsTable({
  t,
  fields,
  onChangeField,
  onAddField,
}: WizardFieldsTableProps): JSX.Element {
  const typeOptions = dataTypeOptions(t);
  return (
    <Space direction="vertical" style={{ width: "100%" }} size={8}>
      <Tooltip title={t("objectWorkbench.wizard.addFieldHint")}>
        <Button onClick={onAddField}>{t("objectWorkbench.wizard.addField")}</Button>
      </Tooltip>
      <Table
        size="small"
        rowKey="key"
        pagination={false}
        dataSource={fields}
        columns={[
          {
            title: columnTitle(
              t("objectWorkbench.wizard.fieldName"),
              t("objectWorkbench.colHint.wizardFieldName"),
            ),
            dataIndex: "propertyName",
            render: (value: string, row: WizardFieldRow) => (
              <Input
                value={value}
                aria-label={t("objectWorkbench.wizard.fieldName")}
                onChange={(event) =>
                  onChangeField(row.key, { propertyName: event.target.value })
                }
              />
            ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.wizard.fieldAlias"),
              t("objectWorkbench.colHint.wizardFieldAlias"),
            ),
            dataIndex: "propertyAlias",
            render: (value: string, row: WizardFieldRow) => (
              <Input
                value={value}
                aria-label={t("objectWorkbench.wizard.fieldAlias")}
                onChange={(event) =>
                  onChangeField(row.key, { propertyAlias: event.target.value })
                }
              />
            ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.wizard.fieldType"),
              t("objectWorkbench.colHint.wizardFieldType"),
            ),
            dataIndex: "dataType",
            render: (value: string, row: WizardFieldRow) => (
              <Select
                value={value}
                style={{ width: 140 }}
                aria-label={t("objectWorkbench.wizard.fieldType")}
                options={typeOptions}
                onChange={(nextType) =>
                  onChangeField(row.key, { dataType: nextType })
                }
              />
            ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.wizard.fieldSource"),
              t("objectWorkbench.colHint.wizardFieldSource"),
            ),
            dataIndex: "sourceColumn",
            render: (value: string, row: WizardFieldRow) => (
              <Input
                value={value}
                aria-label={t("objectWorkbench.wizard.fieldSource")}
                onChange={(event) =>
                  onChangeField(row.key, { sourceColumn: event.target.value })
                }
              />
            ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.wizard.fieldUnit"),
              t("objectWorkbench.colHint.wizardFieldUnit"),
            ),
            dataIndex: "unit",
            render: (value: string, row: WizardFieldRow) => (
              <Input
                value={value}
                aria-label={t("objectWorkbench.wizard.fieldUnit")}
                onChange={(event) =>
                  onChangeField(row.key, { unit: event.target.value })
                }
              />
            ),
          },
        ]}
      />
    </Space>
  );
}
