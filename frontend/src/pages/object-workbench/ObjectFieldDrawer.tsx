/**
 * 对象工作台 —— 字段抽屉（ONT-02.T04 / T06）。
 *
 * - 抽屉打开/关闭全程键盘可达；关闭后**焦点返回**触发元素（由父级持有 ref）。
 * - 未保存切换：关闭时若有未保存改动 ⇒ 弹确认（取消 ⇒ 内容保留、抽屉不关）。
 * - 409 冲突：保留用户输入，同时展示服务端当前值。
 */
import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  App,
  Button,
  Descriptions,
  Drawer,
  Form,
  Input,
  Select,
  Space,
  Tag,
  Tooltip,
} from "antd";
import { useTranslation } from "../../i18n";
import type { WorkbenchField } from "../../types/objectWorkbench";
import { enumLabel } from "./objectWorkbenchLabels";
import { ownedFieldLabel } from "./objectWorkbenchUi";
import type { DataPerspective } from "../data-perspective/dataPerspective";

/** 抽屉内的可写草稿。 */
export interface FieldDraft {
  businessName: string | null;
  description: string | null;
  unit: string | null;
  allowedValues?: string[];
  sourceColumn: string | null;
}

/** 冲突提示（服务端 409 的 details）。 */
export interface FieldConflict {
  code: string;
  message: string;
  current?: WorkbenchField;
}

export interface ObjectFieldDrawerProps {
  open: boolean;
  field: WorkbenchField | null;
  saving: boolean;
  conflict: FieldConflict | null;
  onSave: (draft: FieldDraft) => void;
  onClose: () => void;
  onReloadServerValue: () => void;
  /** 当前数据中心视角：业务视角下技术字段（源列）只读。 */
  perspective?: DataPerspective | null;
  /** 脏状态变化回调（供切换视角前的脏表单确认）。 */
  onDirtyChange?: (dirty: boolean) => void;
}

function draftOf(field: WorkbenchField | null): FieldDraft {
  return {
    businessName: field?.businessName ?? null,
    description: field?.description ?? null,
    unit: field?.unit ?? null,
    allowedValues: field?.allowedValues ?? undefined,
    sourceColumn: field?.sourceColumn ?? null,
  };
}

