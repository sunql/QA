import { useEffect, useRef, useState, useCallback, useMemo } from "react";
import {
  Table,
  Button,
  Modal,
  Form,
  Input,
  Select,
  Segmented,
  Space,
  Tag,
  Tooltip,
  Popconfirm,
  App,
} from "antd";
import {
  ApiOutlined,
  InfoCircleOutlined,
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
  getClassGrouping,
} from "../../api/ontology";
import { listOrganizations } from "../../api/organizations";
import { listUsers } from "../../api/users";
import ClassCardGrid from "./ClassCardGrid";
import ClassDetailDrawer from "./ClassDetailDrawer";
import type {
  ClassGroupingDimension,
  ClassMissingField,
  OntologyClassCard,
  OntologyClassGrouping,
} from "../../types/ontologyClassGrouping";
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
  /** 责任部门（organizations.code）—— V1.2 §3.1 维护元数据 */
  responsibleDepartment: string | undefined;
  /** 责任人（users.username） */
  responsibleUser: string | undefined;
}

const EMPTY_CLASS_FORM: ClassFormValues = {
  className: "",
  classAlias: "",
  description: "",
  sourceTable: "",
  parentClassId: undefined,
  objectType: undefined,
  objectOwner: "",
  responsibleDepartment: undefined,
  responsibleUser: undefined,
};

/** 缺项 → 表单字段名（「去维护」定位用）。 */
const MISSING_TO_FIELD: Record<ClassMissingField, "objectType" | "responsibleDepartment" | "responsibleUser"> = {
  objectType: "objectType",
  department: "responsibleDepartment",
  user: "responsibleUser",
};

export interface ClassTabProps {
  classes: OntologyClass[];
  refreshClasses: () => Promise<void>;
  /** fix-class-tombstone-restore：true → ClassTab 自管拉取包含墓碑的列表 */
  includeExpired?: boolean;
  /** ONT-02：对象范围（undefined = 全局模式，保留原语义）。 */
  scopeClassIds?: number[];
  /**
   * 选中的类 id（详情抽屉）—— 由**页面**持有（本体管理页把它写进 URL ⇒ 深链）。
   * null/undefined = 关闭。
   */
  detailClassId?: number | null;
  /** 详情选中态变化（页面据此更新 URL 参数） */
  onDetailChange?: (classId: number | null, card?: OntologyClassCard) => void;
}

