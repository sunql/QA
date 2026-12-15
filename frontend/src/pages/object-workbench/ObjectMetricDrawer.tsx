/** 指标抽屉（ONT-02 业务能力区）。
 *
 * 两个抽屉：
 * 1. **详情**（只读）——点指标行打开：指标名/别名/公式/聚合/目标类/分子分母度量/状态/负责人/更新时间；
 * 2. **新增** —— 业务能力区点「新增指标」打开：指标名/别名/公式/聚合/目标类/度量/状态/负责人。
 *
 * **为什么把「管理指标」换成「新增指标」**：原按钮嵌的是本体指标管理页（MetricTab），
 * 而业务能力区**已经列出全部可关联指标** ⇒ 「管理」= 看一遍同样的列表，无实际意义；
 * 且 MetricTab 依赖 classes 作下拉源，在工作台窄语境下常渲染为空。
 * ⇒ 工作台只保留「看详情」+「新增指标」，**编辑/删除仍回 /ontology 本体入口**。
 */

import { useEffect, useState } from "react";
import { Alert, Button, Descriptions, Drawer, Form, Input, Select, Space } from "antd";
import { useTranslation } from "react-i18next";
import { createMetric, getMetric } from "../../api/ontology";
import type {
  MetricStatus,
  MetricType,
  OntologyClass,
  OntologyMetric,
} from "../../types/ontology";

const AGG_OPTIONS = ["SUM", "COUNT", "AVG", "MAX", "MIN", "RATIO"];
const STATUS_OPTIONS: MetricStatus[] = ["DRAFT", "PUBLISHED"];
const TYPE_OPTIONS: MetricType[] = ["MEASURE", "RATIO", "DIFFERENCE", "DERIVED"];

export interface ObjectMetricDetailDrawerProps {
  metricId: number | null;
  onClose: () => void;
}

export function ObjectMetricDetailDrawer({
  metricId,
  onClose,
}: ObjectMetricDetailDrawerProps): JSX.Element {
  const { t } = useTranslation();
  const [metric, setMetric] = useState<OntologyMetric | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (metricId == null) {
      setMetric(null);
      setError(null);
      return;
    }
    let cancelled = false;
    setMetric(null);
    setError(null);
    void getMetric(metricId)
      .then((row) => {
        if (!cancelled) setMetric(row);
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : String(cause));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [metricId]);

  return (
    <Drawer
      open={metricId != null}
      width={640}
      title={t("objectWorkbench.metric.detailTitle")}
      onClose={onClose}
    >
      {error ? (
        <Alert type="error" showIcon message={t("objectWorkbench.metric.loadFailed", { detail: error })} />
      ) : null}
      {metric ? (
        <Descriptions
          size="small"
          column={1}
          items={[
            { key: "name", label: t("objectWorkbench.metric.name"), children: metric.metricName },
            {
              key: "alias",
              label: t("objectWorkbench.metric.alias"),
              children: metric.metricAlias ?? t("common.dash"),
            },
            {
              key: "formula",
              label: t("objectWorkbench.metric.formula"),
              children: metric.formula,
            },
            {
              key: "agg",
              label: t("objectWorkbench.metric.agg"),
              children: metric.aggFunction,
            },
            {
              key: "type",
              label: t("objectWorkbench.metric.type"),
              children: metric.metricType,
            },
            {
              key: "target",
              label: t("objectWorkbench.metric.targetClass"),
              children:
                metric.targetClassId != null
                  ? String(metric.targetClassId)
                  : t("common.dash"),
            },
            {
              key: "numerator",
              label: t("objectWorkbench.metric.numerator"),
              children: metric.numeratorMeasure
                ? `${metric.numeratorMeasure.agg} ${metric.numeratorMeasure.expr ?? ""}`
                : t("common.dash"),
            },
            {
              key: "denominator",
              label: t("objectWorkbench.metric.denominator"),
              children: metric.denominatorMeasure
                ? `${metric.denominatorMeasure.agg} ${metric.denominatorMeasure.expr ?? ""}`
                : t("common.dash"),
            },
            { key: "status", label: t("objectWorkbench.metric.status"), children: metric.status },
            {
              key: "owner",
              label: t("objectWorkbench.metric.owner"),
              children: metric.owner ?? t("common.dash"),
            },
            {
              key: "updated",
              label: t("objectWorkbench.metric.updated"),
              children: metric.updatedTime ?? t("common.dash"),
            },
          ]}
        />
      ) : null}
    </Drawer>
  );
}

