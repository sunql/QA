/** 业务指标（KPI 目录）新建/编辑窗口 —— **共享组件**。
 *
 * 为什么抽出来：KPI 目录页与对象工作台「新建业务指标」必须是**同一个窗口**
 * （字段集、校验、文案、提交口径完全一致）；此前工作台侧是手写的子集表单 ⇒
 * 两边不一致（2026-12-15 本地反馈）。
 *
 * 用法：`<KpiCatalogFormModal open record={编辑对象或 null} onCancel onSaved />`
 * - ``record`` 为 null ⇒ 新建；非 null ⇒ 编辑（编码禁用、数据源建议提示）。
 * - 保存成功由组件内部调用 createKpi/updateKpi 并提示，``onSaved`` 供调用方刷新列表。
 */

import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  message,
} from "antd";
import { useTranslation } from "react-i18next";
import {
  createKpi,
  getDatasourceSuggestions,
  updateKpi,
} from "../../api/kpiCatalog";
import { listMetrics } from "../../api/ontology";
import type { KpiCatalog, KpiDatasourceSuggestion } from "../../types/kpiCatalog";
import type { OntologyMetric } from "../../types/ontology";
import { TIME_GRAIN_OPTIONS } from "../../types/ontology";
import { KPI_STATUS_OPTIONS } from "../../types/kpiCatalog";
import { useDatasourceOptions } from "../../hooks/useDatasourceOptions";
import {
  buildKpiCreatePayload,
  buildKpiUpdatePayload,
  emptyKpiForm,
} from "../../utils/kpiCatalogPayload";
import type { KpiFormValues } from "../../utils/kpiCatalogPayload";

export interface KpiCatalogFormModalProps {
  open: boolean;
  /** 编辑对象；null ⇒ 新建 */
  record: KpiCatalog | null;
  onCancel: () => void;
  /** 保存成功（调用方负责刷新列表 / 关闭） */
  onSaved: () => void;
}

