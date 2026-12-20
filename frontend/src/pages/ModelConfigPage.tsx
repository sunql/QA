import { useEffect, useState, useCallback } from "react";
import {
  Table,
  Button,
  Modal,
  Form,
  Input,
  InputNumber,
  Select,
  Checkbox,
  Row,
  Col,
  Space,
  Tag,
  Popconfirm,
  message,
  Typography,
} from "antd";
import { PlusOutlined, ReloadOutlined } from "@ant-design/icons";
import {
  listModels,
  createModel,
  updateModel,
  deactivateModel,
  getModelDefaults,
} from "../api/modelConfig";
import type {
  ModelConfig,
  ModelConfigCreate,
  ModelConfigDefaults,
  ModelConfigUpdate,
  ModelCapability,
  ProviderType,
} from "../types/modelConfig";
import { CAPABILITY_OPTIONS, PROVIDER_OPTIONS } from "../types/modelConfig";
import { useTranslation } from "../i18n";

const { Title } = Typography;

interface FormValues {
  modelName: string;
  provider: ProviderType;
  apiEndpoint: string;
  apiKey?: string;
  costPer1KInput?: number;
  costPer1KOutput?: number;
  maxInputTokens?: number;
  weight?: number;
  costThreshold?: number;
  temperature?: number;
  disableThinking: boolean;
  /** P1-07：能力类型（决定路由池；跨能力不得降级） */
  capabilityType: ModelCapability;
}

// 仅身份字段（不承载任何后端默认值；数值默认值由 getModelDefaults 加载）
const EMPTY_FORM: FormValues = {
  modelName: "",
  provider: "openai_compatible_proxy",
  apiEndpoint: "",
  apiKey: "",
  temperature: undefined,
  disableThinking: false,
  capabilityType: "chat",
};

/** 后端默认值 → 表单值（唯一来源：GET /models/defaults）。 */
function formValuesFromDefaults(
  defaults: ModelConfigDefaults,
): Partial<FormValues> {
  return {
    costPer1KInput: Number(defaults.costPer1KInput),
    costPer1KOutput: Number(defaults.costPer1KOutput),
    maxInputTokens: defaults.maxInputTokens,
    weight: defaults.weight,
    costThreshold: Number(defaults.costThreshold),
    temperature: defaults.temperature,
    disableThinking: defaults.disableThinking,
    capabilityType: defaults.capabilityType,
  };
}

