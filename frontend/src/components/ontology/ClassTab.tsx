import { useEffect, useRef, useState, useCallback, useMemo } from "react";
import {
  Table,
  Button,
  Modal,
  Form,
  Input,
  Select,
  Space,
  Tag,
  Tooltip,
  Popconfirm,
  App,
} from "antd";
import {
  ApiOutlined,
  PlusOutlined,
  ReloadOutlined,
  SyncOutlined,
} from "@ant-design/icons";
import {
  createClass,
  updateClass,
  deleteClass,
  restoreClass,
  listClasses,
  listClassVersions,
  syncClassEmbedding,
  syncMissingEmbeddings,
  syncMissingGraph,
} from "../../api/ontology";
import type {
  ObjectType,
  OntologyClass,
  OntologyClassCreate,
  OntologyClassUpdate,
} from "../../types/ontology";
import { OBJECT_TYPE_OPTIONS } from "../../types/ontology";
import { useTranslation } from "../../i18n";
import { useAuthStore } from "../../stores/authStore";
import FilterBar from "./FilterBar";
import type { FilterField } from "./FilterBar";
import { filterClasses } from "../../utils/ontologyFilter";
import type { FilterValues } from "../../utils/ontologyFilter";
import { useTablePagination } from "../../utils/useTablePagination";
import { classOptions } from "./classOptions";
import { isInScope, scopeKeyOf, scopeSetOf } from "./objectScope";

const { TextArea } = Input;

/** 对象类型 Tag 配色（Phase 3.4 治理字段）。 */
const OBJECT_TYPE_TAG_COLOR: Record<ObjectType, string> = {
  Master: "blue",
  Transaction: "green",
  Reference: "orange",
  Event: "default",
};

interface ClassFormValues {
  className: string;
  classAlias: string;
  description: string;
  sourceTable: string;
  parentClassId: number | undefined;
  objectType: ObjectType | undefined;
  objectOwner: string;
}

const EMPTY_CLASS_FORM: ClassFormValues = {
  className: "",
  classAlias: "",
  description: "",
  sourceTable: "",
  parentClassId: undefined,
  objectType: undefined,
  objectOwner: "",
};

export interface ClassTabProps {
  classes: OntologyClass[];
  refreshClasses: () => Promise<void>;
  /** fix-class-tombstone-restore：true → ClassTab 自管拉取包含墓碑的列表 */
  includeExpired?: boolean;
  /** ONT-02：对象范围（undefined = 全局模式，保留原语义）。 */
  scopeClassIds?: number[];
}