export interface ObjectMetricCreateDrawerProps {
  open: boolean;
  /** 目标类候选（对象的作用域类）；可空 ⇒ 不限定 */
  classes: OntologyClass[];
  onClose: () => void;
  onCreated: () => void;
}

export function ObjectMetricCreateDrawer({
  open,
  classes,
  onClose,
  onCreated,
}: ObjectMetricCreateDrawerProps): JSX.Element {
  const { t } = useTranslation();
  const [form] = Form.useForm();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      form.resetFields();
      setError(null);
    }
  }, [open, form]);

  const classOptions = classes.map((cls) => ({
    value: cls.id,
    label: cls.classAlias ? `${cls.className}（${cls.classAlias}）` : cls.className,
  }));

  const submit = async () => {
    let values: Record<string, unknown>;
    try {
      values = await form.validateFields();
    } catch {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await createMetric({
        metricName: String(values.metricName),
        metricAlias: values.metricAlias ? String(values.metricAlias) : undefined,
        formula: String(values.formula),
        aggFunction: values.aggFunction ? String(values.aggFunction) : undefined,
        targetClassId:
          values.targetClassId != null ? Number(values.targetClassId) : undefined,
        metricType: values.metricType
          ? (String(values.metricType) as MetricType)
          : undefined,
        status: values.status ? (String(values.status) as MetricStatus) : undefined,
        owner: values.owner ? String(values.owner) : undefined,
      });
      onCreated();
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Drawer
      open={open}
      width={560}
      title={t("objectWorkbench.metric.createTitle")}
      onClose={onClose}
      extra={
        <Space>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button type="primary" loading={busy} onClick={() => void submit()}>
            {t("objectWorkbench.metric.createSubmit")}
          </Button>
        </Space>
      }
    >
      {error ? (
        <Alert
          type="error"
          showIcon
          message={t("objectWorkbench.metric.createFailed", { detail: error })}
          style={{ marginBottom: 12 }}
        />
      ) : null}
      <Form form={form} layout="vertical">
        <Form.Item
          name="metricName"
          label={t("objectWorkbench.metric.name")}
          rules={[{ required: true, message: t("forms.required") }]}
        >
          <Input placeholder={t("objectWorkbench.metric.namePlaceholder")} />
        </Form.Item>
        <Form.Item name="metricAlias" label={t("objectWorkbench.metric.alias")}>
          <Input />
        </Form.Item>
        <Form.Item
          name="formula"
          label={t("objectWorkbench.metric.formula")}
          rules={[{ required: true, message: t("forms.required") }]}
        >
          <Input placeholder={t("objectWorkbench.metric.formulaPlaceholder")} />
        </Form.Item>
        <Form.Item name="aggFunction" label={t("objectWorkbench.metric.agg")}>
          <Select allowClear options={AGG_OPTIONS.map((value) => ({ value, label: value }))} />
        </Form.Item>
        <Form.Item name="targetClassId" label={t("objectWorkbench.metric.targetClass")}>
          <Select allowClear options={classOptions} />
        </Form.Item>
        <Form.Item name="metricType" label={t("objectWorkbench.metric.type")}>
          <Select allowClear options={TYPE_OPTIONS.map((value) => ({ value, label: value }))} />
        </Form.Item>
        <Form.Item name="status" label={t("objectWorkbench.metric.status")}>
          <Select allowClear options={STATUS_OPTIONS.map((value) => ({ value, label: value }))} />
        </Form.Item>
        <Form.Item name="owner" label={t("objectWorkbench.metric.owner")}>
          <Input />
        </Form.Item>
      </Form>
    </Drawer>
  );
}