export default function ModelConfigPage() {
  const { t } = useTranslation();
  const [models, setModels] = useState<ModelConfig[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<ModelConfig | null>(null);
  const [form] = Form.useForm<FormValues>();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await listModels(false);
      setModels(data);
    } catch {
      // 错误已由拦截器提示
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const openCreate = async () => {
    setEditing(null);
    form.resetFields();
    let defaults: ModelConfigDefaults | null = null;
    try {
      defaults = await getModelDefaults();
    } catch {
      // 错误已由拦截器提示；缺省字段留空 ⇒ 后端按 LlmConfigCreate 默认值填充
    }
    const initial: FormValues = {
      ...EMPTY_FORM,
      ...(defaults ? formValuesFromDefaults(defaults) : {}),
    };
    void form.setFieldsValue(initial);
    setModalOpen(true);
  };

  const openEdit = (record: ModelConfig) => {
    setEditing(record);
    void form.setFieldsValue({
      modelName: record.modelName,
      provider: record.provider,
      apiEndpoint: record.apiEndpoint,
      apiKey: "",
      costPer1KInput: Number(record.costPer1KInput),
      costPer1KOutput: Number(record.costPer1KOutput),
      maxInputTokens: record.maxInputTokens,
      weight: record.weight,
      costThreshold: Number(record.costThreshold),
      temperature: record.temperature,
      // 旧记录无该字段（迁移前）⇒ 视为不关闭，保持默认行为
      disableThinking: record.disableThinking ?? false,
      // 旧记录无能力类型（迁移前）⇒ 按 chat 处理（与 DB 默认值一致）
      capabilityType: record.capabilityType ?? "chat",
    });
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    try {
      const values = await form.validateFields();
      if (editing) {
        const payload: ModelConfigUpdate = { ...values };
        // 编辑时不传空 apiKey
        if (!values.apiKey) {
          delete payload.apiKey;
        }
        // 编辑时不传 undefined temperature
        if (values.temperature === undefined) {
          delete payload.temperature;
        }
        // disableThinking 不做 undefined 过滤：勾选框恒有布尔值，
        // 后端 LlmConfigUpdate 走 exclude_unset ⇒ 漏传等于"保持原值"，
        // 用户就无法把已开启的开关关回去。
        payload.disableThinking = values.disableThinking;
        await updateModel(editing.id, payload);
        void message.success(t("toast.updated"));
      } else {
        const payload: ModelConfigCreate = {
          modelName: values.modelName,
          provider: values.provider,
          apiEndpoint: values.apiEndpoint,
          apiKey: values.apiKey ?? "",
          disableThinking: values.disableThinking,
          capabilityType: values.capabilityType,
        };
        // 只提交已加载/已填写的数值：缺省 ⇒ 后端默认值（不覆盖管理员显式值）
        if (values.costPer1KInput !== undefined) {
          payload.costPer1KInput = values.costPer1KInput;
        }
        if (values.costPer1KOutput !== undefined) {
          payload.costPer1KOutput = values.costPer1KOutput;
        }
        if (values.maxInputTokens !== undefined) {
          payload.maxInputTokens = values.maxInputTokens;
        }
        if (values.weight !== undefined) {
          payload.weight = values.weight;
        }
        if (values.costThreshold !== undefined) {
          payload.costThreshold = values.costThreshold;
        }
        await createModel(payload);
        void message.success(t("toast.created"));
      }
      void load();
      setModalOpen(false);
    } catch (err) {
      if (err instanceof Error && err.message.includes(t("forms.required"))) {
        return; // 表单校验错误，不关闭弹窗
      }
      // 其他错误已由拦截器提示
    }
  };

  const handleCancel = () => {
    setModalOpen(false);
  };

  const handleDeactivate = async (id: number) => {
    try {
      await deactivateModel(id);
      void message.success(t("toast.disabled"));
      void load();
    } catch {
      // 错误已由拦截器提示
    }
  };

  const handleActivate = async (id: number) => {
    const payload: ModelConfigUpdate = { isActive: true };
    await updateModel(id, payload);
    void message.success(t("toast.enabled"));
    void load();
  };

  const providerOptions = PROVIDER_OPTIONS.map((o) => ({
    value: o.value,
    label: t(o.labelKey),
  }));

  const capabilityOptions = CAPABILITY_OPTIONS.map((o) => ({
    value: o.value,
    label: t(o.labelKey),
  }));

  const columns = [
    { title: t("forms.modelConfig.columns.id"), dataIndex: "id", width: 60 },
    { title: t("forms.modelConfig.columns.modelName"), dataIndex: "modelName" },
    {
      title: t("forms.modelConfig.columns.provider"),
      dataIndex: "provider",
      width: 180,
      render: (p: ProviderType) =>
        providerOptions.find((o) => o.value === p)?.label ?? p,
    },
    {
      title: t("forms.modelConfig.columns.capabilityType"),
      dataIndex: "capabilityType",
      width: 110,
      render: (v: ModelCapability | undefined) =>
        v ? <Tag color={v === "chat" ? "blue" : "green"}>{v}</Tag> : "—",
    },
    { title: t("forms.modelConfig.columns.apiEndpoint"), dataIndex: "apiEndpoint", ellipsis: true },
    {
      title: t("forms.modelConfig.columns.inputCost"),
      dataIndex: "costPer1KInput",
      width: 120,
      render: (v: number | string) => `$${Number(v).toFixed(4)}`,
    },
    {
      title: t("forms.modelConfig.columns.outputCost"),
      dataIndex: "costPer1KOutput",
      width: 120,
      render: (v: number | string) => `$${Number(v).toFixed(4)}`,
    },
    { title: t("forms.modelConfig.columns.weight"), dataIndex: "weight", width: 80 },
    { title: t("forms.modelConfig.columns.costThreshold"), dataIndex: "costThreshold", width: 100 },
    {
      title: t("forms.modelConfig.columns.status"),
      dataIndex: "isActive",
      width: 80,
      render: (active: boolean) =>
        active ? <Tag color="green">{t("common.enabled")}</Tag> : <Tag color="red">{t("common.disabled")}</Tag>,
    },
    {
      title: t("forms.modelConfig.columns.actions"),
      width: 140,
      render: (_: unknown, record: ModelConfig) => (
        <Space>
          <Button size="small" onClick={() => openEdit(record)}>
            {t("common.edit")}
          </Button>
          {record.isActive ? (
            <Popconfirm
              title={t("forms.modelConfig.deactivateConfirm")}
              onConfirm={() => handleDeactivate(record.id)}
            >
              <Button size="small" danger>
                {t("common.disabled")}
              </Button>
            </Popconfirm>
          ) : (
            <Button size="small" onClick={() => handleActivate(record.id)}>
              {t("common.enabled")}
            </Button>
          )}
        </Space>
      ),
    },
  ];

  return (
    <div>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          marginBottom: 16,
        }}
      >
        <Title level={4} style={{ margin: 0 }}>
          {t("pages.modelConfig")}
        </Title>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={load}>
            {t("common.refresh")}
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => void openCreate()}>
            {t("forms.modelConfig.addButton")}
          </Button>
        </Space>
      </div>

      <Table
        rowKey="id"
        loading={loading}
        dataSource={models}
        columns={columns}
        pagination={{ pageSize: 10 }}
      />

      <Modal
        title={editing ? t("forms.modelConfig.editModalTitle") : t("forms.modelConfig.addModalTitle")}
        open={modalOpen}
        onOk={() => void handleSubmit()}
        onCancel={handleCancel}
        width={560}
        destroyOnHidden
        styles={{ body: { maxHeight: "70vh", overflowY: "auto" } }}
      >
        <Form form={form} layout="vertical" initialValues={EMPTY_FORM}>
          <Form.Item
            name="modelName"
            label={t("forms.modelConfig.labels.modelName")}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Input placeholder={t("forms.modelConfig.placeholders.modelName")} />
          </Form.Item>
          <Form.Item
            name="provider"
            label={t("forms.modelConfig.labels.provider")}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Select options={providerOptions} />
          </Form.Item>
          <Form.Item
            name="capabilityType"
            label={t("forms.modelConfig.labels.capabilityType")}
            extra={t("forms.modelConfig.hints.capabilityType")}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Select options={capabilityOptions} />
          </Form.Item>
          <Form.Item
            name="apiEndpoint"
            label={t("forms.modelConfig.labels.apiEndpoint")}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Input placeholder={t("forms.modelConfig.placeholders.apiEndpoint")} />
          </Form.Item>
          <Form.Item
            name="apiKey"
            label={editing ? t("forms.modelConfig.labels.apiKeyKeep") : t("forms.modelConfig.labels.apiKey")}
            rules={editing ? [] : [{ required: true, message: t("forms.required") }]}
          >
            <Input.Password placeholder={t("forms.modelConfig.placeholders.apiKey")} autoComplete="new-password" />
          </Form.Item>
          {/* 数字参数走**栅格**（Row/Col）而不是 Space flex：
              Space 里并排 4 个 140px 输入 + 长文案复选框会超出弹窗宽度
              ⇒ Temperature 溢出窗口、复选框文案被压成竖排。栅格按比例换行。 */}
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item name="costPer1KInput" label={t("forms.modelConfig.labels.costPer1KInput")}>
                <InputNumber min={0} step={0.0001} style={{ width: "100%" }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="costPer1KOutput" label={t("forms.modelConfig.labels.costPer1KOutput")}>
                <InputNumber min={0} step={0.0001} style={{ width: "100%" }} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item name="maxInputTokens" label={t("forms.modelConfig.labels.maxInputTokens")}>
                <InputNumber min={1} step={512} style={{ width: "100%" }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="weight" label={t("forms.modelConfig.labels.weight")}>
                <InputNumber min={0} step={1} style={{ width: "100%" }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="costThreshold" label={t("forms.modelConfig.labels.costThreshold")}>
                <InputNumber min={0} step={0.1} style={{ width: "100%" }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="temperature" label={t("forms.modelConfig.labels.temperature")}>
                <InputNumber min={0} max={2} step={0.1} style={{ width: "100%" }} />
              </Form.Item>
            </Col>
          </Row>
          {/* 复选框**独占一行**：文案是 checkbox 自身文本（不是 Form.Item 的 label）
              ⇒ 宽度不足时也不会逐字竖排。 */}
          <Form.Item name="disableThinking" valuePropName="checked" noStyle>
            <Checkbox style={{ whiteSpace: "normal" }}>
              {t("forms.modelConfig.labels.disableThinking")}
            </Checkbox>
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}