export default function ClassTab({
  classes,
  refreshClasses,
  includeExpired = false,
  scopeClassIds,
  detailClassId = null,
  onDetailChange,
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
  // V1.2 §3.1：类卡片视图（列表 ⇄ 卡片切换；卡片按类型/按责任两种维度分组）
  const [viewMode, setViewMode] = useState<"list" | "card">("list");
  const [grouping, setGrouping] = useState<OntologyClassGrouping | null>(null);
  const [groupingLoading, setGroupingLoading] = useState(false);
  const [groupingDimension, setGroupingDimension] = useState<ClassGroupingDimension>("type");
  const [onlyPending, setOnlyPending] = useState(false);
  // 类详情抽屉（计划 §3.1「标题进入类详情」）
  // 类详情抽屉（计划 §3.1「标题进入类详情」）：
  // - 抽屉**自己**持有打开态（点标题即开，不依赖页面）；
  // - 页面通过 detailClassId 传入**深链初始值**（?classId=<id>）⇒ 打开对应类；
  // - 打开/关闭都回调 onDetailChange ⇒ 页面据此同步 URL（可复制/可分享）。
  const [detailCard, setDetailCard] = useState<OntologyClassCard | null>(null);
  const [localDetailId, setLocalDetailId] = useState<number | null>(null);
  /** 最近一次「从卡片进入详情」的类 id ⇒ 深链 effect 据此免去再取一次分组数据。 */
  const openedFromCardIdRef = useRef<number | null>(null);
  // 责任部门 / 责任人选择项（V1.2 §3.1：存稳定标识，显示名）
  const [departmentOptions, setDepartmentOptions] = useState<{ value: string; label: string }[]>([]);
  const [userOptions, setUserOptions] = useState<{ value: string; label: string }[]>([]);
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
  // 列表与卡片**同一可见集合**（计划 §3.1）：本体类的读是**开放**的
  // （共享知识资产；只有写受 owner ACL 约束 —— 既有契约「非 admin 仍可读类与属性」，
  // 见 test_ontology_class_property_write_gate）⇒ 列表与卡片都显示全部类，
  // 不存在「列表能看到、卡片看不到」的裂缝。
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
  // 「去维护」定位的表单字段名（null = 不定位）
  const pendingFocusField = useRef<keyof ClassFormValues | null>(null);

  /** 加载卡片视图的分组数据（授权范围已在服务端裁剪）。 */
  const loadGrouping = useCallback(async (dimension: ClassGroupingDimension) => {
    setGroupingLoading(true);
    try {
      setGrouping(await getClassGrouping(dimension));
    } catch {
      // 失败不炸页面：卡片区留空 + 列表视图仍可用
      setGrouping(null);
    } finally {
      setGroupingLoading(false);
    }
  }, []);

  /** 拉分组数据（卡片视图需要；读开放 ⇒ 分组端点返回的就是全部类 + 分组）。 */
  useEffect(() => {
    if (viewMode !== "card") return;
    void loadGrouping(groupingDimension);
  }, [viewMode, groupingDimension, loadGrouping]);

  /**
   * 工具栏「刷新」：列表 **+ 卡片**（分组数据）都要重拉。
   * ⚠️ 只刷列表会让卡片视图停在旧快照（卡片的数据源是分组端点，不是列表）。
   */
  const refreshAll = useCallback(async () => {
    await load();
    if (viewMode === "card") await loadGrouping(groupingDimension);
  }, [load, loadGrouping, groupingDimension, viewMode]);

  /** 责任部门 / 责任人候选项（admin 页面才需要 ⇒ 只在打开表单时拉）。 */
  useEffect(() => {
    if (!modalOpen) return;
    let cancelled = false;
    void (async () => {
      try {
        const [orgs, usrs] = await Promise.all([listOrganizations(), listUsers()]);
        if (cancelled) return;
        setDepartmentOptions(orgs.map((o) => ({ value: o.code, label: o.name })));
        setUserOptions(
          usrs.map((u) => ({ value: u.username, label: u.displayName || u.username })),
        );
      } catch {
        // 候选取不到 ⇒ 退化为手填（不阻断维护）
        if (!cancelled) {
          setDepartmentOptions([]);
          setUserOptions([]);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [modalOpen]);

  /**
   * 深链：页面传入 detailClassId（如 ?classId=123）⇒ 打开对应类的详情抽屉。
   *
   * ⚠️ **URL 上的 classId 消失 ⇒ 必须关闭抽屉**（浏览器返回 / 同页去参导航）：
   * 否则抽屉会带着**陈旧 classId** 继续显示上一个类（V13-02）。
   * ⚠️ 换类 ⇒ 旧卡片的显示名不能再用（新类不能显示旧类的部门/责任人）。
   */
  useEffect(() => {
    setLocalDetailId(detailClassId ?? null);
    if (detailClassId == null) {
      setDetailCard(null);
      return;
    }
    setDetailCard((prev) => (prev && prev.id === detailClassId ? prev : null));
    // 从卡片进入 ⇒ 卡片上下文已在手里，不必再取一次分组数据
    if (openedFromCardIdRef.current === detailClassId) return;
    // 深链直达（无卡片上下文）⇒ 取一次分组数据，拿**服务端解析好的显示名**
    // （责任部门/责任人存的是标识；显示名只在分组端点解析）。
    let cancelled = false;
    void (async () => {
      try {
        const data = await getClassGrouping("type");
        if (cancelled) return;
        setDetailCard((prev) => {
          if (prev && prev.id === detailClassId) return prev;
          return data.classes.find((c) => c.id === detailClassId) ?? null;
        });
      } catch {
        // 取不到 ⇒ 抽屉退回显示标识（编码），不影响其他功能
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [detailClassId]);

  const openCreate = () => {
    setEditing(null);
    // destroyOnHidden 下每次打开都是全新表单（initialValues 已是空），
    // 不再经 afterOpenChange 重置——否则动画期间用户已输入的字符会被抹掉
    pendingFormValues.current = null;
    setModalOpen(true);
  };

  const openEdit = (record: OntologyClass, focusField?: ClassMissingField) => {
    setEditing(record);
    pendingFormValues.current = {
      className: record.className,
      classAlias: record.classAlias ?? "",
      description: record.description ?? "",
      sourceTable: record.sourceTable ?? "",
      parentClassId: record.parentClassId ?? undefined,
      objectType: record.objectType ?? undefined,
      objectOwner: record.objectOwner ?? "",
      responsibleDepartment: record.responsibleDepartment ?? undefined,
      responsibleUser: record.responsibleUser ?? undefined,
    };
    // 「去维护」：记住要定位的字段（弹窗打开后滚动 + 聚焦）
    pendingFocusField.current = focusField ? MISSING_TO_FIELD[focusField] : null;
    setModalOpen(true);
  };

  /** 卡片视图的「去维护」：按类 id 找回完整行再打开表单。 */
  const openMaintain = (card: OntologyClassCard, field: ClassMissingField) => {
    const row = displayedClasses.find((c) => c.id === card.id);
    if (row) {
      openEdit(row, field);
      return;
    }
    // 列表里没有这一行（授权范围外 / 列表未加载）⇒ 用卡片数据兜底打开
    openEdit(
      {
        id: card.id,
        className: card.className,
        classAlias: card.classAlias,
        description: null,
        sourceTable: null,
        parentClassId: null,
        objectType: (card.objectType as ObjectType | null) ?? null,
        objectOwner: null,
        responsibleDepartment: card.responsibleDepartment,
        responsibleUser: card.responsibleUser,
        createdBy: null,
        createdTime: null,
        updatedTime: null,
        version: 1,
        validFrom: null,
        validTo: null,
      },
      field,
    );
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
        // 责任部门 / 责任人（V1.2 §3.1）：**必须显式带上**，否则后端收不到
        // （exclude_unset 视为未修改 ⇒ 卡片一直「待维护」）。
        // 清空时显式传 null（同 objectType 的口径）⇒ 取消维护能落库。
        responsibleDepartment: values.responsibleDepartment ?? null,
        responsibleUser: values.responsibleUser ?? null,
        // ⚠️ **不再发 objectOwner**：它是 ACL 归属字段，服务端在创建时从
        // actor 部门派生、DTO 不接受 ⇒ 发了也被忽略（旧表单发它只是幻觉）。
      };
      if (editing) {
        const updatePayload: OntologyClassUpdate = { ...payload };
        await updateClass(editing.id, updatePayload);
      } else {
        await createClass(payload);
      }
      setModalOpen(false);
      void loadAndRefreshParent();
      // 卡片视图的分组/缺项标记也必须刷新 ⇒ 否则保存完仍显示「待维护」
      // ⚠️ 刷新放在 toast **之前**：toast 抛错不能连带跳过刷新（catch 会吞掉）。
      void loadGrouping(groupingDimension);
      void message.success(editing ? t("toast.versionUpdated") : t("toast.created"));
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

  // 列宽口径（2026-12-21）：显式定宽 + 合计作为 scroll.x ⇒
  //   · 容器够宽 ⇒ 表格铺满容器、**不出横向滚动条**；
  //   · 容器不够宽 ⇒ 仍可横向滚动兜底（保住「不压扁列宽」的旧约束，
  //     避免中文被挤成逐字竖排）。
  // 操作列**放最前**且收窄（按钮换行），其余长文本列允许换行（配合 .cell-wrap：
  // 左对齐 + 上下居中）。
  const columns = [
    {
      title: t("forms.ontology.classColumns.actions"),
      width: 96,
      render: (_: unknown, record: OntologyClass) => (
        <Space size={4} wrap>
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
    { title: t("forms.ontology.classColumns.id"), dataIndex: "id", width: 56 },
    {
      title: t("forms.ontology.classColumns.className"),
      dataIndex: "className",
      width: 150,
    },
    {
      title: t("forms.ontology.classColumns.classAlias"),
      dataIndex: "classAlias",
      width: 130,
    },
    {
      title: t("forms.ontology.classColumns.version"),
      dataIndex: "version",
      width: 72,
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
      width: 140,
      render: (s: string | null) => (s ? new Date(s).toLocaleString("zh-CN") : "-"),
    },
    {
      title: t("forms.ontology.classColumns.parentClassId"),
      dataIndex: "parentClassId",
      width: 120,
      render: (id: number | null) =>
        id ? classes.find((c) => c.id === id)?.className ?? `ID:${id}` : "-",
    },
    {
      title: t("forms.ontology.classColumns.sourceTable"),
      dataIndex: "sourceTable",
      width: 150,
    },
    {
      title: t("forms.ontology.classColumns.objectType"),
      dataIndex: "objectType",
      width: 88,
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
      width: 90,
      render: (v: string | null) => v || t("common.dash"),
    },
    {
      title: t("forms.ontology.classColumns.description"),
      dataIndex: "description",
      width: 220,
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
            width: 80,
            render: (v: string | null) =>
              v != null ? (
                <Tag color="red">{t("forms.ontology.statusDeleted")}</Tag>
              ) : (
                <Tag color="green">{t("forms.ontology.statusActive")}</Tag>
              ),
          },
        ]
      : []),
  ];

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 16 }}>
        <Segmented
          value={viewMode}
          onChange={(value) => setViewMode(value as "list" | "card")}
          options={[
            { value: "list", label: t("ontologyClassCard.view.list") },
            { value: "card", label: t("ontologyClassCard.view.card") },
          ]}
          data-testid="ontology-class-view-switch"
        />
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
          <Button icon={<ReloadOutlined />} onClick={() => void refreshAll()}>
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
      {viewMode === "card" ? (
        <ClassCardGrid
          grouping={grouping}
          dimension={groupingDimension}
          onDimensionChange={setGroupingDimension}
          onlyPending={onlyPending}
          onOnlyPendingChange={setOnlyPending}
          canEdit={isAdmin}
          onMaintain={openMaintain}
          loading={groupingLoading}
          filters={filters}
          onOpenDetail={(card) => {
            openedFromCardIdRef.current = card.id;
            setDetailCard(card);
            setLocalDetailId(card.id);
            onDetailChange?.(card.id, card);
          }}
        />
      ) : (
        <Table
          // 横向滚动兜底：窄容器（抽屉/侧栏）里宁可横向滚动，
          // 也不压扁列宽（压扁会让中文逐字竖排并溢出单元格）
          // ⇒ x 取各列宽**合计**（非 max-content）：容器够宽时表格铺满容器、
          //    不出横向滚动条；不够宽时才滚。
          //    合计 = 96+56+150+130+72+140+120+150+88+90+220 = 1312（含状态列 +80 = 1392）
          scroll={{ x: includeExpired ? 1392 : 1312 }}
          className="cell-wrap"
          rowKey="id"
          loading={loading}
          dataSource={filteredClasses}
          columns={columns}
          pagination={pagination}
        />
      )}
      <ClassDetailDrawer
        classId={localDetailId}
        card={detailCard}
        onClose={() => {
          setLocalDetailId(null);
          setDetailCard(null);
          onDetailChange?.(null);
        }}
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
          // 「去维护」：滚动并聚焦到首个缺项字段
          if (open && pendingFocusField.current) {
            const field = pendingFocusField.current;
            pendingFocusField.current = null;
            try {
              form.scrollToField(field);
              const instance = form.getFieldInstance(field) as
                | { focus?: () => void }
                | undefined;
              instance?.focus?.();
            } catch {
              // 字段还没挂载/不支持聚焦 ⇒ 忽略（表单仍可正常编辑）
            }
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
          {/* ⚠️ 「责任部门/人」= **ACL 归属**（object_owner）：创建时由服务端从
              操作者部门派生，**不可编辑**（改了也不会生效）。
              真正的责任部门/责任人在下面两个字段（V1.2 §3.1）⇒ 此处只读展示。 */}
          <Form.Item
            name="objectOwner"
            label={
              <Space size={4}>
                <span>{t("forms.ontology.classLabels.objectOwner")}</span>
                <Tooltip title={t("ontologyClassCard.field.aclOwnerHint")}>
                  <InfoCircleOutlined style={{ color: "var(--color-text-tertiary, #64748b)" }} />
                </Tooltip>
              </Space>
            }
          >
            <Input
              disabled
              placeholder={t("forms.ontology.classPlaceholders.objectOwner")}
              data-testid="ontology-class-form-acl-owner"
            />
          </Form.Item>
          {/* V1.2 §3.1：责任部门 / 责任人（维护元数据，与上面的 objectOwner
              （ACL 归属）不是一回事）—— 存稳定标识（组织 code / 用户名）。 */}
          <Form.Item
            name="responsibleDepartment"
            label={t("ontologyClassCard.field.department")}
          >
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t("ontologyClassCard.field.departmentPlaceholder")}
              options={departmentOptions}
              data-testid="ontology-class-form-department"
            />
          </Form.Item>
          <Form.Item name="responsibleUser" label={t("ontologyClassCard.field.user")}>
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t("ontologyClassCard.field.userPlaceholder")}
              options={userOptions}
              data-testid="ontology-class-form-user"
            />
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
          // 同主表口径：显式合计宽（modal 宽 720 ⇒ 合计 640 ⇒ 不出横向滚动条）
          // + .cell-wrap（换行 + 上下居中）
          scroll={{ x: 640 }}
          className="cell-wrap"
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
              width: 150,
              render: (s: string | null) => (s ? new Date(s).toLocaleString("zh-CN") : "-"),
            },
            {
              title: t("forms.ontology.versionColumns.validTo"),
              dataIndex: "validTo",
              width: 150,
              render: (s: string | null) => (s ? new Date(s).toLocaleString("zh-CN") : "-"),
            },
            {
              title: t("forms.ontology.versionColumns.description"),
              dataIndex: "description",
              width: 260,
            },
          ]}
        />
      </Modal>
    </>
  );
}