export default function ObjectFieldDrawer({
  open,
  field,
  saving,
  conflict,
  onSave,
  onClose,
  onReloadServerValue,
  perspective = null,
  onDirtyChange,
}: ObjectFieldDrawerProps) {
  const { t } = useTranslation();
  const { modal } = App.useApp();
  const [form] = Form.useForm<FieldDraft>();
  const [dirty, setDirty] = useState(false);
  const businessPerspective = perspective === "business";

  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);

  const initial = useMemo(() => draftOf(field), [field]);

  useEffect(() => {
    if (!open || !field) return;
    form.setFieldsValue(initial);
    setDirty(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, field?.id, field?.revision]);

  const requestClose = () => {
    if (!dirty) {
      onClose();
      return;
    }
    modal.confirm({
      title: t("objectWorkbench.drawer.unsavedTitle"),
      content: t("objectWorkbench.drawer.unsavedContent"),
      okText: t("objectWorkbench.drawer.discard"),
      cancelText: t("objectWorkbench.drawer.keepEditing"),
      onOk: onClose,
      // 取消 ⇒ 抽屉保持打开、内容保留（焦点不外泄）。
      onCancel: () => undefined,
    });
  };

  const submit = async () => {
    let values: FieldDraft;
    try {
      values = await form.validateFields();
    } catch {
      return;
    }
    setDirty(false);
    onSave(values);
  };

  return (
    <Drawer
      open={open}
      onClose={requestClose}
      destroyOnHidden
      width={520}
      title={
        field
          ? t("objectWorkbench.drawer.title", {
              name: field.businessName ?? field.technicalName,
            })
          : t("objectWorkbench.drawer.titleEmpty")
      }
    >
      {field ? (
        <>
          {conflict ? (
            <Alert
              type="error"
              showIcon
              style={{ marginBottom: 12 }}
              message={conflict.message}
              description={
                conflict.current ? (
                  <Space direction="vertical" size={4}>
                    <span>
                      {t("objectWorkbench.drawer.serverValueLabel", {
                        name:
                          conflict.current.businessName ??
                          conflict.current.technicalName,
                      })}
                    </span>
                    <span>
                      {conflict.current.businessName ??
                        conflict.current.technicalName}
                    </span>
                  </Space>
                ) : undefined
              }
              action={
                <Button size="small" onClick={onReloadServerValue}>
                  {t("objectWorkbench.drawer.reloadServerValue")}
                </Button>
              }
            />
          ) : null}

          {!field.editable ? (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 12 }}
              message={t("objectWorkbench.drawer.readOnlyTitle")}
              description={
                field.impactObjectCodes.length > 0
                  ? t("objectWorkbench.drawer.sharedDescription", {
                      objects: field.impactObjectCodes.join("、"),
                    })
                  : t("objectWorkbench.drawer.readOnlyDescription")
              }
            />
          ) : null}

          <Descriptions
            size="small"
            column={1}
            style={{ marginBottom: 12 }}
            items={[
              {
                key: "technical",
                label: t("objectWorkbench.field.technicalName"),
                children: (
                  <Tooltip title={t("objectWorkbench.colHint.fieldTechnicalName")}>
                    <span>{field.technicalName}</span>
                  </Tooltip>
                ),
              },
              {
                key: "class",
                label: t("objectWorkbench.field.className"),
                children: (
                  <Tooltip title={t("objectWorkbench.idKind.className")}>
                    <span>{field.className}</span>
                  </Tooltip>
                ),
              },
              {
                key: "dataType",
                label: t("objectWorkbench.field.dataType"),
                children: enumLabel(t, "dataType", field.dataType),
              },
              {
                key: "source",
                label: t("objectWorkbench.field.source"),
                children: field.source ? (
                  <Tooltip title={t("objectWorkbench.idKind.sourceTable")}>
                    <span>{field.source}</span>
                  </Tooltip>
                ) : (
                  t("common.dash")
                ),
              },
              {
                key: "nullable",
                label: t("objectWorkbench.field.nullable"),
                children: field.isNullable
                  ? t("objectWorkbench.field.yes")
                  : t("objectWorkbench.field.no"),
              },
              {
                key: "keys",
                label: t("objectWorkbench.field.keyFlags"),
                children: (
                  <Space size={4} wrap>
                    {field.isPrimaryKey ? (
                      <Tag color="blue">{t("objectWorkbench.field.primaryKey")}</Tag>
                    ) : null}
                    {field.isForeignKey ? (
                      <Tag color="purple">
                        {t("objectWorkbench.field.foreignKey")}
                      </Tag>
                    ) : null}
                    {!field.isPrimaryKey && !field.isForeignKey ? (
                      <span>{t("common.dash")}</span>
                    ) : null}
                  </Space>
                ),
              },
            ]}
          />

          <Form
            form={form}
            layout="vertical"
            onValuesChange={() => setDirty(true)}
            disabled={!field.editable}
          >
            <Form.Item
              name="businessName"
              label={ownedFieldLabel(
                t("objectWorkbench.field.businessName"),
                t("objectWorkbench.fieldOwner.naming"),
              )}
              extra={t("objectWorkbench.blankHint.businessName")}
            >
              <Input maxLength={100} />
            </Form.Item>
            <Form.Item
              name="description"
              label={ownedFieldLabel(
                t("objectWorkbench.field.description"),
                t("objectWorkbench.fieldOwner.description"),
              )}
              extra={t("objectWorkbench.blankHint.description")}
            >
              <Input.TextArea rows={3} maxLength={2000} />
            </Form.Item>
            <Form.Item
              name="unit"
              label={ownedFieldLabel(
                t("objectWorkbench.field.unit"),
                t("objectWorkbench.fieldOwner.unit"),
              )}
              extra={t("objectWorkbench.blankHint.unit")}
            >
              <Input maxLength={50} />
            </Form.Item>
            <Form.Item
              name="allowedValues"
              label={ownedFieldLabel(
                t("objectWorkbench.field.allowedValues"),
                t("objectWorkbench.fieldOwner.allowedValues"),
              )}
              extra={t("objectWorkbench.blankHint.allowedValues")}
            >
              <Select mode="tags" allowClear open={false} />
            </Form.Item>
            <Form.Item
              name="sourceColumn"
              label={ownedFieldLabel(
                t("objectWorkbench.field.sourceColumn"),
                t("objectWorkbench.fieldOwner.sourceColumn"),
              )}
              extra={
                businessPerspective
                  ? t("nav05.workbench.technicalFieldsLocked")
                  : t("objectWorkbench.blankHint.sourceColumn")
              }
            >
              <Input maxLength={100} disabled={businessPerspective} />
            </Form.Item>
          </Form>
          <Space style={{ marginTop: 12 }}>
            <Button onClick={requestClose}>{t("common.cancel")}</Button>
            <Tooltip title={t("objectWorkbench.actionHint.fieldSave")}>
              <Button
                type="primary"
                loading={saving}
                disabled={!field?.editable}
                onClick={() => void submit()}
              >
                {t("common.save")}
              </Button>
            </Tooltip>
          </Space>
        </>
      ) : null}
    </Drawer>
  );
}
