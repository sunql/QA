import { useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Button,
  Empty,
  Form,
  message,
  Pagination,
  Space,
  Spin,
  Table,
  Typography,
} from "antd";
import { useTranslation } from "../i18n";
import ObjectModelingWizard from "./object-workbench/ObjectModelingWizard";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import type { TablePaginationConfig } from "antd";
import { useTablePagination } from "../utils/useTablePagination";
import {
  type BusinessObjectCreate,
  type BusinessObject,
  type BusinessObjectUpdate,
} from "../types/businessObject";
import {
  createBusinessObject,
  deleteBusinessObject,
  getBusinessObject,
  listBusinessObjects,
  updateBusinessObject,
} from "../api/businessObject";
import { listDataDomains } from "../api/dataDomain";
import type { DataDomain } from "../types/dataDomain";
import { listClasses } from "../api/ontology";
import type { OntologyClass } from "../types/ontology";
import { useAuthStore } from "../stores/authStore";
import PageHeader from "../components/layout/PageHeader";
import BusinessObjectCardGrid from "./business-object/BusinessObjectCardGrid";
import BusinessObjectFormModal, {
  type BusinessObjectFormValues,
} from "./business-object/BusinessObjectFormModal";
import { BusinessObjectHelpContent } from "./business-object/BusinessObjectIntro";
import HelpDrawer from "../components/common/HelpDrawer";
import BusinessObjectToolbar from "./business-object/BusinessObjectToolbar";
import BusinessObjectToolbarActions from "./business-object/BusinessObjectToolbarActions";
import BusinessObjectGroupSections, {
  type BusinessObjectGroup,
} from "./business-object/BusinessObjectGroupSections";
import { buildBusinessObjectColumns } from "./business-object/businessObjectColumns";
import { resolveBusinessObjectFieldScope } from "./business-object/businessObjectFieldVisibility";
import {
  groupBusinessObjects,
  resolveBusinessObjectGroupDimension,
  type BusinessObjectGroupDimension,
} from "./business-object/businessObjectGrouping";
import { BO_UI_TEXT, renderUiText } from "./business-object/businessObjectUiText";
import {
  resolveBusinessObjectView,
  saveBusinessObjectViewPreference,
} from "./business-object/businessObjectViewPreference";
import {
  describeBusinessObjectError,
  type Translate,
} from "./business-object/businessObjectLabels";
import ObjectWorkbenchPage from "./object-workbench/ObjectWorkbenchPage";
import { useDataPerspective } from "./data-perspective/DataPerspectiveContext";
import PerspectiveSwitcher from "./data-perspective/PerspectiveSwitcher";

const SEARCH_DEBOUNCE_MS = 300;

