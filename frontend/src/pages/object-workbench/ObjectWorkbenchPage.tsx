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
import { Alert, App, Button, Drawer, Empty, Space } from "antd";
import { Link } from "react-router-dom";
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
import type { BusinessObject } from "../../types/businessObject";
import type {
  WorkbenchConflictDetails,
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
import {
  WorkbenchCapabilitySection,
  WorkbenchDataSection,
  WorkbenchGovernanceSection,
  WorkbenchVersionSection,
} from "./ObjectWorkbenchBody";
import {
  WorkbenchBoundaryNotice,
  WorkbenchHelpContent,
  WorkbenchIdentity,
} from "./ObjectWorkbenchIntro";
import HelpDrawer from "../../components/common/HelpDrawer";
import ObjectWorkbenchNav from "./ObjectWorkbenchNav";
import { useObjectWorkbench } from "./useObjectWorkbench";
import { EXTRA_WORKBENCH_SECTIONS } from "./objectWorkbenchSections";
import {
  buildWorkbenchFieldUpdatePayload,
  describeDisallowedBusinessFieldChange,
} from "./workbenchFieldPolicy";
import { useDataPerspective } from "../data-perspective/DataPerspectiveContext";
import PerspectiveSwitcher from "../data-perspective/PerspectiveSwitcher";
import BusinessQuickEntries from "../data-perspective/BusinessQuickEntries";
import { useAuthStore } from "../../stores/authStore";
import {
  appendPerspective,
  isCodeAuthorized,
} from "../data-perspective/dataPerspective";

const SECTION_KEYS = {
  definition: "objectWorkbench.sections.definition",
  data: "objectWorkbench.sections.data",
  capability: "objectWorkbench.sections.capability",
  governance: "objectWorkbench.sections.governance",
  version: "objectWorkbench.sections.version",
} as const;

type SectionKey = keyof typeof SECTION_KEYS;

/**
 * Q4-C02（任务书 §2.3）：工作台**只有一组**业务/技术页签 ⇒ 这一组页签的内容
 * **按视角区分**（03 表对数据中心的检查重点就是「业务与技术字段分离」）：
 *
 * - **业务视角**：定义（对象定义）/ 指标（业务能力）/ 知识（数据与知识 + 实例与知识）
 * - **技术视角**：类（对象定义分区里的「管理类」）/ 映射（数据与知识 + 语义映射入口）/
 *   血缘（数据血缘入口）/ 版本（版本与运行）+ 权限治理 + 发布治理 + 规则动作
 *
 * ⚠️ 「类 / 映射 / 血缘」在数据中心的**权威页面**是本体管理 / 编码映射 / 数据血缘
 * （`item.ontology#technical` / `item.entityMapping#technical` / `item.lineage#technical`），
 * 工作台只给**跳转入口**（见 `TECHNICAL_ENTRY_LINKS`）⇒ 不复制那三处的数据。
 */
const SECTIONS_BY_PERSPECTIVE: Readonly<
  Record<"business" | "technical", readonly SectionKey[]>
> = {
  business: ["definition", "data", "capability"],
  technical: ["definition", "data", "governance", "version"],
};

/** 视角 → 扩展页签（服务端探测可用才出现；此处再按视角收敛）。 */
const EXTRA_SECTIONS_BY_PERSPECTIVE: Readonly<
  Record<"business" | "technical", readonly string[]>
> = {
  business: ["objectKnowledge"],
  technical: ["releaseGovernance", "ontologyActions"],
};

/**
 * 技术视角的「类 / 映射 / 血缘」跳转入口（复用**既有** i18n 键，不改 i18n 文件）。
 * - 类   → `nav05.groups.techOntology`（本体管理）
 * - 映射 → `nav05.workbench.technicalMapping`（本体 Join 页签）
 * - 血缘 → `nav05.groups.techLineage`（数据血缘）
 */
const TECHNICAL_ENTRY_LINKS = [
  {
    labelKey: "nav05.groups.techOntology",
    href: "/ontology",
    navCode: "item.ontology",
  },
  {
    labelKey: "nav05.workbench.technicalMapping",
    href: "/ontology?tab=join",
    navCode: "item.ontology",
  },
  {
    labelKey: "nav05.groups.techLineage",
    href: "/lineage",
    navCode: "item.lineage",
  },
] as const;


export interface ObjectWorkbenchPageProps {
  code: string;
  /** C01：同一份业务对象契约（状态 / 责任部门 / 责任人）；缺省不展示。 */
  summary?: BusinessObject | null;
  onBack?: () => void;
  onNavigate?: (code: string) => void;
}

export default function ObjectWorkbenchPage({ code, summary = null, onBack, onNavigate }: ObjectWorkbenchPageProps) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const { perspective, availablePerspectives, navigation } = useDataPerspective();
  const businessPerspective = perspective === "business";
  // Q4-C02：视角缺省按**业务**（数据中心的默认落地视角，见 dataPerspective 回落口径）。
  const activePerspective: "business" | "technical" =
    perspective === "technical" ? "technical" : "business";
  /**
   * Q4-C02：建模向导写面闸门 —— 与工作台**列表**页 `canMaintainObjects`
   * （角色含 admin）**同一条闸门**；服务端 `POST /ontology/classes|properties`
   * 是 `requireAdmin`（403 fail-closed）⇒ 只读身份不该看见这个入口。
   */
  const canModelObjects = (
    useAuthStore((state) => state.user?.roles) ?? []
  ).includes("admin");
  const { workbench, loading, error, reload } = useObjectWorkbench(code);
  const [section, setSection] = useState<SectionKey | string>("definition");
  const [drawerDirty, setDrawerDirty] = useState(false);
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

  // ── Q4-C02：按视角收敛「这一组页签」的内容 ─────────────────────────
  /** 当前视角可见的固定分区（业务：定义/指标/知识；技术：类/映射/治理/版本）。 */
  const visibleSections = useMemo(
    () => SECTIONS_BY_PERSPECTIVE[activePerspective],
    [activePerspective],
  );
  /** 当前视角可见的扩展页签（服务端探测可用 **且** 属于本视角）。 */
  const visibleExtraKeys = useMemo(
    () =>
      enabledExtraKeys.filter((key) =>
        EXTRA_SECTIONS_BY_PERSPECTIVE[activePerspective].includes(key),
      ),
    [activePerspective, enabledExtraKeys],
  );
  /** 当前选中的分区是否仍可见（视角切换后可能失效 ⇒ 回落首个可见分区）。 */
  const isSectionVisible = useMemo(
    () =>
      (visibleSections as readonly string[]).includes(section) ||
      visibleExtraKeys.includes(section),
    [section, visibleExtraKeys, visibleSections],
  );
  useEffect(() => {
    if (isSectionVisible) return;
    setSection(visibleSections[0] ?? "definition");
  }, [isSectionVisible, visibleSections]);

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
      const disallowed = describeDisallowedBusinessFieldChange(
        draft,
        selectedField,
        perspective,
      );
      if (disallowed) {
        void message.error(t(disallowed));
        return;
      }
      const payload = buildWorkbenchFieldUpdatePayload(
        draft,
        selectedField.revision,
        perspective,
      );
      setSaving(true);
      try {
        await updateObjectWorkbenchField(workbench.code, selectedField.id, payload);
        setConflict(null);
        void message.success(t("objectWorkbench.messages.saved"));
        await reload();
      } catch (cause: unknown) {
        if (cause instanceof WorkbenchConflictError) {
          const details = cause.details as WorkbenchConflictDetails & {
            draftKey?: string;
          };
          const code = details.code as string;
          if (code === "DRAFT_BLOCKS_DIRECT_WRITE") {
            setConflict({
              code,
              message: t("nav05.workbench.draftBlocks", {
                draftKey: details.draftKey ?? "-",
              }),
            });
            return;
          }
          // 冲突：保留用户输入，展示服务端当前值。
          setConflict({
            code,
            message:
              code === "SHARED_FIELD_BLOCKED"
                ? t("objectWorkbench.messages.sharedBlocked", {
                    objects: (details.impactObjectCodes ?? []).join("、"),
                  })
                : t("objectWorkbench.messages.conflict"),
            current: details.current,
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
    [message, perspective, reload, selectedField, t, workbench],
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
          description={t("objectWorkbench.loadFailedHint")}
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

  const sectionTitle = (key: string): string =>
    t(SECTION_KEYS[key as SectionKey] ?? key);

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
    if (section === "data") {
      return (
        <WorkbenchDataSection
          workbench={workbench}
          t={t}
          pagination={relationPagination}
          onOpenManage={(kind) => setManageDrawer(kind)}
        />
      );
    }
    if (section === "capability") {
      return (
        <WorkbenchCapabilitySection
          t={t}
          kpiOptions={kpiOptions}
          pagination={metricPagination}
          kpiBusy={kpiBusy}
          onCreateKpi={() => setKpiCreateOpen(true)}
          onRefreshKpi={() => void loadKpiOptions()}
          onOpenKpiDetail={(id) => setKpiDetailId(id)}
          onAttachKpi={(id) => void attachKpi(id)}
          onDetachKpi={(id) => void detachKpi(id)}
        />
      );
    }
    if (section === "governance") {
      return <WorkbenchGovernanceSection workbench={workbench} t={t} />;
    }
    if (section === "version") {
      return <WorkbenchVersionSection workbench={workbench} t={t} />;
    }
    const extra = EXTRA_WORKBENCH_SECTIONS.find((entry) => entry.key === section);
    if (extra) {
      const Panel = extra.Component;
      return <Panel code={code} />;
    }
    return <WorkbenchVersionSection workbench={workbench} t={t} />;
  };

  return (
    <div style={{ padding: 24 }}>
      <WorkbenchBoundaryNotice t={t} />
      <WorkbenchIdentity
        workbench={workbench}
        summary={summary}
        t={t}
        onBack={onBack}
        onOpenWizard={() => setWizardOpen(true)}
        canModel={canModelObjects}
        helpSlot={
          <HelpDrawer
            title={t("ui02.help.title", { page: t("objectWorkbench.title") })}
            triggerAriaLabel={t("ui02.help.triggerLabel", {
              page: t("objectWorkbench.title"),
            })}
            triggerTestId="ui02-workbench-help-trigger"
            drawerTestId="ui02-workbench-help-content"
          >
            <WorkbenchHelpContent t={t} />
          </HelpDrawer>
        }
      />

      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 12,
          flexWrap: "wrap",
          marginTop: 12,
        }}
      >
        <PerspectiveSwitcher isDirty={() => drawerDirty || wizardOpen} />
        {perspective !== null &&
        availablePerspectives.includes("technical") &&
        (!navigation || isCodeAuthorized(navigation, "technical", "item.ontology")) ? (
          <Link
            to={appendPerspective("/ontology?tab=join", "technical")}
            data-testid="nav05-technical-mapping-link"
            title={t("nav05.workbench.technicalMappingHint")}
          >
            {t("nav05.workbench.technicalMapping")}
          </Link>
        ) : null}
      </div>

      {/* Q4-C02：技术视角的「类 / 映射 / 血缘」入口（权威页面在本体管理 / 编码映射 /
          数据血缘；工作台只给跳转，不复制那三处的数据）。逐条按**该视角是否有权**显示。 */}
      {activePerspective === "technical" ? (
        <Space
          wrap
          size={16}
          style={{ marginTop: 12 }}
          data-testid="workbench-technical-entries"
        >
          {TECHNICAL_ENTRY_LINKS.filter(
            (entry) =>
              !navigation ||
              isCodeAuthorized(navigation, "technical", entry.navCode),
          ).map((entry) => (
            <Link
              key={entry.href}
              to={appendPerspective(entry.href, "technical")}
              data-testid={`workbench-technical-entry-${entry.navCode}`}
            >
              {t(entry.labelKey)}
            </Link>
          ))}
        </Space>
      ) : null}

      {businessPerspective ? (
        <Alert
          type="info"
          showIcon
          data-testid="nav05-workbench-business-notice"
          style={{ marginTop: 12 }}
          message={t("nav05.workbench.businessNoticeTitle")}
          description={t("nav05.workbench.businessNoticeDesc")}
        />
      ) : null}

      {businessPerspective ? (
        <div style={{ marginTop: 12 }}>
          <BusinessQuickEntries
            perspective={perspective}
            navigation={navigation}
            ownerName={
              workbench.classes.find((item) => item.role === "HEADER")
                ?.objectOwner ?? null
            }
            onSelectWorkbenchSection={(next) => setSection(next)}
          />
        </div>
      ) : null}

      <div style={{ display: "flex", gap: 16, marginTop: 16, alignItems: "flex-start" }}>
        <ObjectWorkbenchNav
          t={t}
          sections={visibleSections}
          section={section}
          enabledExtraKeys={visibleExtraKeys}
          sectionTitle={sectionTitle}
          onSelectSection={setSection}
          sameDomainSiblings={sameDomainSiblings}
          relatedSiblings={relatedSiblings}
          onNavigate={onNavigate}
        />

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
        perspective={perspective}
        onDirtyChange={setDrawerDirty}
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

      {/* Q4-C02：向导本体也按同一条闸门挂载（只读身份根本进不去）。 */}
      {canModelObjects ? (
        <ObjectModelingWizard
          open={wizardOpen}
          onClose={() => setWizardOpen(false)}
          onCreated={(created) => {
            setWizardOpen(false);
            onNavigate?.(created);
          }}
        />
      ) : null}
    </div>
  );
}
