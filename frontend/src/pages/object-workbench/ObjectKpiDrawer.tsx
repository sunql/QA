/** 业务指标抽屉（ONT-02 业务能力区）—— **KPI 目录口径**。
 *
 * 两个抽屉：
 * 1. **详情**（只读）——点业务指标行打开：业务指标编码/名称/业务定义/公式/分子/分母/
 *    粒度/单位/数据来源/责任部门/状态/版本/更新时间（**KPI 目录的完整字段**）。
 * 2. **新增业务指标**——复用 KPI 目录的创建能力（``POST /api/v1/kpi-catalog``），
 *    字段与 KPI 目录「新建业务指标」窗口一致（业务指标编码/名称/业务定义/公式/分子/分母/
 *    粒度/单位/数据来源/责任部门/状态）。
 *
 * **口径说明**：业务指标的 SSOT 是 ``kpi_catalog``；``ontology_metric`` 只是本体侧镜像，
 * 工作台业务能力区**不再**以它为数据源。
 */

import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Descriptions,
  Drawer,
  Form,
  Input,
  Select,
  Space,
} from "antd";
import { useTranslation } from "react-i18next";
import { createKpi, getKpi } from "../../api/kpiCatalog";
import type { KpiCatalog, KpiStatus } from "../../types/kpiCatalog";

const STATUS_OPTIONS: KpiStatus[] = ["DRAFT", "PUBLISHED"];

export interface ObjectKpiDetailDrawerProps {
  kpiId: number | null;
  onClose: () => void;
}

export function ObjectKpiDetailDrawer({
  kpiId,
  onClose,
}: ObjectKpiDetailDrawerProps): JSX.Element {
  const { t } = useTranslation();
  const [kpi, setKpi] = useState<KpiCatalog | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (kpiId == null) {
      setKpi(null);
      setError(null);
      return;
    }
    let cancelled = false;
    setKpi(null);
    setError(null);
    void getKpi(kpiId)
      .then((row) => {
        if (!cancelled) setKpi(row);
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : String(cause));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [kpiId]);

  const row = (key: string, label: string, value: React.ReactNode) => ({
    key,
    label,
    children: value,
  });

  return (
    <Drawer
      open={kpiId != null}
      width={680}
      title={t("objectWorkbench.kpi.detailTitle")}
      onClose={onClose}
    >
      {error ? (
        <Alert
          type="error"
          showIcon
          message={t("objectWorkbench.kpi.loadFailed", { detail: error })}
        />
      ) : null}
      {kpi ? (
        <Descriptions
          size="small"
          column={1}
          items={[
            row("code", t("objectWorkbench.kpi.code"), kpi.kpiCode),
            row("name", t("objectWorkbench.kpi.name"), kpi.kpiName),
            row(
              "definition",
              t("objectWorkbench.kpi.definition"),
              kpi.businessDefinition ?? t("common.dash"),
            ),
            row("formula", t("objectWorkbench.kpi.formula"), kpi.formula ?? t("common.dash")),
            row("numerator", t("objectWorkbench.kpi.numerator"), kpi.numerator ?? t("common.dash")),
            row(
              "denominator",
              t("objectWorkbench.kpi.denominator"),
              kpi.denominator ?? t("common.dash"),
            ),
            row("grain", t("objectWorkbench.kpi.grain"), kpi.grain ?? t("common.dash")),
            row("unit", t("objectWorkbench.kpi.unit"), kpi.unit ?? t("common.dash")),
            row(
              "dataSource",
              t("objectWorkbench.kpi.dataSource"),
              kpi.dataSource ?? t("common.dash"),
            ),
            row(
              "datasource",
              t("objectWorkbench.kpi.datasource"),
              kpi.datasourceId != null ? String(kpi.datasourceId) : t("common.dash"),
            ),
            row("owner", t("objectWorkbench.kpi.owner"), kpi.owner ?? t("common.dash")),
            row("status", t("objectWorkbench.kpi.status"), kpi.status),
            row("version", t("objectWorkbench.kpi.version"), kpi.version),
            row(
              "updated",
              t("objectWorkbench.kpi.updated"),
              kpi.updatedTime ?? t("common.dash"),
            ),
          ]}
        />
      ) : null}
    </Drawer>
  );
}

