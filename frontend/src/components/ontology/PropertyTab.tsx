import { useEffect, useState, useCallback, useMemo } from "react";
import {
  Table,
  Button,
  Modal,
  Form,
  Input,
  Select,
  Space,
  Tag,
  Popconfirm,
  message,
  Row,
  Col,
  Checkbox,
} from "antd";
import { PlusOutlined, ReloadOutlined } from "@ant-design/icons";
import {
  listAllProperties,
  createProperty,
  updateProperty,
  deleteProperty,
} from "../../api/ontology";
import type {
  OntologyClass,
  OntologyProperty,
  OntologyPropertyCreate,
  OntologyPropertyUpdate,
  DataType,
} from "../../types/ontology";
import { DATA_TYPE_OPTIONS } from "../../types/ontology";
import { useTranslation } from "../../i18n";
import FilterBar from "./FilterBar";
import type { FilterField } from "./FilterBar";
import { filterProperties } from "../../utils/ontologyFilter";
import type { FilterValues } from "../../utils/ontologyFilter";
import { useTablePagination } from "../../utils/useTablePagination";
import { isInScope, scopeKeyOf, scopeSetOf } from "./objectScope";
import { classOptions } from "./classOptions";

interface PropertyFormValues {
  classId: number;
  propertyName: string;
  propertyAlias: string;
  dataType: DataType;
  sourceColumn: string;
  unit: string;
  isPrimaryKey: boolean;
  isForeignKey: boolean;
  // 引用类（外键指向的类）。undefined = 未设置；后端 ref_class_id 可空。
  refClassId?: number;
}

const EMPTY_PROPERTY_FORM: PropertyFormValues = {
  classId: 0,
  propertyName: "",
  propertyAlias: "",
  dataType: "STRING",
  sourceColumn: "",
  unit: "",
  isPrimaryKey: false,
  isForeignKey: false,
  refClassId: undefined,
};

export interface PropertyTabProps {
  classes: OntologyClass[];
  refreshClasses: () => Promise<void>;
  /** ONT-02：对象范围（undefined = 全局模式，保留原语义）。 */
  scopeClassIds?: number[];
}