export default function ClassTab({
  classes,
  refreshClasses,
  includeExpired = false,
  scopeClassIds,
}: ClassTabProps) {
  const { t, locale } = useTranslation();
  // 同步入口仅 admin：后端 4 个同步端点已 requireAdmin，UI 同步隐藏（仅影响可见性，
  // 真正的权限校验在服务端）。
  const user = useAuthStore((s) => s.user);
  const isAdmin = (user?.roles ?? []).includes("admin");
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<OntologyClass | null>(null);
  const [form] = Form.useForm<ClassFormValues>();
  // 表格数据源：按 includeExpired 独立拉取（不影响父类传给 PropertyTab/JoinTab 等的 classes）
  const [displayedClasses, setDisplayedClasses] = useState<OntologyClass[]>(classes);
  const [restoringIds, setRestoringIds] = useState<number[]>([]);
  // 动态主题：App.useApp() 返回的 message 能跟随 ConfigProvider theme/消息样式，
  // 替代从 antd 顶层 import 的静态 message（5.x 起会有"Static function can not
  // consume context"的运行时警告）。
  const { message } = App.useApp();
  // 版本管理（Phase 6）：版本切换弹窗
  const [versionsModalOpen, setVersionsModalOpen] = useState(false);
  const [versions, setVersions] = useState<OntologyClass[]>([]);
  const [versionsLoading, setVersionsLoading] = useState(false);
  const [versionsOf, setVersionsOf] = useState<string | null>(null);
  const [filters, setFilters] = useState<FilterValues>({});
  // 标准分页（与属性/指标/关联/语义关系四个 Tab 同一套）：每页 20 条 + 总条数 +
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
  const filteredClasses = useMemo(
    () =>
      filterClasses(displayedClasses, filters).filter((c) =>
        isInScope([c.id], scope)
      ),
    [displayedClasses, filters, scope]
  );
  // 范围切换 ⇒ 清理旧筛选与分页（不串用上一对象的缓存）。
  useEffect(() => {
    setFilters({});
    setPage(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scopeKey]);
  // 向量同步：单条进行中的类 id 集合 + 批量对账进行中标记
  const [syncingIds, setSyncingIds] = useState<number[]>([]);
  const [batchSyncing, setBatchSyncing] = useState(false);
  const [graphSyncing, setGraphSyncing] = useState(false);

  const handleSyncEmbedding = useCallback(
    async (record: OntologyClass) => {
      setSyncingIds((prev) => [...prev, record.id]);
      try {
        await syncClassEmbedding(record.id);
        message.success(
          t("forms.ontology.syncEmbeddingSuccess", { name: record.className })
        );
      } catch {
        // 错误已由拦截器提示
      } finally {
        setSyncingIds((prev) => prev.filter((id) => id !== record.id));
      }
    },
    [message, t]
  );

  const handleSyncMissing = useCallback(async () => {
    setBatchSyncing(true);
    try {
      const result = await syncMissingEmbeddings();
      const missingTotal = result.missingCount + result.missingPropertyCount;
      if (missingTotal === 0) {
        message.info(
          t("forms.ontology.syncMissingNone", {
            total: result.totalClasses,
            propTotal: result.totalProperties,
          })
        );
      } else if (result.failedCount === 0 && result.failedPropertyCount === 0) {
        message.success(
          t("forms.ontology.syncMissingSuccess", {
            classSynced: result.missingCount,
            propSynced: result.missingPropertyCount,
          })
        );
      } else {
        message.warning(
          t("forms.ontology.syncMissingPartial", {
            synced: result.syncedCount,
            failed: result.failedCount + result.failedPropertyCount,
          })
        );
      }
    } catch {
      // 错误已由拦截器提示
    } finally {
      setBatchSyncing(false);
    }
  }, [message, t]);

  const handleSyncGraph = useCallback(async () => {
    setGraphSyncing(true);
    try {
      const result = await syncMissingGraph();
      const missingTotal =
        result.missingClassCount +
        result.missingPropertyCount +
        result.missingJoinCount +
        result.missingRelationCount;
      if (missingTotal === 0) {
        message.info(t("forms.ontology.syncGraphNone"));
      } else if (result.failedCount === 0) {
        message.success(
          t("forms.ontology.syncGraphSuccess", {
            classes: result.missingClassCount,
            properties: result.missingPropertyCount,
            edges:
              result.missingJoinCount + result.missingRelationCount,
          })
        );
      } else {
        message.warning(
          t("forms.ontology.syncGraphPartial", {
            synced: missingTotal - result.failedCount,
            failed: result.failedCount,
          })
        );
      }
    } catch {
      // 错误已由拦截器提示
    } finally {
      setGraphSyncing(false);
    }
  }, [message, t]);
  const classFilterFields: FilterField[] = [
    { key: "className", label: t("forms.ontology.classLabels.className") },
    { key: "classAlias", label: t("forms.ontology.classLabels.classAlias") },
    { key: "sourceTable", label: t("forms.ontology.classLabels.sourceTable") },
    { key: "description", label: t("forms.ontology.classLabels.description") },
  ];

  // fix-class-tombstone-restore：load() 现在拉取自管数据 + 触发父组件刷新活类列表。
  // 父类传来的 `classes` 仅作 parentClassOptions 的源；表格数据源完全自管。
  const loadDisplayed = useCallback(async () => {
    setLoading(true);
    try {
      setDisplayedClasses(await listClasses({ includeExpired }));
    } catch {
      // 错误已由拦截器提示
    } finally {
      setLoading(false);
    }
  }, [includeExpired]);
  // 挂载/手动刷新：**只拉自己那份**列表。
  // ⚠️ 此前挂载时就 `Promise.all([loadDisplayed(), refreshClasses()])` ⇒ 自己与父
  // **并发打同一端点**（listClasses 默认带 includeExpired=false ⇒ 两条 URL 完全相同）
  // ⇒ 本地 30 次/分钟的 IP 限额下立刻 429「请求过于频繁」。
  // 父列表只在**写操作成功后**才需要刷新（那时父的活类列表确实变了）。
  const load = useCallback(async () => {
    await loadDisplayed();
  }, [loadDisplayed]);

  // 写操作（建/改/删/恢复）成功后：自身列表 + 父的活类列表一起刷
  const loadAndRefreshParent = useCallback(async () => {
    await Promise.all([loadDisplayed(), refreshClasses()]);
  }, [loadDisplayed, refreshClasses]);

  useEffect(() => {
    void load();
  }, [load]);

  // 把「写入表单的值」缓存到 ref，写入时机放到 Modal.afterOpenChange(true) 里。
  // 同步 setFieldsValue 在 Modal destroyOnHidden 重挂载时序里会触发 antd 警告
  // "Instance created by useForm is not connected to any Form element"——
  // jsdom 不复现，但真机会在 setTimeout 里抛 warn。
  const pendingFormValues = useRef<Partial<ClassFormValues> | null>(null);

  const openCreate = () => {
    setEditing(null);
    // destroyOnHidden 下每次打开都是全新表单（initialValues 已是空），
    // 不再经 afterOpenChange 重置——否则动画期间用户已输入的字符会被抹掉
    pendingFormValues.current = null;
    setModalOpen(true);
  };

  const openEdit = (record: OntologyClass) => {
    setEditing(record);
    pendingFormValues.current = {
      className: record.className,
      classAlias: record.classAlias ?? "",
      description: record.description ?? "",
      sourceTable: record.sourceTable ?? "",
      parentClassId: record.parentClassId ?? undefined,
      objectType: record.objectType ?? undefined,
      objectOwner: record.objectOwner ?? "",
    };
    setModalOpen(true);
  };

  /** 收集 classId 的所有后代 id（用于父类下拉排除，防止成环）。 */
  const collectDescendantIds = (classId: number): Set<number> => {
    const childrenMap = new Map<number, number[]>();
    for (const c of classes) {
      if (c.parentClassId != null) {
        const arr = childrenMap.get(c.parentClassId) ?? [];
        arr.push(c.id);
        childrenMap.set(c.parentClassId, arr);
      }
    }
    const result = new Set<number>();
    const stack = [classId];
    while (stack.length > 0) {
      const id = stack.pop() as number;
      for (const childId of childrenMap.get(id) ?? []) {
        if (!result.has(childId)) {
          result.add(childId);
          stack.push(childId);
        }
      }
    }
    return result;
  };

  /** 父类下拉选项：排除当前编辑类及其后代，避免成环。 */
  const parentClassOptions = (() => {
    const excluded = new Set<number>();
    if (editing) {
      excluded.add(editing.id);
      for (const id of collectDescendantIds(editing.id)) {
        excluded.add(id);
      }
    }
    return classOptions(classes.filter((c) => !excluded.has(c.id)), locale);
  })();

  const handleDelete = async (id: number) => {
    try {
      await deleteClass(id);
      void message.success(t("toast.deleted"));
      void loadAndRefreshParent();
    } catch {
      // 错误已由拦截器提示
    }
  };

  const handleRestore = async (id: number) => {
    setRestoringIds((prev) => [...prev, id]);
    try {
      await restoreClass(id);
      void message.success(t("forms.ontology.restored"));
      void loadAndRefreshParent();
    } catch {
      // 错误已由拦截器提示
    } finally {
      setRestoringIds((prev) => prev.filter((x) => x !== id));
    }
  };

  const handleSubmit = async () => {
    try {
      const values = await form.validateFields();
      const payload: OntologyClassCreate = {
        className: values.className,
        classAlias: values.classAlias || undefined,
        description: values.description || undefined,
        sourceTable: values.sourceTable || undefined,
        parentClassId: values.parentClassId,
        // 治理字段：清空（undefined/空串）映射为 null 显式提交，后端落 NULL
        // （若用 undefined 会被 JSON.stringify 丢弃，exclude_unset 视为未修改，清空不生效）
        objectType: values.objectType ?? null,
        objectOwner: values.objectOwner || null,
      };
      if (editing) {
        const updatePayload: OntologyClassUpdate = { ...payload };
        await updateClass(editing.id, updatePayload);
        void message.success(t("toast.versionUpdated"));
      } else {
        await createClass(payload);
        void message.success(t("toast.created"));
      }
      setModalOpen(false);
      void loadAndRefreshParent();
    } catch (err) {
      if (err instanceof Error && err.message.includes(t("forms.required"))) return;
      // 其他错误已由拦截器提示
    }
  };

  /** Phase 6：打开版本切换弹窗，列出该类全部历史版本（只读）。 */
  const openVersions = async (record: OntologyClass) => {
    setVersionsOf(record.className);
    setVersionsModalOpen(true);
    setVersionsLoading(true);
    try {
      setVersions(await listClassVersions(record.className));
    } catch {
      // 错误已由拦截器提示
      setVersions([]);
    } finally {
      setVersionsLoading(false);
    }
  };

  const columns = [
    { title: t("forms.ontology.classColumns.id"), dataIndex: "id", width: 60 },
    { title: t("forms.ontology.classColumns.className"), dataIndex: "className" },
    { title: t("forms.ontology.classColumns.classAlias"), dataIndex: "classAlias" },
    {
      title: t("forms.ontology.classColumns.version"),
      dataIndex: "version",
      width: 80,
      render: (v: number) =>
        v && v > 1 ? (
          <Tag color="blue">{t("forms.ontology.classColumns.versionTag", { version: v })}</Tag>
        ) : (
          t("forms.ontology.classColumns.versionTag", { version: 1 })
        ),
    },
    {
      title: t("forms.ontology.classColumns.validFrom"),
      dataIndex: "validFrom",
      width: 170,
      render: (s: string | null) => (s ? new Date(s).toLocaleString("zh-CN") : "-"),
    },
    {
      title: t("forms.ontology.classColumns.parentClassId"),
      dataIndex: "parentClassId",
      width: 120,
      render: (id: number | null) =>
        id ? classes.find((c) => c.id === id)?.className ?? `ID:${id}` : "-",
    },
    { title: t("forms.ontology.classColumns.sourceTable"), dataIndex: "sourceTable" },
    {
      title: t("forms.ontology.classColumns.objectType"),
      dataIndex: "objectType",
      width: 130,
      render: (v: ObjectType | null) =>
        v ? (
          <Tag color={OBJECT_TYPE_TAG_COLOR[v]}>{t(`enums.objectType.${v}`)}</Tag>
        ) : (
          t("common.dash")
        ),
    },
    {
      title: t("forms.ontology.classColumns.objectOwner"),
      dataIndex: "objectOwner",
      width: 130,
      render: (v: string | null) => v || t("common.dash"),
    },
    {
      title: t("forms.ontology.classColumns.description"),
      dataIndex: "description",
      width: 280,
      ellipsis: { showTitle: false },
      render: (v: string | null) =>
        v ? (
          <Tooltip placement="topLeft" title={v}>
            {v}
          </Tooltip>
        ) : (
          t("common.dash")
        ),
    },
    ...(includeExpired
      ? [
          {
            title: t("forms.ontology.classColumns.status"),
            dataIndex: "validTo",
            width: 90,
            render: (v: string | null) =>
              v != null ? (
                <Tag color="red">{t("forms.ontology.statusDeleted")}</Tag>
              ) : (
                <Tag color="green">{t("forms.ontology.statusActive")}</Tag>
              ),
          },
        ]
      : []),
    {
      title: t("forms.ontology.classColumns.actions"),
      width: 230,
      render: (_: unknown, record: OntologyClass) => (
        <Space>
          <Button size="small" onClick={() => openEdit(record)}>
            {t("common.edit")}
          </Button>
          <Button size="small" onClick={() => void openVersions(record)}>
            {t("common.version")}
          </Button>
          {isAdmin && (
            <Button
              size="small"
              icon={<SyncOutlined />}
              loading={syncingIds.includes(record.id)}
              onClick={() => void handleSyncEmbedding(record)}
            >
              {t("forms.ontology.syncEmbedding")}
            </Button>
          )}
          {record.validTo != null ? (
            <Popconfirm
              title={t("forms.ontology.restoreConfirm")}
              okText={t("common.confirm")}
              cancelText={t("common.cancel")}
              onConfirm={() => void handleRestore(record.id)}
            >
              <Button
                size="small"
                type="primary"
                ghost
                loading={restoringIds.includes(record.id)}
              >
                {t("forms.ontology.restore")}
              </Button>
            </Popconfirm>
          ) : (
            <Popconfirm
              title={t("forms.ontology.deleteConfirm")}
              okText={t("common.confirm")}
              cancelText={t("common.cancel")}
              onConfirm={() => void handleDelete(record.id)}
            >
              <Button size="small" danger>
                {t("common.delete")}
              </Button>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ];

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 16 }}>
        <span />
        <Space>
          {isAdmin && (
            <Button
              icon={<SyncOutlined />}
              loading={batchSyncing}
              onClick={() => void handleSyncMissing()}
            >
              {t("forms.ontology.syncMissingEmbeddings")}
            </Button>
          )}
          {isAdmin && (
            <Button
              icon={<ApiOutlined />}
              loading={graphSyncing}
              onClick={() => void handleSyncGraph()}
            >
              {t("forms.ontology.syncGraphButton")}
            </Button>
          )}
          <Button icon={<ReloadOutlined />} onClick={() => void load()}>
            {t("common.refresh")}
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            {t("forms.ontology.addClassButton")}
          </Button>
        </Space>
      </div>
      <FilterBar
        fields={classFilterFields}
        values={filters}
        onChange={updateFilter}
        onReset={resetFilters}
      />
      <Table
        // 横向滚动兜底：窄容器（抽屉/侧栏）里宁可横向滚动，
        // 也不压扁列宽（压扁会让中文逐字竖排并溢出单元格）
        scroll={{ x: "max-content" }}
        rowKey="id"
        loading={loading}
        dataSource={filteredClasses}
        columns={columns}
        pagination={pagination}
      />
      <Modal
        title={editing ? t("forms.ontology.editClassModalTitle") : t("forms.ontology.addClassModalTitle")}
        open={modalOpen}
        onOk={() => void handleSubmit()}
        onCancel={() => setModalOpen(false)}
        width={480}
        destroyOnHidden
        afterOpenChange={(open) => {
          // 弹窗完全打开后再写值——此时 Form 子组件已挂载，
          // setFieldsValue 不会再触发 "useForm not connected" 警告。
          if (open && pendingFormValues.current) {
            void form.setFieldsValue(pendingFormValues.current);
            pendingFormValues.current = null;
          }
        }}
      >
        <Form form={form} layout="vertical" initialValues={EMPTY_CLASS_FORM}>
          <Form.Item
            name="className"
            label={t("forms.ontology.classLabels.className")}
            rules={[{ required: true, message: t("forms.required") }]}
          >
            <Input placeholder={t("forms.ontology.classPlaceholders.className")} />
          </Form.Item>
          <Form.Item name="classAlias" label={t("forms.ontology.classLabels.classAlias")}>
            <Input placeholder={t("forms.ontology.classPlaceholders.classAlias")} />
          </Form.Item>
          <Form.Item name="sourceTable" label={t("forms.ontology.classLabels.sourceTable")}>
            <Input placeholder={t("forms.ontology.classPlaceholders.sourceTable")} />
          </Form.Item>
          <Form.Item name="objectType" label={t("forms.ontology.classLabels.objectType")}>
            <Select
              allowClear
              placeholder={t("forms.ontology.classPlaceholders.objectType")}
              options={OBJECT_TYPE_OPTIONS.map((o) => ({
                value: o.value,
                label: t(`enums.objectType.${o.labelKey}`),
              }))}
            />
          </Form.Item>
          <Form.Item name="objectOwner" label={t("forms.ontology.classLabels.objectOwner")}>
            <Input placeholder={t("forms.ontology.classPlaceholders.objectOwner")} />
          </Form.Item>
          <Form.Item
            name="parentClassId"
            label={t("forms.ontology.classLabels.parentClassId")}
          >
            <Select
              allowClear
              placeholder={t("forms.ontology.classPlaceholders.parentClassId")}
              options={parentClassOptions}
            />
          </Form.Item>
          <Form.Item name="description" label={t("forms.ontology.classLabels.description")}>
            <TextArea rows={3} placeholder={t("forms.ontology.classPlaceholders.description")} />
          </Form.Item>
        </Form>
      </Modal>
      {/* Phase 6：版本切换弹窗（只读历史快照） */}
      <Modal
        title={t("forms.ontology.versionsModalTitle", { name: versionsOf ?? "" })}
        open={versionsModalOpen}
        onCancel={() => setVersionsModalOpen(false)}
        footer={<Button onClick={() => setVersionsModalOpen(false)}>{t("common.close")}</Button>}
        width={720}
      >
        <Table<OntologyClass>
          // 横向滚动兜底：窄容器（抽屉/侧栏）里宁可横向滚动，
          // 也不压扁列宽（压扁会让中文逐字竖排并溢出单元格）
          scroll={{ x: "max-content" }}
          rowKey="id"
          loading={versionsLoading}
          dataSource={versions}
          pagination={false}
          size="small"
          columns={[
            {
              title: t("forms.ontology.versionColumns.version"),
              dataIndex: "version",
              width: 80,
              render: (v: number, row) =>
                row.validTo == null ? (
                  <Tag color="green">
                    {t("forms.ontology.classColumns.versionCurrentTag", { version: v })}
                  </Tag>
                ) : (
                  <Tag>{t("forms.ontology.classColumns.versionTag", { version: v })}</Tag>
                ),
            },
            {
              title: t("forms.ontology.versionColumns.validFrom"),
              dataIndex: "validFrom",
              width: 160,
              render: (s: string | null) => (s ? new Date(s).toLocaleString("zh-CN") : "-"),
            },
            {
              title: t("forms.ontology.versionColumns.validTo"),
              dataIndex: "validTo",
              width: 160,
              render: (s: string | null) => (s ? new Date(s).toLocaleString("zh-CN") : "-"),
            },
            { title: t("forms.ontology.versionColumns.description"), dataIndex: "description" },
          ]}
        />
      </Modal>
    </>
  );
}
