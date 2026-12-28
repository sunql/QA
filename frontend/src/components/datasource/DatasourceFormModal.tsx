/** UI-05：数据源新增/编辑弹窗（响应式宽度 + 未保存 dirty 上报）。 */
import {
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Switch,
} from "antd";
import type { FormInstance } from "antd";
import { useTranslation } from "../../i18n";
import {
  DATASOURCE_DEFAULT_PORTS,
  ORACLE_VERSION_OPTIONS,
} from "../../types/datasource";
import type { DataSource, DataSourceType } from "../../types/datasource";
import VisibleRolesSelect from "./VisibleRolesSelect";
import { EMPTY_FORM } from "./datasourceForm";
import type { FormValues } from "./datasourceForm";

export interface DatasourceFormModalProps {
  open: boolean;
  editing: DataSource | null;
  form: FormInstance<FormValues>;
  testing: boolean;
  typeOptions: { value: DataSourceType; label: string }[];
  onTestConnection: () => void;
  onSubmit: () => void;
  onClose: () => void;
  onDirtyChange: () => void;
}

export default function DatasourceFormModal({
  open,
  editing,
  form,
  testing,
  typeOptions,
  onTestConnection,
  onSubmit,
  onClose,
  onDirtyChange,
}: DatasourceFormModalProps): JSX.Element {
  const { t } = useTranslation();
  const currentType = Form.useWatch("type", form);
  const oracleVersionOptions = ORACLE_VERSION_OPTIONS.map((o) => ({
    value: o.value,
    label: t(`enums.oracleVersion.${o.labelKey}`),
  }));

  const handleTypeChange = (type: DataSourceType) => {
    void form.setFieldsValue({
      port: DATASOURCE_DEFAULT_PORTS[type],
      // 切换离开 Oracle 时清空版本，避免脏值残留
      oracleVersion:
        type === "oracle" ? form.getFieldValue("oracleVersion") : null,
    });
  };

  return (
    <Modal
      title={editing ? t("forms.datasource.editModalTitle") : t("forms.datasource.addModalTitle")}
      open={open}
      onCancel={onClose}
      width="min(560px, calc(100vw - 32px))"
      destroyOnHidden
      footer={[
        <Button key="test" onClick={onTestConnection} loading={testing}>
          {t("forms.datasource.testConnection")}
        </Button>,
        <Button key="cancel" onClick={onClose}>
          {t("common.cancel")}
        </Button>,
        <Button key="ok" type="primary" onClick={onSubmit}>
          {t("common.confirm")}
        </Button>,
      ]}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={EMPTY_FORM}
        onValuesChange={onDirtyChange}
      >
        <Space style={{ display: "flex" }} size="middle">
          <Form.Item
            name="name"
            label={t("forms.datasource.labels.name")}
            style={{ flex: 1 }}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Input placeholder={t("forms.datasource.placeholders.name")} />
          </Form.Item>
          <Form.Item
            name="type"
            label={t("forms.datasource.labels.type")}
            style={{ width: 160 }}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Select
              options={typeOptions}
              onChange={(value) => handleTypeChange(value as DataSourceType)}
            />
          </Form.Item>
        </Space>
        <Space style={{ display: "flex" }} size="middle">
          <Form.Item
            name="host"
            label={t("forms.datasource.labels.host")}
            style={{ flex: 1 }}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Input placeholder={t("forms.datasource.placeholders.host")} />
          </Form.Item>
          <Form.Item
            name="port"
            label={t("forms.datasource.labels.port")}
            rules={[
              { required: true, message: t("forms.required") },
              { type: "number", min: 1, max: 65535, message: t("forms.datasource.validation.portRange") },
            ]}
          >
            <InputNumber min={1} max={65535} style={{ width: 120 }} />
          </Form.Item>
        </Space>
        <Form.Item
          name="databaseName"
          label={t("forms.datasource.labels.databaseName")}
          rules={[{ required: true, message: t("forms.required") }]}
        >
          <Input placeholder={t("forms.datasource.placeholders.databaseName")} />
        </Form.Item>
        {currentType === "oracle" && (
          <Form.Item
            name="oracleVersion"
            label={t("forms.datasource.labels.oracleVersion")}
            tooltip={t("forms.datasource.tooltips.oracleVersion")}
          >
            <Select
              allowClear
              placeholder={t("forms.datasource.placeholders.oracleVersion")}
              options={oracleVersionOptions}
            />
          </Form.Item>
        )}
        <Space style={{ display: "flex" }} size="middle">
          <Form.Item
            name="username"
            label={t("forms.datasource.labels.username")}
            style={{ flex: 1 }}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Input autoComplete="off" />
          </Form.Item>
          <Form.Item
            name="password"
            label={editing ? t("forms.datasource.labels.passwordKeep") : t("forms.datasource.labels.password")}
            style={{ flex: 1 }}
            rules={editing ? [] : [{ required: true, message: t("forms.required") }]}
          >
            <Input.Password
              placeholder={editing ? t("forms.datasource.placeholders.passwordKeep") : t("forms.datasource.placeholders.password")}
              autoComplete="new-password"
            />
          </Form.Item>
        </Space>
        <Form.Item name="description" label={t("forms.datasource.labels.description")}>
          <Input.TextArea rows={2} placeholder={t("forms.datasource.placeholders.description")} />
        </Form.Item>
        <VisibleRolesSelect />
        <Space size="large">
          <Form.Item name="isActive" label={t("common.enabled")} valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item name="isDefault" label={t("forms.datasource.setAsDefault")} valuePropName="checked">
            <Switch />
          </Form.Item>
        </Space>
      </Form>
    </Modal>
  );
}