export interface ObjectKpiCreateDrawerProps {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}

export function ObjectKpiCreateDrawer({
  open,
  onClose,
  onCreated,
}: ObjectKpiCreateDrawerProps): JSX.Element {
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
      await createKpi({
        kpiCode: String(values.kpiCode),
        kpiName: String(values.kpiName),
        datasourceId: Number(values.datasourceId),
        businessDefinition: values.businessDefinition
          ? String(values.businessDefinition)
          : undefined,
        formula: values.formula ? String(values.formula) : undefined,
        numerator: values.numerator ? String(values.numerator) : undefined,
        denominator: values.denominator ? String(values.denominator) : undefined,
        grain: values.grain ? String(values.grain) : undefined,
        unit: values.unit ? String(values.unit) : undefined,
        dataSource: values.dataSource ? String(values.dataSource) : undefined,
        owner: values.owner ? String(values.owner) : undefined,
        status: values.status ? (String(values.status) as KpiStatus) : undefined,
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
      title={t("objectWorkbench.kpi.createTitle")}
      onClose={onClose}
      extra={
        <Space>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button type="primary" loading={busy} onClick={() => void submit()}>
            {t("objectWorkbench.kpi.createSubmit")}
          </Button>
        </Space>
      }
    >
      {error ? (
        <Alert
          type="error"
          showIcon
          message={t("objectWorkbench.kpi.createFailed", { detail: error })}
          style={{ marginBottom: 12 }}
        />
      ) : null}
      <Form form={form} layout="vertical">
        <Form.Item
          name="kpiCode"
          label={t("kpiCatalog.labels.kpiCode")}
          rules={[{ required: true, message: t("forms.required") }]}
        >
          <Input placeholder={t("kpiCatalog.placeholders.kpiName")} />
        </Form.Item>
        <Form.Item
          name="kpiName"
          label={t("kpiCatalog.labels.kpiName")}
          rules={[{ required: true, message: t("forms.required") }]}
        >
          <Input placeholder={t("kpiCatalog.placeholders.kpiName")} />
        </Form.Item>
        <Form.Item
          name="datasourceId"
          label={t("kpiCatalog.labels.datasourceId")}
          rules={[{ required: true, message: t("forms.required") }]}
        >
          <InputNumberField />
        </Form.Item>
        <Form.Item
          name="businessDefinition"
          label={t("kpiCatalog.labels.businessDefinition")}
        >
          <Input.TextArea rows={2} />
        </Form.Item>
        <Form.Item name="formula" label={t("kpiCatalog.labels.formula")}>
          <Input />
        </Form.Item>
        <Form.Item name="numerator" label={t("kpiCatalog.labels.numerator")}>
          <Input />
        </Form.Item>
        <Form.Item name="denominator" label={t("kpiCatalog.labels.denominator")}>
          <Input />
        </Form.Item>
        <Form.Item name="grain" label={t("kpiCatalog.labels.grain")}>
          <Input />
        </Form.Item>
        <Form.Item name="unit" label={t("kpiCatalog.labels.unit")}>
          <Input />
        </Form.Item>
        <Form.Item name="dataSource" label={t("kpiCatalog.labels.dataSource")}>
          <Input />
        </Form.Item>
        <Form.Item name="owner" label={t("kpiCatalog.labels.owner")}>
          <Input />
        </Form.Item>
        <Form.Item name="status" label={t("kpiCatalog.labels.status")}>
          <Select allowClear options={STATUS_OPTIONS.map((value) => ({ value, label: value }))} />
        </Form.Item>
      </Form>
    </Drawer>
  );
}

/** 绑定数据源（数字 id）输入 —— KPI 目录的创建表单同款。 */
function InputNumberField(): JSX.Element {
  const { t } = useTranslation();
  return <Input placeholder={t("kpiCatalog.placeholders.datasourceId")} />;
}
