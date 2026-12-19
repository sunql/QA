/**
 * 对象工作台页面（ONT-02.T04）。
 *
 * 布局：页头（名称 / 主域 / 责任 / 主类 / 版本）+ 左侧分组导航 + 字段侧栏 +
 * 正文五段（对象定义 / 数据与知识 / 业务能力 / 权限治理 / 版本与运行）。
 *
 * 交互约束：
 * - **迟到响应不覆写当前对象**（见 `useObjectWorkbench` 的请求序号）。
 * - **未保存切换**：抽屉内有未保存改动时关闭 ⇒ 弹确认；取消 ⇒ 内容保留。
 * - **焦点返回**：抽屉关闭后焦点回到触发元素。
 * - 未交付/不可用的能力**解释禁用**（服务端给的能力位 + 原因）。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  App,
  Button,
  Descriptions,
  Drawer,
  Empty,
  Space,
  Table,
  Tag,
  Tooltip,
} from "antd";
import { useTranslation } from "../../i18n";
import { listClasses } from "../../api/ontology";
import { useTablePagination } from "../../utils/useTablePagination";
import {
  attachWorkbenchKpis,
  detachWorkbenchKpi,
  listAttachableKpis,
  updateObjectWorkbenchField,
} from "../../api/objectWorkbench";
import { WorkbenchConflictError } from "../../api/objectWorkbench";
import type { OntologyClass } from "../../types/ontology";
import type {
  WorkbenchField,
  WorkbenchKpiOption,
} from "../../types/objectWorkbench";
import ClassTab from "../../components/ontology/ClassTab";
import PropertyTab from "../../components/ontology/PropertyTab";
import JoinTab from "../../components/ontology/JoinTab";
import SemanticRelationTab from "../../components/ontology/SemanticRelationTab";
import {
  ObjectKpiCreateDrawer,
  ObjectKpiDetailDrawer,
} from "./ObjectKpiDrawer";
import ObjectFieldTable from "./ObjectFieldTable";
import ObjectFieldDrawer, {
  type FieldConflict,
  type FieldDraft,
} from "./ObjectFieldDrawer";
import ObjectModelingWizard from "./ObjectModelingWizard";
import { useObjectWorkbench } from "./useObjectWorkbench";
import { EXTRA_WORKBENCH_SECTIONS } from "./objectWorkbenchSections";

const SECTION_KEYS = {
  definition: "objectWorkbench.sections.definition",
  data: "objectWorkbench.sections.data",
  capability: "objectWorkbench.sections.capability",
  governance: "objectWorkbench.sections.governance",
  version: "objectWorkbench.sections.version",
} as const;

const SECTIONS = Object.keys(SECTION_KEYS) as (keyof typeof SECTION_KEYS)[];
type SectionKey = keyof typeof SECTION_KEYS;


export interface ObjectWorkbenchPageProps {
  code: string;
  onBack?: () => void;
  onNavigate?: (code: string) => void;
}

export default function ObjectWorkbenchPage({
  code,
  onBack,
  onNavigate,
}: ObjectWorkbenchPageProps) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const { workbench, loading, error, reload } = useObjectWorkbench(code);
  const [section, setSection] = useState<SectionKey | string>("definition");
  // ONT-03 · 公共页签注册：探测哪些扩展页签**当前可用**（服务端开关关闭 ⇒
  // 该页签不出现 ⇒ 工作台回落到原页面，验收 C05 / C12）。
  const [enabledExtraKeys, setEnabledExtraKeys] = useState<string[]>([]);
  const [selectedFieldId, setSelectedFieldId] = useState<number | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState<FieldConflict | null>(null);
  const [wizardOpen, setWizardOpen] = useState(false);
  // 管理型本体页签（ClassTab / PropertyTab / JoinTab / SemanticRelationTab / MetricTab）
  // **不放进内容区**：它们是宽表（8~10 列），嵌在窄内容列里会被压成逐字竖排、
  // 还会横向溢出压住右侧字段侧栏（2026-12-15 本地反馈的截图）。⇒ 收进宽抽屉按需打开。
  const [manageDrawer, setManageDrawer] = useState<
    "class" | "property" | "relation" | null
  >(null);
  // ①「所属类」→「业务名」联动：选中的类 id（再点一次取消 ⇒ 回到全部）
  const [selectedClassId, setSelectedClassId] = useState<number | null>(null);
  // ② 字段搜索（原先在右侧栏，合并进字段表表头）
  const [fieldKeyword, setFieldKeyword] = useState("");
  // 业务能力：指标详情 / 新建指标（抽屉）
  const [kpiDetailId, setKpiDetailId] = useState<number | null>(null);
  const [kpiCreateOpen, setKpiCreateOpen] = useState(false);
  // 业务能力：可挂载指标清单（已有指标 ⇒ 显式关联到本对象）
  const [kpiOptions, setKpiOptions] = useState<WorkbenchKpiOption[]>([]);
  const [kpiBusy, setMetricBusy] = useState(false);
  // 业务能力（指标清单）与 数据与知识（关系清单）各自分页 —— 仓库统一分页模板
  const { pagination: metricPagination } = useTablePagination();
  const { pagination: relationPagination } = useTablePagination();
  const [ontologyClasses, setOntologyClasses] = useState<OntologyClass[]>([]);
  // 抽屉关闭后焦点回到触发元素。
  const triggerRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    void listClasses().then(setOntologyClasses).catch(() => setOntologyClasses([]));
  }, []);

  // 扩展页签可用性探测（一次���量；失败 ⇒ 不显示该页签）。
  useEffect(() => {
    let alive = true;
    void Promise.all(
      EXTRA_WORKBENCH_SECTIONS.map(async (entry) => ({
        key: entry.key,
        enabled: await entry.isEnabled(code).catch(() => false),
      })),
    ).then((results) => {
      if (!alive) return;
      setEnabledExtraKeys(
        results.filter((item) => item.enabled).map((item) => item.key),
      );
    });
    return () => {
      alive = false;
    };
  }, [code]);

  const scopeClassIds = useMemo(
    () => (workbench?.classes ?? []).map((item) => item.id),
    [workbench],
  );
  const scopedClasses = useMemo(
    () => ontologyClasses.filter((item) => scopeClassIds.includes(item.id)),
    [ontologyClasses, scopeClassIds],
  );

  const selectedField = useMemo(
    () => workbench?.fields.find((item) => item.id === selectedFieldId) ?? null,
    [workbench, selectedFieldId],
  );

  // ⚠️ workbench 在加载中为 null ⇒ 这两个 memo 必须在 null 早退**之前**声明
  //（hooks 顺序固定），故用可选链 + 空数组兜底。
  const siblingList = workbench?.siblings ?? [];
  const sameDomainSiblings = useMemo(
    () => siblingList.filter((item) => item.relation !== "RELATED"),
    [siblingList],
  );
  const relatedSiblings = useMemo(
    () => siblingList.filter((item) => item.relation === "RELATED"),
    [siblingList],
  );

  const openDrawer = useCallback((field: WorkbenchField, trigger: HTMLElement | null) => {
    triggerRef.current = trigger;
    setConflict(null);
    setSelectedFieldId(field.id);
    setDrawerOpen(true);
  }, []);

  const closeDrawer = useCallback(() => {
    setDrawerOpen(false);
    setConflict(null);
    // 焦点返回触发元素（键盘可达的硬要求）。
    const trigger = triggerRef.current;
    triggerRef.current = null;
    if (trigger && typeof trigger.focus === "function") trigger.focus();
  }, []);

  const saveField = useCallback(
    async (draft: FieldDraft) => {
      if (!workbench || !selectedField) return;
      setSaving(true);
      try {
        await updateObjectWorkbenchField(workbench.code, selectedField.id, {
          expectedRevision: selectedField.revision,
          businessName: draft.businessName,
          description: draft.description,
          unit: draft.unit,
          allowedValues: draft.allowedValues,
          sourceColumn: draft.sourceColumn,
        });
        setConflict(null);
        void message.success(t("objectWorkbench.messages.saved"));
        await reload();
      } catch (cause: unknown) {
        if (cause instanceof WorkbenchConflictError) {
          // 冲突：保留用户输入，展示服务端当前值。
          setConflict({
            code: cause.details.code,
            message:
              cause.details.code === "SHARED_FIELD_BLOCKED"
                ? t("objectWorkbench.messages.sharedBlocked", {
                    objects: (cause.details.impactObjectCodes ?? []).join("、"),
                  })
                : t("objectWorkbench.messages.conflict"),
            current: cause.details.current,
          });
          return;
        }
        void message.error(
          t("objectWorkbench.messages.saveFailed", {
            detail: cause instanceof Error ? cause.message : String(cause),
          }),
        );
      } finally {
        setSaving(false);
      }
    },
    [message, reload, selectedField, t, workbench],
  );

  const loadKpiOptions = useCallback(async () => {
    if (!workbench) return;
    try {
      setKpiOptions(await listAttachableKpis(workbench.code));
    } catch {
      setKpiOptions([]);
    }
  }, [workbench]);

  useEffect(() => {
    if (section === "capability") void loadKpiOptions();
  }, [section, loadKpiOptions]);

  const attachKpi = useCallback(
    async (metricId: number) => {
      if (!workbench) return;
      setMetricBusy(true);
      try {
        await attachWorkbenchKpis(workbench.code, [metricId]);
        await Promise.all([loadKpiOptions(), reload()]);
        void message.success(t("objectWorkbench.kpi.attached"));
      } catch {
        // 错误已由拦截器提示
      } finally {
        setMetricBusy(false);
      }
    },
    [workbench, loadKpiOptions, reload, message],
  );

  const detachKpi = useCallback(
    async (metricId: number) => {
      if (!workbench) return;
      setMetricBusy(true);
      try {
        await detachWorkbenchKpi(workbench.code, metricId);
        await Promise.all([loadKpiOptions(), reload()]);
        void message.success(t("objectWorkbench.kpi.detached"));
      } catch {
        // 错误已由拦截器提示
      } finally {
        setMetricBusy(false);
      }
    },
    [workbench, loadKpiOptions, reload, message],
  );

  /** 字段过滤：按选中类 + 关键词（右侧栏的搜索合并到这里）。 */

  /** 类 id → 类名（关系表/关联类展示用，面向业务读者不暴露 id）。 */
  const classNameOf = useCallback(
    (classId: number): string | null =>
      workbench?.classes.find((item) => item.id === classId)?.className ?? null,
    [workbench?.classes],
  );

  if (error) {
    return (
      <div style={{ padding: 24 }}>
        <Alert
          type="error"
          showIcon
          message={t("objectWorkbench.loadFailed", { detail: error })}
          action={
            <Button size="small" onClick={() => void reload()}>
              {t("common.retry")}
            </Button>
          }
        />
      </div>
    );
  }
  if (!workbench) {
    return (
      <div style={{ padding: 24 }}>
        <Empty description={loading ? t("common.loading") : t("common.empty")} />
      </div>
    );
  }

  const headerClass = workbench.classes.find((item) => item.role === "HEADER");
  const sectionTitle = (key: SectionKey) => t(SECTION_KEYS[key]);

  const renderDefinition = () => (
    <ObjectFieldTable
      classes={workbench.classes}
      fields={workbench.fields}
      selectedClassId={selectedClassId}
      onSelectClass={(classId) =>
        setSelectedClassId((current) => (current === classId ? null : classId))
      }
      keyword={fieldKeyword}
      onKeywordChange={setFieldKeyword}
      onEditField={(field, trigger) => openDrawer(field, trigger)}
      onManageClasses={() => setManageDrawer("class")}
      classNameOf={classNameOf}
    />
  );

  const renderData = () => (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Button onClick={() => setManageDrawer("property")}>
        {t("objectWorkbench.manage.openProperty")}
      </Button>
      <Button onClick={() => setManageDrawer("relation")}>
        {t("objectWorkbench.manage.openRelation")}
      </Button>
      <Table
        size="small"
        rowKey="id"
        pagination={relationPagination}
        scroll={{ x: "max-content" }}
        dataSource={workbench.relations}
        columns={[
          {
            title: t("objectWorkbench.relation.source"),
            dataIndex: "sourceClassName",
            // 类名由**服务端**解析（另一侧常在对象作用域之外 ⇒ 前端自查查不到）
            render: (value: string | null, row) =>
              value ?? String(row.sourceClassId ?? t("common.dash")),
          },
          {
            title: t("objectWorkbench.relation.target"),
            dataIndex: "targetClassName",
            render: (value: string | null, row) =>
              value ?? String(row.targetClassId ?? t("common.dash")),
          },
          { title: t("objectWorkbench.relation.type"), dataIndex: "relationType" },
          {
            title: t("objectWorkbench.relation.executable"),
            dataIndex: "hasExecutableJoin",
            render: (value: boolean) =>
              value ? (
                <Tag color="green">{t("objectWorkbench.relation.yes")}</Tag>
              ) : (
                <Tooltip title={t("objectWorkbench.relation.unverifiedHint")}>
                  <Tag color="orange">{t("objectWorkbench.relation.no")}</Tag>
                </Tooltip>
              ),
          },
        ]}
      />
    </Space>
  );


  const renderCapability = () => (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Space wrap>
        {/* 「管理指标」→「新增指标」：业务能力区已列出全部可关联指标，
            再放一个「管理全部指标」的入口只是重复看一遍（且常渲染为空）；
            指标的编辑/删除仍回 /ontology 本体入口。 */}
        <Button type="primary" onClick={() => setKpiCreateOpen(true)}>
          {t("objectWorkbench.kpi.createTitle")}
        </Button>
        <Button onClick={() => void loadKpiOptions()} loading={kpiBusy}>
          {t("objectWorkbench.kpi.refresh")}
        </Button>
      </Space>
      <div style={{ fontSize: 12, opacity: 0.7 }}>
        {t("objectWorkbench.kpi.hint")}
      </div>
      <Table
        size="small"
        rowKey="id"
        pagination={metricPagination}
        scroll={{ x: "max-content" }}
        dataSource={kpiOptions}
        columns={[
          {
            title: t("objectWorkbench.kpi.name"),
            dataIndex: "kpiName",
            render: (value: string, row: WorkbenchKpiOption) => (
              <button
                type="button"
                onClick={() => setKpiDetailId(row.id)}
                aria-label={t("objectWorkbench.kpi.detailLabel", {
                  name: row.kpiName,
                })}
                style={{
                  background: "none",
                  border: "none",
                  padding: 0,
                  color: "inherit",
                  cursor: "pointer",
                  textAlign: "left",
                }}
              >
                {value}
                <span style={{ opacity: 0.65, marginInlineStart: 6 }}>
                  {row.kpiCode}
                </span>
              </button>
            ),
          },
          {
            title: t("objectWorkbench.kpi.definition"),
            dataIndex: "businessDefinition",
            render: (value: string | null) => value ?? t("common.dash"),
          },
          {
            title: t("objectWorkbench.kpi.attached"),
            dataIndex: "attached",
            render: (value: boolean) =>
              value ? (
                <Tag color="green">{t("objectWorkbench.kpi.yes")}</Tag>
              ) : (
                <Tag>{t("objectWorkbench.kpi.no")}</Tag>
              ),
          },
          {
            title: t("objectWorkbench.kpi.action"),
            key: "action",
            render: (_: unknown, row: WorkbenchKpiOption) =>
              row.attached ? (
                <Button
                  size="small"
                  danger
                  disabled={kpiBusy}
                  onClick={() => void detachKpi(row.id)}
                >
                  {t("objectWorkbench.kpi.detach")}
                </Button>
              ) : (
                <Button
                  size="small"
                  disabled={kpiBusy}
                  onClick={() => void attachKpi(row.id)}
                >
                  {t("objectWorkbench.kpi.attach")}
                </Button>
              ),
          },
        ]}
      />
    </Space>
  );

  const renderGovernance = () => (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Descriptions
        size="small"
        column={1}
        items={[
          {
            key: "edit",
            label: t("objectWorkbench.governance.canEdit"),
            children: workbench.capabilities.canEditFields
              ? t("objectWorkbench.field.yes")
              : t("objectWorkbench.field.no"),
          },
          {
            key: "query",
            label: t("objectWorkbench.governance.canQuery"),
            children: workbench.capabilities.canQueryInstances
              ? t("objectWorkbench.field.yes")
              : t("objectWorkbench.field.no"),
          },
          {
            key: "publish",
            label: t("objectWorkbench.governance.canPublish"),
            children: workbench.capabilities.canPublish
              ? t("objectWorkbench.field.yes")
              : t("objectWorkbench.field.no"),
          },
          {
            key: "reasons",
            label: t("objectWorkbench.governance.reasons"),
            children:
              workbench.capabilities.reasons.length > 0
                ? workbench.capabilities.reasons.join("；")
                : t("common.dash"),
          },
        ]}
      />
      <Space wrap>
        <Button href="/ontology" target="_blank" rel="noreferrer">
          {t("objectWorkbench.governance.openOntology")}
        </Button>
        <Button href="/ontology-properties" target="_blank" rel="noreferrer">
          {t("objectWorkbench.governance.openPropertyAdmin")}
        </Button>
      </Space>
    </Space>
  );

  const renderVersion = () => (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Descriptions
        size="small"
        column={1}
        items={[
          {
            key: "revision",
            label: t("objectWorkbench.version.revision"),
            children: workbench.revision,
          },
          {
            key: "updated",
            label: t("objectWorkbench.version.updatedTime"),
            children: workbench.updatedTime ?? t("common.dash"),
          },
          {
            key: "classVersion",
            label: t("objectWorkbench.version.classVersion"),
            children: headerClass ? String(headerClass.version) : t("common.dash"),
          },
        ]}
      />
      <Space wrap>
        <Tooltip
          title={
            workbench.capabilities.canQueryInstances
              ? undefined
              : workbench.capabilities.reasons.join("；")
          }
        >
          <Button disabled={!workbench.capabilities.canQueryInstances}>
            {t("objectWorkbench.version.queryInstances")}
          </Button>
        </Tooltip>
        <Tooltip
          title={
            workbench.capabilities.canPublish
              ? undefined
              : workbench.capabilities.reasons.join("；")
          }
        >
          <Button disabled={!workbench.capabilities.canPublish}>
            {t("objectWorkbench.version.publish")}
          </Button>
        </Tooltip>
      </Space>
    </Space>
  );

  const manageDrawerTitle = () => {
    switch (manageDrawer) {
      case "class":
        return t("objectWorkbench.manage.openClass");
      case "property":
        return t("objectWorkbench.manage.openProperty");
      case "relation":
        return t("objectWorkbench.manage.openRelation");
      default:
        return "";
    }
  };

  const content = () => {
    if (section === "definition") return renderDefinition();
    if (section === "data") return renderData();
    if (section === "capability") return renderCapability();
    if (section === "governance") return renderGovernance();
    if (section === "version") return renderVersion();
    const extra = EXTRA_WORKBENCH_SECTIONS.find((entry) => entry.key === section);
    if (extra) {
      const Panel = extra.Component;
      return <Panel code={code} />;
    }
    return renderVersion();
  };

  return (
    <div style={{ padding: 24 }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          gap: 16,
          flexWrap: "wrap",
        }}
      >
        <Space direction="vertical" size={2}>
          <Space size={8} wrap>
            <h2 style={{ margin: 0 }}>{workbench.name}</h2>
            <Tag>{workbench.code}</Tag>
            {!workbench.bound ? (
              <Tag color="orange">{t("objectWorkbench.unbound")}</Tag>
            ) : null}
          </Space>
          <Space size={8} wrap>
            <Tag color="blue">{workbench.primaryDomainId}</Tag>
            {headerClass ? (
              <Tag color="cyan">{headerClass.className}</Tag>
            ) : null}
            {headerClass?.objectOwner ? (
              <Tag>{headerClass.objectOwner}</Tag>
            ) : null}
            <Tag>v{headerClass?.version ?? "-"}</Tag>
          </Space>
        </Space>
        <Space wrap>
          {onBack ? (
            <Button onClick={onBack}>{t("objectWorkbench.back")}</Button>
          ) : null}
          <Button onClick={() => setWizardOpen(true)}>
            {t("objectWorkbench.openWizard")}
          </Button>
        </Space>
      </div>

      <div style={{ display: "flex", gap: 16, marginTop: 16, alignItems: "flex-start" }}>
        <nav
          aria-label={t("objectWorkbench.nav.label")}
          style={{ flex: "0 0 200px", display: "flex", flexDirection: "column", gap: 4 }}
        >
          {SECTIONS.map((key) => (
            <button
              key={key}
              type="button"
              aria-current={section === key}
              onClick={() => setSection(key)}
              style={{
                textAlign: "left",
                padding: "6px 10px",
                cursor: "pointer",
                borderRadius: 6,
                border: "1px solid",
                borderColor:
                  section === key
                    ? "var(--ant-color-primary, #1677ff)"
                    : "transparent",
                background:
                  section === key
                    ? "var(--ant-color-primary-bg, #e6f4ff)"
                    : "transparent",
                color: "inherit",
              }}
            >
              {sectionTitle(key)}
            </button>
          ))}
          {EXTRA_WORKBENCH_SECTIONS.filter((entry) =>
            enabledExtraKeys.includes(entry.key),
          ).map((entry) => (
            <button
              key={entry.key}
              type="button"
              aria-current={section === entry.key}
              onClick={() => setSection(entry.key)}
              style={{
                textAlign: "left",
                padding: "6px 10px",
                cursor: "pointer",
                borderRadius: 6,
                border: "1px solid",
                borderColor:
                  section === entry.key
                    ? "var(--ant-color-primary, #1677ff)"
                    : "transparent",
                background:
                  section === entry.key
                    ? "var(--ant-color-primary-bg, #e6f4ff)"
                    : "transparent",
                color: "inherit",
              }}
            >
              {t(entry.labelKey)}
            </button>
          ))}
          {/* 同域对象 / 相关对象**分区**展示（此前混在一个列表里 ⇒ 视觉上
              「对象重合在一起」，且分不清哪个是同域、哪个是相关）。 */}
          <div
            style={{
              marginTop: 12,
              fontSize: 12,
              opacity: 0.7,
              paddingLeft: 10,
            }}
          >
            {t("objectWorkbench.nav.sameDomain")}
          </div>
          {sameDomainSiblings.map((sibling) => (
            <button
              key={sibling.code}
              type="button"
              onClick={() => onNavigate?.(sibling.code)}
              style={{
                textAlign: "left",
                padding: "4px 10px",
                cursor: onNavigate ? "pointer" : "default",
                background: "none",
                border: "none",
                color: "inherit",
                textDecoration: "underline",
              }}
            >
              {sibling.name}
            </button>
          ))}
          <div
            style={{
              marginTop: 12,
              fontSize: 12,
              opacity: 0.7,
              paddingLeft: 10,
            }}
          >
            {t("objectWorkbench.nav.related")}
          </div>
          {relatedSiblings.map((sibling) => (
            <button
              key={sibling.code}
              type="button"
              onClick={() => onNavigate?.(sibling.code)}
              style={{
                textAlign: "left",
                padding: "4px 10px",
                cursor: onNavigate ? "pointer" : "default",
                background: "none",
                border: "none",
                color: "inherit",
                textDecoration: "underline",
              }}
            >
              {sibling.name}
              <Tag style={{ marginInlineStart: 4 }}>
                {t("objectWorkbench.nav.related")}
              </Tag>
            </button>
          ))}
        </nav>

        <div style={{ flex: "1 1 auto", minWidth: 0, overflowX: "auto" }}>
          {content()}
        </div>

      </div>

      <ObjectFieldDrawer
        open={drawerOpen}
        field={selectedField}
        saving={saving}
        conflict={conflict}
        onSave={(draft) => void saveField(draft)}
        onClose={closeDrawer}
        onReloadServerValue={() => void reload()}
      />

      {/* 管理型本体页签：宽抽屉按需打开（避免宽表压窄内容区） */}
      <Drawer
        open={manageDrawer !== null}
        width={1200}
        title={manageDrawerTitle()}
        onClose={() => setManageDrawer(null)}
        styles={{ body: { overflowX: "auto" } }}
      >
        {manageDrawer === "class" ? (
          <ClassTab
            classes={scopedClasses}
            refreshClasses={async () => {
              setOntologyClasses(await listClasses());
            }}
            scopeClassIds={scopeClassIds}
          />
        ) : null}
        {manageDrawer === "property" ? (
          <PropertyTab
            classes={scopedClasses}
            refreshClasses={async () => {
              setOntologyClasses(await listClasses());
            }}
            scopeClassIds={scopeClassIds}
          />
        ) : null}
        {manageDrawer === "relation" ? (
          <Space direction="vertical" style={{ width: "100%" }} size={12}>
            <JoinTab classes={scopedClasses} scopeClassIds={scopeClassIds} />
            <SemanticRelationTab
              classes={scopedClasses}
              scopeClassIds={scopeClassIds}
            />
          </Space>
        ) : null}
      </Drawer>

      {/* 指标详情（只读）与新增指标 */}
      <ObjectKpiDetailDrawer
        kpiId={kpiDetailId}
        onClose={() => setKpiDetailId(null)}
      />
      <ObjectKpiCreateDrawer
        open={kpiCreateOpen}
        onClose={() => setKpiCreateOpen(false)}
        onCreated={() => {
          setKpiCreateOpen(false);
          void loadKpiOptions();
        }}
      />

      <ObjectModelingWizard
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        onCreated={(created) => {
          setWizardOpen(false);
          onNavigate?.(created);
        }}
      />
    </div>
  );
}