export default function BusinessObjectPage() {
  const { t, locale } = useTranslation();
  const { perspective } = useDataPerspective();
  const isBusinessPerspective = perspective === "business";
  const defaultView: "list" | "card" = isBusinessPerspective ? "card" : "list";
  const [rows, setRows] = useState<BusinessObject[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  // 建模向导入口（2026-12-15 本地反馈：入口应出现在业务对象主页上）
  const [wizardOpen, setWizardOpen] = useState(false);
  const [editing, setEditing] = useState<BusinessObject | null>(null);
  const [classes, setClasses] = useState<OntologyClass[]>([]);
  const [domains, setDomains] = useState<DataDomain[]>([]);
  const [form] = Form.useForm();
  const [searchParams, setSearchParams] = useSearchParams();
  const [loadError, setLoadError] = useState<string | null>(null);
  // 参考清单（数据域 / 本体类）加载失败 ⇒ 表单下拉是空的 ⇒ 禁止保存并给可见提示
  // （两个清单分别记，避免一个成功把另一个的失败覆盖掉）
  const [classesLoadFailed, setClassesLoadFailed] = useState(false);
  const [domainsLoadFailed, setDomainsLoadFailed] = useState(false);
  const referenceLoadFailed = classesLoadFailed || domainsLoadFailed;
  const [detailDenied, setDetailDenied] = useState(false);
  const [detailChecked, setDetailChecked] = useState(false);
  // C01：详情页头与列表/卡片共用同一份业务对象契约（状态 / 责任部门 / 责任人）
  const [detailObject, setDetailObject] = useState<BusinessObject | null>(null);
  const { code: detailCode } = useParams();
  // D02：身份（用户 / 登录态）变化 ⇒ 旧数据立即作废并重新拉取；
  // 迟到的旧响应由 loadSeqRef 丢弃，避免覆盖当前用户视图（X02/C06）。
  const authToken = useAuthStore((state) => state.token);
  const authUserId = useAuthStore((state) => state.user?.id ?? null);
  const authUsername = useAuthStore((state) => state.user?.username ?? null);
  // D02 · V1.4：写（新建/改/删）服务端已挂**维护闸门**（admin 且身份可核验）
  // ⇒ 前端按**同一授权结果**展示入口（与服务端 requireMaintenanceGrant /
  // requireObjectMaintenance 同口径：角色含 admin）。
  // ⚠️ 隐藏按钮**不是**闸门 —— 服务端仍会 403（前端只是不给必然失败的入口）。
  const canMaintainObjects = (useAuthStore((state) => state.user?.roles) ?? []).includes(
    "admin"
  );
  // DEV-18 · V1.3：建模向导的落库动作（本体类 / 属性 / 业务对象）**全部是
  // admin-only 写面**（ontology.py `requireAdmin` + business_object.py
  // `requireMaintenanceGrant`，见 docs/nav/contract.md §11）⇒ 与「新建业务对象」
  // **同一条闸门**，不另造一套判定（不新造权限表、不新造角色）。
  // 改前此处硬编码 `canModel` ⇒ 只读身份仍露出「新建对象并建模」写入口。
  const canModelObjects = canMaintainObjects;
  // DEV-20 · V1.3：列表视图按**当前视角**分离业务 / 技术字段
  // （业务视角不展示对象代码 / 域码；技术视角照旧全在）。
  const fieldScope = resolveBusinessObjectFieldScope(perspective);
  const identityKey = `${authToken ?? ""}:${authUserId ?? ""}:${authUsername ?? ""}`;
  const prevIdentityRef = useRef(identityKey);
  const navigate = useNavigate();
  const location = useLocation();
  const restoredRef = useRef(false);
  const loadedRef = useRef(false);
  // 仓库通用分页模板（守卫：禁止硬编码 pagination）——page 仍以 URL 为准。
  const { pagination: templatePagination, setPage } = useTablePagination();

  // URL 保存非敏感筛选与页码（ONT-01.T04）：domain / q / status / view / page
  const domain = searchParams.get("domain") ?? "";
  const q = searchParams.get("q") ?? "";
  const status = searchParams.get("status") ?? "all";
  const rawGroup = searchParams.get("group");
  const group = resolveBusinessObjectGroupDimension(rawGroup);
  const rawView = searchParams.get("view");
  const view: "list" | "card" = resolveBusinessObjectView(
    rawView,
    authUserId,
    perspective,
  );
  const page = Math.max(1, Number(searchParams.get("page") ?? "1") || 1);
  const [searchInput, setSearchInput] = useState(q);

  const setParam = (patch: Record<string, string>) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      Object.entries(patch).forEach(([key, value]) => {
        const isDefault =
          value === "" ||
          value === "all" ||
          (key === "view" && value === defaultView) ||
          (key === "group" && value === "none") ||
          (key === "page" && value === "1");
        if (isDefault) next.delete(key);
        else next.set(key, value);
      });
      return next;
    });
  };

  // 数据域 code → 中文名（表格里「中文名 + 原始 code」并排 ⇒ 保留反查能力）
  const domainNameByCode = useMemo(() => {
    const map = new Map<string, string>();
    for (const domain of domains) map.set(domain.code, domain.name);
    return map;
  }, [domains]);

  // C01：头表类索引（用于「按对象类型」分组与类型图标；只读）
  const classById = useMemo(() => {
    const map = new Map<number, OntologyClass>();
    for (const cls of classes) map.set(cls.id, cls);
    return map;
  }, [classes]);

  // 头表类占用表（迁移 0133 规则②：一个本体类只能挂一个业务对象）
  // ⇒ 已被**别的**对象占用的类在下拉里标注并禁用，避免用户盲选后吃 409。
  const occupiedByClassId = useMemo(() => {
    const map = new Map<number, string>();
    for (const row of rows) {
      if (row.headerClassId == null) continue;
      // 编辑自己时不算「被别人占用」
      if (editing && row.code === editing.code) continue;
      map.set(row.headerClassId, row.code);
    }
    return map;
  }, [rows, editing]);

  // 已存在的对象代码（新建时的重复检查 ⇒ 后端 code 唯一约束的前置拦截）
  const existingCodes = useMemo(() => {
    const set = new Set<string>();
    for (const row of rows) {
      if (editing && row.code === editing.code) continue;
      set.add(row.code);
    }
    return set;
  }, [rows, editing]);

  // T06：请求序号 —— 只接受最后一次发起的响应（过期响应丢弃，防竞态回写旧数据）
  const loadSeqRef = useRef(0);

  const load = async () => {
    const seq = ++loadSeqRef.current;
    setLoading(true);
    setLoadError(null);
    try {
      const data = await listBusinessObjects();
      if (seq !== loadSeqRef.current) return;
      loadedRef.current = true;
      setRows(data);
    } catch (error: unknown) {
      if (seq !== loadSeqRef.current) return;
      setLoadError(error instanceof Error ? error.message : String(error));
    } finally {
      if (seq === loadSeqRef.current) setLoading(false);
    }
  };

  const loadClasses = async () => {
    try {
      setClasses(await listClasses());
      setClassesLoadFailed(false);
    } catch {
      // 加载失败时清空候选（用户选不到类 = 选不中也提交不了）
      setClasses([]);
      setClassesLoadFailed(true);
    }
  };

  const loadDomains = async () => {
    try {
      setDomains(await listDataDomains(true));
      setDomainsLoadFailed(false);
    } catch {
      // 加载失败时清空候选（下拉为空 ⇒ 保存会被阻塞项挡住）
      setDomains([]);
      setDomainsLoadFailed(true);
    }
  };

  /** 重试参考清单：只补拉**失败的那一份**（成功的那份不必重复拉）。 */
  const retryReferenceLists = () => {
    if (classesLoadFailed) void loadClasses();
    if (domainsLoadFailed) void loadDomains();
  };

  useEffect(() => {
    const isIdentityChange = prevIdentityRef.current !== identityKey;
    prevIdentityRef.current = identityKey;
    if (isIdentityChange) {
      // 旧身份的返回定位 / 焦点不跨身份复用
      try {
        sessionStorage.removeItem("ont01:focusCode");
      } catch {
        // sessionStorage 不可用时忽略
      }
    }
    // 先让在途旧请求失效，再清空旧数据并重拉（换人期间不残留上一身份对象）
    loadSeqRef.current += 1;
    setRows([]);
    setLoadError(null);
    setLoading(false);
    restoredRef.current = false;
    loadedRef.current = false;
    void load();
    void loadClasses();
    void loadDomains();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [identityKey]);

  // D02：业务对象详情直达先过服务端目录范围校验（GET /business-objects/{code}）。
  // 未授权 ⇒ 只显示通用拒绝文案，不渲染工作台的名称/字段/关联导航。
  useEffect(() => {
    if (!detailCode) {
      setDetailDenied(false);
      setDetailChecked(false);
      setDetailObject(null);
      return;
    }
    let cancelled = false;
    setDetailDenied(false);
    setDetailChecked(false);
    setDetailObject(null);
    getBusinessObject(detailCode)
      .then((data) => {
        if (cancelled) return;
        setDetailObject(data);
        setDetailChecked(true);
      })
      .catch(() => {
        if (cancelled) return;
        setDetailDenied(true);
        setDetailChecked(true);
      });
    return () => {
      cancelled = true;
    };
  }, [detailCode, identityKey]);

  // URL → 输入框同步（浏览器前进/后退）
  useEffect(() => {
    setSearchInput(q);
  }, [q]);

  // 搜索防抖：300ms 后把关键词写入 URL，并重置页码
  useEffect(() => {
    if (searchInput === q) return;
    const timer = setTimeout(() => {
      setParam({ q: searchInput, page: "1" });
    }, SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchInput, q]);

  const filteredRows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return [...rows]
      .filter((r) => {
        if (
          domain &&
          r.primaryDomainId !== domain &&
          !(r.attachedDomainIds ?? []).includes(domain)
        ) {
          return false;
        }
        if (status === "bound" && r.headerClassId == null) return false;
        if (status === "unbound" && r.headerClassId != null) return false;
        if (
          needle &&
          !r.code.toLowerCase().includes(needle) &&
          !(r.name ?? "").toLowerCase().includes(needle)
        ) {
          return false;
        }
        return true;
      })
      .sort((a, b) => a.code.localeCompare(b.code));
  }, [rows, domain, q, status]);

  const pageSize = templatePagination.pageSize ?? 20;
  const pageCount = Math.max(1, Math.ceil(filteredRows.length / pageSize));
  const safePage = Math.min(page, pageCount);
  const pagedRows = filteredRows.slice(
    (safePage - 1) * pageSize,
    safePage * pageSize,
  );

  useEffect(() => {
    setPage(safePage);
  }, [safePage, setPage]);

  const tablePagination: TablePaginationConfig = {
    ...templatePagination,
    current: safePage,
    total: filteredRows.length,
    onChange: (nextPage, nextPageSize) => {
      templatePagination.onChange?.(nextPage, nextPageSize);
      setParam({ page: String(nextPage) });
    },
  };

  // T04：列表→详情前记住滚动位置与焦点 code；返回时恢复（sessionStorage，不跨身份）
  const scrollKey = `ont01:scroll:${location.pathname}${location.search}`;
  const rememberViewState = (code: string) => {
    try {
      sessionStorage.setItem(scrollKey, String(window.scrollY ?? 0));
      sessionStorage.setItem("ont01:focusCode", code);
    } catch {
      // sessionStorage 不可用时忽略（不影响导航）
    }
  };

  useEffect(() => {
    if (detailCode || loading || !loadedRef.current || restoredRef.current) return;
    restoredRef.current = true;
    try {
      const saved = sessionStorage.getItem(scrollKey);
      if (saved) window.scrollTo(0, Number(saved));
      const focusCode = sessionStorage.getItem("ont01:focusCode");
      if (focusCode) {
        const el = document.querySelector(
          `[data-ont01-code="${CSS.escape(focusCode)}"]`,
        ) as HTMLElement | null;
        el?.focus();
        sessionStorage.removeItem("ont01:focusCode");
      }
    } catch {
      // jsdom / 环境不支持时忽略
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, loading, detailCode]);

  // 进入详情：列表视图的 code 链接与卡片视图的卡片主体共用同一入口（语义一致）
  // Q4-C02：视角参数随路径走（切对象 / 向导新建后跳转都不丢视角 ⇒ UI-V10「保留上下文」）。
  const detailSearch = perspective
    ? `?perspective=${encodeURIComponent(perspective)}`
    : "";

  if (detailCode) {
    if (detailDenied) {
      return (
        <div>
          <Alert
            type="error"
            showIcon
            message={t("businessObject.detail.deniedTitle")}
            description={t("businessObject.detail.deniedDesc")}
            action={
              <Button size="small" onClick={() => navigate(-1)}>
                {t("businessObject.detail.back")}
              </Button>
            }
          />
        </div>
      );
    }
    if (!detailChecked) {
      return (
        <div>
          <Spin />
        </div>
      );
    }
    // ONT-02：详情路由改为**对象工作台**（页头 / 分组导航 / 字段侧栏 / 建模向导）。
    // 旧目录入口（列表 + 卡片 + 维护弹窗）保持不变。
    return (
      <ObjectWorkbenchPage
        code={detailCode}
        summary={detailObject}
        onBack={() => navigate(-1)}
        onNavigate={(nextCode) =>
          navigate(
            `/business-objects/${encodeURIComponent(nextCode)}${detailSearch}`,
          )
        }
      />
    );
  }

  const onCreate = () => {
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  };

  /**
   * Q4-C02 取消保护：关闭弹窗时**一并重置输入态**（旧行为只关不重置 ⇒
   * 取消后再打开会残留上一次填的值）。字段重置由页面负责（表单实例在页面）。
   */
  const onCancelModal = () => {
    form.resetFields();
    setModalOpen(false);
  };

  // 进入详情：列表视图的 code 链接与卡片视图的卡片主体共用同一入口（语义一致）
  const openDetail = (code: string) => {
    rememberViewState(code);
    // 返回列表时允许再次恢复滚动 / 焦点
    restoredRef.current = false;
    navigate(`/business-objects/${encodeURIComponent(code)}${detailSearch}`);
  };

  const onEdit = (row: BusinessObject) => {
    setEditing(row);
    // 若已选本体类但 graphLabel 与 className 不一致（历史脏数据），按现规则重新派生
    const linkedClass =
      row.headerClassId != null
        ? classes.find((c) => c.id === row.headerClassId)
        : undefined;
    const derivedGraphLabel = linkedClass?.className ?? row.graphLabel ?? undefined;
    form.setFieldsValue({
      code: row.code,
      name: row.name,
      headerClassId: row.headerClassId ?? undefined,
      primaryDomainId: row.primaryDomainId,
      attachedDomainIds: row.attachedDomainIds ?? [],
      graphLabel: derivedGraphLabel,
      description: row.description ?? undefined,
    });
    setModalOpen(true);
  };

  /** 把一次失败翻译成**中文 + 可操作**的提示（保留原始信息供反查）。 */
  const showError = (error: unknown, translate: Translate) => {
    const info = describeBusinessObjectError(error, translate);
    const raw = info.raw.trim();
    const suffix = raw && raw !== info.summary
      ? ` ${translate("businessObject.errors.rawInfo", { detail: raw })}`
      : "";
    void message.error(`${info.summary} ${info.hint}${suffix}`);
  };

  const onSubmit = async (values: BusinessObjectFormValues) => {
    try {
      if (editing) {
        const payload: BusinessObjectUpdate = {
          name: values.name,
          // ⚠️ 必须**显式**传（含 null）：后端 updateObject 用 exclude_unset 取值，
          //    省略该字段 = 保持原值 ⇒ 会出现「旧本体类 + 空图标签」的 422。
          headerClassId: values.headerClassId ?? null,
          primaryDomainId: values.primaryDomainId,
          attachedDomainIds: values.attachedDomainIds ?? [],
          graphLabel: values.graphLabel ?? null,
          description: values.description ?? null,
        };
        await updateBusinessObject(editing.code, payload);
      } else {
        // 前端已用「阻塞项」挡住空值（§2.4）⇒ 这里兜底为空串，不让 undefined 进契约。
        const payload: BusinessObjectCreate = {
          code: values.code ?? "",
          name: values.name ?? "",
          headerClassId: values.headerClassId,
          primaryDomainId: values.primaryDomainId ?? "",
          attachedDomainIds: values.attachedDomainIds ?? [],
          graphLabel: values.graphLabel ?? null,
          description: values.description ?? null,
        };
        await createBusinessObject(payload);
        // 新建成功 ⇒ **直接带去工作台补字段**（否则新建出来的对象没有字段，
        // 工作台是空的 ⇒ 「新建 → 拿到工作台数据」这条路断在这里）。
        setModalOpen(false);
        void load();
        navigate(`/business-objects/${encodeURIComponent(payload.code)}`);
        return;
      }
      setModalOpen(false);
      void load();
    } catch (error: unknown) {
      // 提交失败时保留 modal，让用户看到错误并修正；提示同时给出「怎么办」
      showError(error, t);
    }
  };

  const onDelete = async (code: string) => {
    try {
      await deleteBusinessObject(code);
      void load();
    } catch (error: unknown) {
      // 删除失败必须给用户可见提示（否则是 unhandled rejection，用户看不到任何反馈）
      showError(error, t);
    }
  };

  // C01：分组（先按当前页行分组；分组维度来自 URL `group`，与分页组合）
  const activeGroup: Exclude<BusinessObjectGroupDimension, "none"> | null =
    group === "none" ? null : group;
  const groupedRows = activeGroup
    ? groupBusinessObjects(pagedRows, activeGroup, classById)
    : null;
  const groupLabel = (grouped: BusinessObjectGroup): string => {
    if (grouped.missing) return renderUiText(t, locale, BO_UI_TEXT.groupUnassigned);
    if (grouped.dimension === "type" && grouped.value) {
      const key = `enums.objectType.${grouped.value}`;
      const label = t(key);
      return label && label !== key ? label : grouped.value;
    }
    return grouped.value ?? renderUiText(t, locale, BO_UI_TEXT.groupUnassigned);
  };
  const showCardPagination = filteredRows.length > pageSize;
  const cardPagination = (
    <Pagination
      style={{ marginTop: 16, textAlign: "right" }}
      current={safePage}
      pageSize={pageSize}
      total={filteredRows.length}
      showSizeChanger={Boolean(templatePagination.showSizeChanger)}
      pageSizeOptions={(templatePagination.pageSizeOptions ?? []).map(String)}
      showQuickJumper={Boolean(templatePagination.showQuickJumper)}
      showTotal={(total) => t("common.totalItems", { total })}
      onChange={(nextPage, nextPageSize) => {
        templatePagination.onChange?.(nextPage, nextPageSize);
        setParam({ page: String(nextPage) });
      }}
      data-testid="ont01-card-pagination"
    />
  );

  const columns = buildBusinessObjectColumns({
    t,
    nameByCode: domainNameByCode,
    canMaintain: canMaintainObjects,
    fieldScope,
    onOpenDetail: openDetail,
    onEdit,
    onDelete: (code) => void onDelete(code),
    detailSearch,
    locale,
  });

  return (
    <div>
      <PageHeader
        title={t("businessObject.title")}
        actions={
          <>
            {/* UI-V07：主操作（新建下拉）与标题同排；帮助入口也收进这一行，
                让「标题 + 操作」「搜索 + 筛选」正好两行（首屏卡片不被推低）。
                ⚠️ DEV-18：建模向导入口按**同一条 admin 写面闸门**收口
                （canModelObjects = canMaintainObjects）；改前硬编码 canModel
                ⇒ 只读身份仍露出「新建对象并建模」。
                ⚠️ 已知残留（**不在本包范围**）：`ObjectWorkbenchListPage`
                （/object-workbench）的「新建对象并建模」按钮**仍是无条件**的
                ⇒ 直链该路由的只读身份仍能看见它（服务端写面仍是 admin-only
                ⇒ 点下去 403 fail-closed）。那是另一页的既有口径，待控制器
                决定是否另开整改包。
                ✅ Q4-C02 更正：上面这条注释**已过时** —— `ObjectWorkbenchListPage`
                早已按同一闸门收口（`canMaintainObjects`，角色含 admin）；
                Q4-C02 已把**工作台详情页**的「建模向导」按钮按同口径收口。 */}
            <BusinessObjectToolbarActions
              canMaintain={canMaintainObjects}
              canModel={canModelObjects}
              onCreate={onCreate}
              onOpenModeling={() => setWizardOpen(true)}
            />
            <HelpDrawer
              title={t("ui02.help.title", { page: t("businessObject.title") })}
              triggerAriaLabel={t("ui02.help.triggerLabel", {
                page: t("businessObject.title"),
              })}
              triggerTestId="ui02-business-object-help-trigger"
              drawerTestId="ui02-business-object-help-content"
            >
              <BusinessObjectHelpContent t={t} />
            </HelpDrawer>
            <PerspectiveSwitcher
              isDirty={() => modalOpen && form.isFieldsTouched(true)}
            />
          </>
        }
        toolbar={
          <BusinessObjectToolbar
            domains={domains}
            view={view}
            domain={domain}
            status={status}
            searchInput={searchInput}
            total={filteredRows.length}
            showTotal={!loadError && !loading}
            group={group}
            onGroupChange={(next) => setParam({ group: next, page: "1" })}
            onViewChange={(next) => {
              // 个人偏好（按身份 + 视角隔离）；URL 显式 view 仍优先
              saveBusinessObjectViewPreference(authUserId, perspective, next);
              setParam({ view: next });
            }}
            onDomainChange={(next) => setParam({ domain: next, page: "1" })}
            onStatusChange={(next) => setParam({ status: next, page: "1" })}
            onSearchChange={setSearchInput}
          />
        }
      />
      {isBusinessPerspective && !canMaintainObjects ? (
        <Alert
          type="info"
          showIcon
          data-testid="nav05-business-object-readonly"
          message={t("nav05.businessObject.readOnlyTitle")}
          description={t("nav05.businessObject.readOnlyDesc")}
          style={{ marginBottom: 12 }}
        />
      ) : null}
      {referenceLoadFailed ? (
        <Alert
          type="warning"
          showIcon
          message={t("businessObject.referenceLoadFailed")}
          description={t("businessObject.referenceLoadFailedHint")}
          action={
            <Button size="small" onClick={retryReferenceLists}>
              {t("common.retry")}
            </Button>
          }
          style={{ marginBottom: 12 }}
        />
      ) : null}
      {loadError ? (
        <Alert
          type="error"
          showIcon
          message={t("businessObject.messages.loadFailed")}
          description={
            <Space direction="vertical" size={2}>
              <Typography.Text>
                {t("businessObject.messages.loadFailedHint")}
              </Typography.Text>
              <Typography.Text type="secondary">
                {t("businessObject.errors.rawInfo", { detail: loadError })}
              </Typography.Text>
            </Space>
          }
          action={
            <Button size="small" onClick={() => void load()}>
              {t("common.retry")}
            </Button>
          }
          style={{ marginBottom: 12 }}
        />
      ) : null}
      {!loading && !loadError && filteredRows.length === 0 ? (
        <Empty description={t("businessObject.filters.empty")} />
      ) : groupedRows ? (
        <>
          <BusinessObjectGroupSections groups={groupedRows} labelFor={groupLabel}>
            {(grouped) =>
              view === "card" ? (
                <BusinessObjectCardGrid
                  rows={grouped.rows}
                  nameByCode={domainNameByCode}
                  canMaintain={canMaintainObjects}
                  onEdit={onEdit}
                  onDelete={(code) => void onDelete(code)}
                  onOpenDetail={(row) => openDetail(row.code)}
                  detailSearch={detailSearch}
                  fieldScope={fieldScope}
                  classById={classById}
                />
              ) : (
                <Table
                  loading={loading}
                  dataSource={grouped.rows}
                  pagination={false}
                  rowKey="code"
                  columns={columns}
                />
              )
            }
          </BusinessObjectGroupSections>
          {showCardPagination ? cardPagination : null}
        </>
      ) : view === "card" ? (
        <>
          <BusinessObjectCardGrid
            rows={pagedRows}
            nameByCode={domainNameByCode}
            canMaintain={canMaintainObjects}
            onEdit={onEdit}
            onDelete={(code) => void onDelete(code)}
            onOpenDetail={(row) => openDetail(row.code)}
            detailSearch={detailSearch}
            fieldScope={fieldScope}
            classById={classById}
          />
          {showCardPagination ? cardPagination : null}
        </>
      ) : (
        <Table
          loading={loading}
          dataSource={pagedRows}
          pagination={tablePagination}
          rowKey="code"
          columns={columns}
        />
      )}

      <BusinessObjectFormModal
        form={form}
        open={modalOpen}
        editing={editing}
        classes={classes}
        domains={domains}
        occupiedByClassId={occupiedByClassId}
        existingCodes={existingCodes}
        referenceLoadFailed={referenceLoadFailed}
        isDirty={() => form.isFieldsTouched(true)}
        onCancel={onCancelModal}
        onSubmit={(values) => void onSubmit(values)}
      />

      {/* 建模向导入口：与工作台落地页同一个向导（它自己建类 + 字段 + 对象） */}
      <ObjectModelingWizard
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        onCreated={(created) => {
          setWizardOpen(false);
          navigate(
            `/business-objects/${encodeURIComponent(created)}${detailSearch}`,
          );
        }}
      />
    </div>
  );
}