export default function PropertyTab({
  classes,
  refreshClasses,
  scopeClassIds,
}: PropertyTabProps) {
  const { t, locale } = useTranslation();
  const [properties, setProperties] = useState<OntologyProperty[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<OntologyProperty | null>(null);
  const [form] = Form.useForm<PropertyFormValues>();

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      // 全局端点一次拉全量（每条自带 classId），前端过滤到当前类列表。
      // 旧实现逐类循环调 listPropertiesByClass：N 类 = N 次串行请求（生产 36 类
      // 明显卡顿），与 OntologyPropertyAdminPage 用全局端点规避 N+1 是同一修法。
      // 全局端点不含软删类过滤，按当前类 id 收窄以保持旧行为。
      const classIds = new Set(classes.map((c) => c.id));
      const all = await listAllProperties();
      setProperties(all.filter((p) => classIds.has(p.classId)));
    } catch {
      // 错误已由拦截器提示
    } finally {
      setLoading(false);
    }
  }, [classes]);

  useEffect(() => {
    if (classes.length > 0) {
      void loadAll();
    } else {
      setProperties([]);
    }
  }, [classes, loadAll]);

  const dataTypeOptions = DATA_TYPE_OPTIONS.map((o) => ({
    value: o.value,
    label: t(`enums.dataType.${o.labelKey}`),
  }));

  const [filters, setFilters] = useState<FilterValues>({});
  // 标准分页（与类/指标/关联/语义关系四个 Tab 同一套）：每页 20 条 + 总条数 +
  // 每页条数选择 + 快速跳页（见 utils/useTablePagination）。
  const { pagination, setPage } = useTablePagination();
  const updateFilter = useCallback(
    (k: string, v: string) => {
      setFilters((prev) => ({ ...prev, [k]: v }));
      // 命中数变化后回到第 1 页（保留用户选的每页条数），否则可能停在空页上。
      setPage(1);
    },
    [setPage]
  );
  const resetFilters = useCallback(() => setFilters({}), []);
  // ONT-02：对象范围过滤（全局模式恒真 ⇒ 原语义不变）。
  const scope = useMemo(() => scopeSetOf(scopeClassIds), [scopeClassIds]);
  const scopeKey = scopeKeyOf(scopeClassIds);
  const filteredProperties = useMemo(
    () =>
      filterProperties(properties, filters).filter((p) =>
        isInScope([p.classId], scope)
      ),
    [properties, filters, scope]
  );
  // 范围切换 ⇒ 清理旧筛选与分页（不串用上一对象的缓存）。
  useEffect(() => {
    setFilters({});
    setPage(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scopeKey]);
  const propertyFilterFields: FilterField[] = [
    { key: "propertyName", label: t("forms.ontology.propertyLabels.propertyName") },
    { key: "propertyAlias", label: t("forms.ontology.propertyLabels.propertyAlias") },
    { key: "sourceColumn", label: t("forms.ontology.propertyLabels.sourceColumn") },
    { key: "unit", label: t("forms.ontology.propertyLabels.unit") },
    {
      key: "classId",
      label: t("forms.ontology.propertyLabels.classId"),
      type: "select",
      options: classOptions(classes, locale).map((o) => ({ value: String(o.value), label: o.label })),
    },
    {
      key: "dataType",
      label: t("forms.ontology.propertyLabels.dataType"),
      type: "select",
      options: dataTypeOptions,
    },
  ];

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    void form.setFieldsValue(EMPTY_PROPERTY_FORM);
    setModalOpen(true);
  };

  const openEdit = (record: OntologyProperty) => {
    setEditing(record);
    void form.setFieldsValue({
      classId: record.classId,
      propertyName: record.propertyName,
      propertyAlias: record.propertyAlias ?? "",
      dataType: record.dataType as DataType,
      sourceColumn: record.sourceColumn ?? "",
      unit: record.unit ?? "",
      isPrimaryKey: record.isPrimaryKey,
      isForeignKey: record.isForeignKey,
      refClassId: record.refClassId ?? undefined,
    });
    setModalOpen(true);
  };

  const handleDelete = async (id: number) => {
    try {
      await deleteProperty(id);
      void message.success(t("toast.deleted"));
      void loadAll();
    } catch {
      // 错误已由拦截器提示
    }
  };

  const handleSubmit = async () => {
    try {
      const values = await form.validateFields();
      // 勾了外键却没选引用类会造出「is_foreign_key=true + ref_class_id=NULL」的
      // 无效组合：DQ 规则生成器遇到它会把属性列进 blocked[] 并报「缺少 ref_class」
      // （data_quality_rule_generator.py:242）。拦在保存前，别让用户造出来。
      if (values.isForeignKey && !values.refClassId) {
        void message.error(t("forms.ontology.propertyLabels.refClassRequired"));
        return;
      }
      const payload: OntologyPropertyCreate = {
        classId: values.classId,
        propertyName: values.propertyName,
        propertyAlias: values.propertyAlias || undefined,
        dataType: values.dataType,
        sourceColumn: values.sourceColumn || undefined,
        unit: values.unit || undefined,
        isPrimaryKey: values.isPrimaryKey,
        isForeignKey: values.isForeignKey,
        refClassId: values.refClassId,
      };
      if (editing) {
        const updatePayload: OntologyPropertyUpdate = {
          propertyName: payload.propertyName,
          propertyAlias: payload.propertyAlias,
          dataType: payload.dataType,
          sourceColumn: payload.sourceColumn,
          // 显式 null = 清空（undefined 会被 axios 丢弃 ⇒ 后端 exclude_unset 静默保留旧单位）。
          unit: values.unit || null,
          isPrimaryKey: payload.isPrimaryKey,
          isForeignKey: payload.isForeignKey,
          // ⚠️ 必须显式传 null 而非 undefined：后端 OntologyPropertyUpdate 走
          // exclude_unset，undefined = 「不修改」，用户清空选择器后旧引用类会残留。
          // 与 disableThinking 的 false/undefined 是同一类坑。
          refClassId: values.refClassId ?? null,
        };
        await updateProperty(editing.id, updatePayload);
        void message.success(t("toast.updated"));
      } else {
        await createProperty(payload);
        void message.success(t("toast.created"));
      }
      setModalOpen(false);
      void loadAll();
      await refreshClasses();
    } catch (err) {
      if (err instanceof Error && err.message.includes(t("forms.required"))) return;
    }
  };

  // 列宽口径同 ClassTab（2026-12-21）：操作列最前 + 显式定宽 + 合计作 scroll.x
  // ⇒ 容器够宽不出横向滚动条；长文本换行（.cell-wrap：左对齐 + 上下居中）。
  const columns = [
    {
      title: t("forms.ontology.propertyColumns.actions"),
      width: 96,
      render: (_: unknown, record: OntologyProperty) => (
        <Space size={4} wrap>
          <Button size="small" onClick={() => openEdit(record)}>
            {t("common.edit")}
          </Button>
          <Popconfirm
            title={t("forms.ontology.deleteConfirm")}
            onConfirm={() => void handleDelete(record.id)}
          >
            <Button size="small" danger>
              {t("common.delete")}
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
    { title: t("forms.ontology.propertyColumns.id"), dataIndex: "id", width: 56 },
    {
      title: t("forms.ontology.propertyColumns.classId"),
      dataIndex: "classId",
      width: 130,
      render: (classId: number) =>
        classes.find((c) => c.id === classId)?.className ?? `ID:${classId}`,
    },
    {
      title: t("forms.ontology.propertyColumns.propertyName"),
      dataIndex: "propertyName",
      width: 190,
    },
    {
      title: t("forms.ontology.propertyColumns.propertyAlias"),
      dataIndex: "propertyAlias",
      width: 150,
    },
    {
      title: t("forms.ontology.propertyColumns.dataType"),
      dataIndex: "dataType",
      width: 100,
      render: (dt: DataType) => t(`enums.dataType.${dt}`),
    },
    {
      title: t("forms.ontology.propertyColumns.sourceColumn"),
      dataIndex: "sourceColumn",
      width: 150,
    },
    { title: t("forms.ontology.propertyColumns.unit"), dataIndex: "unit", width: 80 },
    {
      title: t("forms.ontology.propertyColumns.flags"),
      width: 80,
      render: (_: unknown, record: OntologyProperty) => (
        <Space size={4} wrap>
          {record.isPrimaryKey && <Tag color="blue">PK</Tag>}
          {record.isForeignKey && <Tag color="green">FK</Tag>}
        </Space>
      ),
    },
  ];

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 16 }}>
        <span />
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => void loadAll()}>
            {t("common.refresh")}
          </Button>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={openCreate}
            disabled={classes.length === 0}
          >
            {t("forms.ontology.addPropertyButton")}
          </Button>
        </Space>
      </div>
      {classes.length === 0 && (
        <div style={{ marginBottom: 8, color: "#faad14" }}>
          {t("forms.ontology.propertyEmptyHint")}
        </div>
      )}
      <FilterBar
        fields={propertyFilterFields}
        values={filters}
        onChange={updateFilter}
        onReset={resetFilters}
      />
      <Table
        // 横向滚动兜底：窄容器（抽屉/侧栏）里宁可横向滚动，
        // 也不压扁列宽（压扁会让中文逐字竖排并溢出单元格）
        // ⇒ x 取各列宽合计：96+56+130+190+150+100+150+80+80 = 1032
        scroll={{ x: 1032 }}
        className="cell-wrap"
        rowKey="id"
        loading={loading}
        dataSource={filteredProperties}
        columns={columns}
        pagination={pagination}
      />
      <Modal
        title={
          editing
            ? t("forms.ontology.editPropertyModalTitle")
            : t("forms.ontology.addPropertyModalTitle")
        }
        open={modalOpen}
        onOk={() => void handleSubmit()}
        onCancel={() => setModalOpen(false)}
        width={520}
        destroyOnHidden
      >
        <Form form={form} layout="vertical">
          <Form.Item
            name="classId"
            label={t("forms.ontology.propertyLabels.classId")}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Select
              placeholder={t("forms.ontology.propertyPlaceholders.classId")}
              options={classOptions(classes, locale)}
              disabled={!!editing}
            />
          </Form.Item>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item
                name="propertyName"
                label={t("forms.ontology.propertyLabels.propertyName")}
                rules={[{ required: true, message: t("forms.required") }]}
              >
                <Input placeholder={t("forms.ontology.propertyPlaceholders.propertyName")} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item
                name="propertyAlias"
                label={t("forms.ontology.propertyLabels.propertyAlias")}
              >
                <Input placeholder={t("forms.ontology.propertyPlaceholders.propertyAlias")} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item
                name="dataType"
                label={t("forms.ontology.propertyLabels.dataType")}
                rules={[{ required: true, message: t("forms.required") }]}
              >
                <Select options={dataTypeOptions} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item
                name="sourceColumn"
                label={t("forms.ontology.propertyLabels.sourceColumn")}
              >
                <Input placeholder={t("forms.ontology.propertyPlaceholders.sourceColumn")} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item
                name="unit"
                label={t("forms.ontology.propertyLabels.unit")}
                tooltip={t("forms.ontology.propertyLabels.unitHint")}
              >
                <Input placeholder={t("forms.ontology.propertyPlaceholders.unit")} />
              </Form.Item>
            </Col>
          </Row>
          <Space>
            <Form.Item name="isPrimaryKey" valuePropName="checked" noStyle>
              <Checkbox>{t("forms.ontology.propertyLabels.isPrimaryKey")}</Checkbox>
            </Form.Item>
            <Form.Item name="isForeignKey" valuePropName="checked" noStyle>
              <Checkbox>{t("forms.ontology.propertyLabels.isForeignKey")}</Checkbox>
            </Form.Item>
          </Space>
          {/* 引用类（2026-10-03）：外键勾选框存在但没有目标类选择器，导致
              「勾了外键却填不了指向谁」——属性停在 ref_class_id=NULL，
              schema 文本渲染不出 [FK → 目标]，LLM 拿不到任何关联信号。
              下拉列出**全部**类（不按 JOIN 边收窄）：外键语义独立于 JOIN 边，
              有些外键只服务参照完整性校验、不参与 NL2SQL 跨表关联。 */}
          <Form.Item
            name="refClassId"
            label={t("forms.ontology.propertyLabels.refClassId")}
            tooltip={t("forms.ontology.propertyLabels.refClassIdHint")}
            extra={<span className="property-tab-ref-hint">{t("forms.ontology.propertyLabels.refClassIdWarning")}</span>}
          >
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t("forms.ontology.propertyLabels.refClassPlaceholder")}
              options={classOptions(classes, locale)}
            />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