export default function KpiCatalogFormModal({
  open,
  record,
  onCancel,
  onSaved,
}: KpiCatalogFormModalProps): JSX.Element {
  const { t } = useTranslation();
  const [form] = Form.useForm();
  const [metrics, setMetrics] = useState<OntologyMetric[]>([]);
  const [suggestions, setSuggestions] = useState<KpiDatasourceSuggestion[]>([]);
  // 建议请求序号：切换编辑目标 / 关闭时让在途响应作废，避免串到另一个 KPI
  const suggestionSeq = useRef(0);
  const sources = useDatasourceOptions();
  const editing = record != null;
  const topSuggestion = editing ? suggestions[0] : undefined;

  useEffect(() => {
    if (!open) return;
    void listMetrics()
      .then(setMetrics)
      .catch(() => setMetrics([]));
  }, [open]);

  useEffect(() => {
    if (!open) {
      suggestionSeq.current += 1;
      setSuggestions([]);
      return;
    }
    if (!record) {
      suggestionSeq.current += 1;
      form.resetFields();
      form.setFieldsValue(emptyKpiForm());
      setSuggestions([]);
      return;
    }
    form.setFieldsValue({
      kpiCode: record.kpiCode,
      kpiName: record.kpiName,
      businessDefinition: record.businessDefinition ?? "",
      formula: record.formula ?? "",
      numerator: record.numerator ?? "",
      denominator: record.denominator ?? "",
      grain: record.grain ?? "",
      timeGrain: record.timeGrain ?? "",
      unit: record.unit ?? "",
      dataSource: record.dataSource ?? "",
      datasourceId: record.datasourceId ?? undefined,
      owner: record.owner ?? "",
      version: record.version,
      status: record.status,
      // 四个数组一律展开拷贝：form store 不得持有 record 的同一实例
      semanticKeywords: [...(record.semanticKeywords ?? [])],
      matchThreshold: record.matchThreshold ?? 0.7,
      grainKeys: [...(record.grainKeys ?? [])],
      numeratorColumns: [...(record.numeratorColumns ?? [])],
      denominatorColumns: [...(record.denominatorColumns ?? [])],
      metricId: record.metricId ?? undefined,
    });
    // 数据源建议是**增强提示**：失败不影响编辑流程，静默降级为空
    const seq = ++suggestionSeq.current;
    void getDatasourceSuggestions(record.id)
      .then((rows) => {
        if (seq !== suggestionSeq.current) return;
        setSuggestions(rows.filter((s) => s.datasourceId !== record.datasourceId));
      })
      .catch(() => {
        if (seq === suggestionSeq.current) setSuggestions([]);
      });
  }, [open, record, form]);

  const handleSubmit = async () => {
    let values: KpiFormValues;
    try {
      values = await form.validateFields();
    } catch {
      return;
    }
    try {
      if (record) {
        await updateKpi(record.id, buildKpiUpdatePayload(values));
        void message.success(t("toast.updated"));
      } else {
        await createKpi(buildKpiCreatePayload(values));
        void message.success(t("toast.created"));
      }
      onSaved();
    } catch {
      // 错误已由拦截器提示
    }
  };

  return (
      <Modal
        title={
          editing
            ? t("kpiCatalog.editTitle")
            : t("kpiCatalog.createTitle")
        }
        open={open}
        onOk={() => void handleSubmit()}
        onCancel={onCancel}
        okText={t("common.confirm")}
        cancelText={t("common.cancel")}
        width={640}
        destroyOnHidden
      >
        <Form form={form} layout="vertical">
          <Form.Item
            name="kpiCode"
            label={t("kpiCatalog.labels.kpiCode")}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Input placeholder="KPI_SUPPLIER_OTD" disabled={!!editing} />
          </Form.Item>
          <Form.Item
            name="kpiName"
            label={t("kpiCatalog.labels.kpiName")}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Input placeholder={t("kpiCatalog.placeholders.kpiName")} />
          </Form.Item>
          <Form.Item
            name="businessDefinition"
            label={t("kpiCatalog.labels.businessDefinition")}
          >
            <Input.TextArea
              rows={2}
              placeholder={t("kpiCatalog.placeholders.businessDefinition")}
            />
          </Form.Item>
          <Form.Item name="formula" label={t("kpiCatalog.labels.formula")}>
            <Input.TextArea
              rows={2}
              placeholder={t("kpiCatalog.placeholders.formula")}
            />
          </Form.Item>
          <Space.Compact style={{ width: "100%" }}>
            <Form.Item
              name="numerator"
              label={t("kpiCatalog.labels.numerator")}
              style={{ width: "50%" }}
            >
              <Input placeholder={t("kpiCatalog.placeholders.numerator")} />
            </Form.Item>
            <Form.Item
              name="denominator"
              label={t("kpiCatalog.labels.denominator")}
              style={{ width: "50%" }}
            >
              <Input placeholder={t("kpiCatalog.placeholders.denominator")} />
            </Form.Item>
          </Space.Compact>
          <Space.Compact style={{ width: "100%" }}>
            <Form.Item
              name="grain"
              label={t("kpiCatalog.labels.grain")}
              style={{ width: "33%" }}
            >
              <Input placeholder={t("kpiCatalog.placeholders.grain")} />
            </Form.Item>
            <Form.Item
              name="unit"
              label={t("kpiCatalog.labels.unit")}
              style={{ width: "33%" }}
            >
              <Input placeholder={t("kpiCatalog.placeholders.unit")} />
            </Form.Item>
            <Form.Item
              name="owner"
              label={t("kpiCatalog.labels.owner")}
              style={{ width: "33%" }}
            >
              <Input placeholder={t("kpiCatalog.placeholders.owner")} />
            </Form.Item>
          </Space.Compact>
          <Form.Item
            name="timeGrain"
            label={t("kpiCatalog.labels.timeGrain")}
          >
            <Select
              allowClear
              placeholder={t("kpiCatalog.placeholders.timeGrain")}
              options={[
                ...TIME_GRAIN_OPTIONS.map((o) => ({
                  value: o.value,
                  label: t(`enums.timeGrain.${o.labelKey}`),
                })),
                // 显式留空选项：与 allowClear 同效，但让「不设置」可被看到 / 选中
                { value: "", label: t("common.none") },
              ]}
            />
          </Form.Item>
          <Form.Item
            name="datasourceId"
            label={t("kpiCatalog.labels.datasourceId")}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              allowClear={!!editing}
              options={sources.map((s) => ({ value: s.id, label: s.name }))}
              placeholder={t("kpiCatalog.placeholders.datasourceId")}
            />
          </Form.Item>
          <Form.Item
            name="metricId"
            label={t("kpiCatalog.labels.metricId")}
          >
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t("kpiCatalog.placeholders.metricId")}
              options={metrics.map((m) => ({
                value: m.id,
                label: `${m.metricName}（${m.metricAlias ?? m.id}）`,
              }))}
            />
          </Form.Item>
          <Form.Item
            name="semanticKeywords"
            label={t("kpiCatalog.labels.semanticKeywords")}
          >
            <Select
              mode="tags"
              placeholder={t("kpiCatalog.placeholders.semanticKeywords")}
            />
          </Form.Item>
          <Form.Item
            name="matchThreshold"
            label={t("kpiCatalog.labels.matchThreshold")}
            rules={[
              {
                type: "number",
                min: 0,
                max: 1,
                message: t("kpiCatalog.validation.matchThresholdRange"),
              },
            ]}
          >
            <InputNumber min={0} max={1} step={0.05} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item name="grainKeys" label={t("kpiCatalog.labels.grainKeys")}>
            <Select
              mode="tags"
              placeholder={t("kpiCatalog.placeholders.grainKeys")}
            />
          </Form.Item>
          <Space.Compact style={{ width: "100%" }}>
            <Form.Item
              name="numeratorColumns"
              label={t("kpiCatalog.labels.numeratorColumns")}
              style={{ width: "50%" }}
            >
              <Select
                mode="tags"
                placeholder={t("kpiCatalog.placeholders.numeratorColumns")}
              />
            </Form.Item>
            <Form.Item
              name="denominatorColumns"
              label={t("kpiCatalog.labels.denominatorColumns")}
              style={{ width: "50%" }}
            >
              <Select
                mode="tags"
                placeholder={t("kpiCatalog.placeholders.denominatorColumns")}
              />
            </Form.Item>
          </Space.Compact>
          {topSuggestion && (
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 16 }}
              message={t("kpiCatalog.suggestions.hint", { name: topSuggestion.name })}
              description={t(
                `kpiCatalog.suggestions.reasons.${topSuggestion.reasons[0]}`,
              )}
              action={
                <Button
                  size="small"
                  onClick={() =>
                    form.setFieldValue("datasourceId", topSuggestion.datasourceId)
                  }
                >
                  {t("kpiCatalog.suggestions.apply")}
                </Button>
              }
            />
          )}
          <Form.Item name="dataSource" label={t("kpiCatalog.labels.dataSource")}>
            <Input placeholder={t("kpiCatalog.placeholders.dataSource")} />
          </Form.Item>
          <Space.Compact style={{ width: "100%" }}>
            <Form.Item
              name="version"
              label={t("kpiCatalog.labels.version")}
              style={{ width: "50%" }}
            >
              <Input placeholder="v1.0" />
            </Form.Item>
            <Form.Item
              name="status"
              label={t("kpiCatalog.labels.status")}
              style={{ width: "50%" }}
            >
              <Select
                options={KPI_STATUS_OPTIONS.map((o) => ({
                  value: o.value,
                  label: t(`enums.kpiStatus.${o.labelKey}`),
                }))}
              />
            </Form.Item>
          </Space.Compact>
        </Form>
      </Modal>
  );
}
