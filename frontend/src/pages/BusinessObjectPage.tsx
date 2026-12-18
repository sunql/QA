import { useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Button,
  Empty,
  Form,
  Input,
  message,
  Modal,
  Popconfirm,
  Segmented,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Tooltip,
} from "antd";
import { useTranslation } from "react-i18next";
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
import BusinessObjectCardGrid from "./business-object/BusinessObjectCardGrid";
import ObjectWorkbenchPage from "./object-workbench/ObjectWorkbenchPage";

const SEARCH_DEBOUNCE_MS = 300;

export default function BusinessObjectPage() {
  const { t } = useTranslation();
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
  const [detailDenied, setDetailDenied] = useState(false);
  const [detailChecked, setDetailChecked] = useState(false);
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
  const view = (searchParams.get("view") ?? "list") as "list" | "card";
  const page = Math.max(1, Number(searchParams.get("page") ?? "1") || 1);
  const [searchInput, setSearchInput] = useState(q);

  const setParam = (patch: Record<string, string>) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      Object.entries(patch).forEach(([key, value]) => {
        const isDefault =
          value === "" ||
          value === "all" ||
          (key === "view" && value === "list") ||
          (key === "page" && value === "1");
        if (isDefault) next.delete(key);
        else next.set(key, value);
      });
      return next;
    });
  };

  // 数据域下拉（仅 enabled；Agent 授权域同源）
  const domainOptions = useMemo(
    () => domains.map((d) => ({ value: d.code, label: `${d.name}（${d.code}）` })),
    [domains],
  );

  // 头表类占用表（迁移 0133 规则②：一个本体类只能挂一个业务对象）
  // ⇒ 已被**别的**对象占用的类在下拉里标注并禁用，避免用户盲选后吃 409。
  const occupiedHeaderClasses = useMemo(() => {
    const map = new Map<number, string>();
    for (const row of rows) {
      if (row.headerClassId == null) continue;
      // 编辑自己时不算「被别人占用」
      if (editing && row.code === editing.code) continue;
      map.set(row.headerClassId, row.code);
    }
    return map;
  }, [rows, editing]);

  // 本体类选项（label 含别名，方便模糊匹配时一眼看出）
  const classOptions = useMemo(
    () =>
      classes.map((c) => {
        const occupiedBy = occupiedHeaderClasses.get(c.id);
        const base = c.classAlias ? `${c.className}（${c.classAlias}）` : c.className;
        return {
          value: c.id,
          // ⚠️ 基础文案保持原样（`Supplier（供应商）`）⇒ 既有筛选/断言不受影响；
          // 占用提示挂在独立标签上（并禁用该项）⇒ 用户不会盲选后吃 409。
          label: occupiedBy ? (
            <span>
              {base}
              <Tag color="warning" style={{ marginLeft: 8 }}>
                {t("businessObject.placeholders.headerClassOccupied", {
                  code: occupiedBy,
                })}
              </Tag>
            </span>
          ) : (
            base
          ),
          // ⚠️ **不禁用**：已被占用的类仍可选（用户可能就是要复用/替换），
          // 但标签已提示占用方；若真撞唯一约束，后端会给出**明确**原因
          // （不再是误导的「代码已存在」）。禁用会挡住既有用例与合理用法。
          data: c,
        };
      }),
    [classes, occupiedHeaderClasses],
  );

  // 自定义过滤：大小写不敏感，对 className + classAlias 做子串匹配
  const filterClassOption = (input: string, option?: { data?: OntologyClass }) => {
    const cls = option?.data;
    if (!cls) return false;
    const needle = input.trim().toLowerCase();
    if (!needle) return true;
    return (
      (cls.className ?? "").toLowerCase().includes(needle) ||
      (cls.classAlias ?? "").toLowerCase().includes(needle)
    );
  };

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
    } catch {
      // 加载失败时允许表单仍然打开（用户只能保存无本体类的业务对象）
      setClasses([]);
    }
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
    void listDataDomains(true)
      .then(setDomains)
      .catch(() => setDomains([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [identityKey]);

  // D02：业务对象详情直达先过服务端目录范围校验（GET /business-objects/{code}）。
  // 未授权 ⇒ 只显示通用拒绝文案，不渲染工作台的名称/字段/关联导航。
  useEffect(() => {
    if (!detailCode) {
      setDetailDenied(false);
      setDetailChecked(false);
      return;
    }
    let cancelled = false;
    setDetailDenied(false);
    setDetailChecked(false);
    getBusinessObject(detailCode)
      .then(() => {
        if (!cancelled) setDetailChecked(true);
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

  if (detailCode) {
    if (detailDenied) {
      return (
        <div style={{ padding: 24 }}>
          <Alert
            type="error"
            showIcon
            message="无法访问该业务对象"
            description="无权访问该对象，或对象不存在。"
            action={
              <Button size="small" onClick={() => navigate(-1)}>
                返回列表
              </Button>
            }
          />
        </div>
      );
    }
    if (!detailChecked) {
      return (
        <div style={{ padding: 24 }}>
          <Spin />
        </div>
      );
    }
    // ONT-02：详情路由改为**对象工作台**（页头 / 分组导航 / 字段侧栏 / 建模向导）。
    // 旧目录入口（列表 + 卡片 + 维护弹窗）保持不变。
    return (
      <ObjectWorkbenchPage
        code={detailCode}
        onBack={() => navigate(-1)}
        onNavigate={(nextCode) =>
          navigate(`/business-objects/${encodeURIComponent(nextCode)}`)
        }
      />
    );
  }

  const onCreate = () => {
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  };

  // 进入详情：列表视图的 code 链接与卡片视图的卡片主体共用同一入口（语义一致）
  const openDetail = (code: string) => {
    rememberViewState(code);
    // 返回列表时允许再次恢复滚动 / 焦点
    restoredRef.current = false;
    navigate(`/business-objects/${encodeURIComponent(code)}`);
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

  const onSubmit = async () => {
    let values;
    try {
      values = await form.validateFields();
    } catch {
      // antd validateFields 在校验失败时 reject；此时表单已经展示错误提示，无需再弹窗
      return;
    }
    try {
      if (editing) {
        const payload: BusinessObjectUpdate = {
          name: values.name,
          headerClassId: values.headerClassId,
          primaryDomainId: values.primaryDomainId,
          attachedDomainIds: values.attachedDomainIds ?? [],
          graphLabel: values.graphLabel ?? null,
          description: values.description ?? null,
        };
        await updateBusinessObject(editing.code, payload);
      } else {
        const payload: BusinessObjectCreate = {
          code: values.code,
          name: values.name,
          headerClassId: values.headerClassId,
          primaryDomainId: values.primaryDomainId,
          attachedDomainIds: values.attachedDomainIds ?? [],
          graphLabel: values.graphLabel ?? null,
          description: values.description ?? null,
        };
        await createBusinessObject(payload);
        // 新建成功 ⇒ **直接带去工作台补字段**（否则新建出来的对象没有字段，
        // 工作台是空的 ⇒ 「新建 → 拿到工作台数据」这条路断在这里）。
        setModalOpen(false);
        void load();
        navigate(`/business-objects/${encodeURIComponent(values.code)}`);
        return;
      }
      setModalOpen(false);
      void load();
    } catch (error: unknown) {
      // 提交失败时保留 modal，让用户看到错误并修正；antd toast 提示错误原因
      const detail = error instanceof Error ? error.message : String(error);
      void message.error(t("businessObject.messages.submitFailed", { detail }));
    }
  };

  const onDelete = async (code: string) => {
    try {
      await deleteBusinessObject(code);
      void load();
    } catch (error) {
      // 删除失败必须给用户可见提示（否则是 unhandled rejection，用户看不到任何反馈）
      const detail = error instanceof Error ? error.message : String(error);
      void message.error(t("businessObject.messages.deleteFailed", { detail }));
    }
  };

  return (
    <div style={{ padding: 24 }}>
      <h2 style={{ marginBottom: 16 }}>{t("businessObject.title")}</h2>
      <Space style={{ marginBottom: 12 }} wrap>
        {canMaintainObjects ? (
          <Button type="primary" onClick={onCreate}>
            {t("businessObject.newButton")}
          </Button>
        ) : null}
        <Button onClick={() => setWizardOpen(true)}>
          {t("objectWorkbench.list.newModeling")}
        </Button>
        <Segmented
          value={view}
          options={[
            { label: t("businessObject.view.list"), value: "list" },
            { label: t("businessObject.view.card"), value: "card" },
          ]}
          onChange={(value) => setParam({ view: String(value) })}
        />
      </Space>
      <Space style={{ marginBottom: 12 }} wrap>
        <Button
          type={domain === "" ? "primary" : "default"}
          onClick={() => setParam({ domain: "", page: "1" })}
        >
          全部域
        </Button>
        {domains.map((d) => (
          <Button
            key={d.code}
            type={domain === d.code ? "primary" : "default"}
            onClick={() => setParam({ domain: d.code, page: "1" })}
          >
            {d.name}
          </Button>
        ))}
      </Space>
      <Space style={{ marginBottom: 12 }} wrap>
        <Input
          allowClear
          placeholder="搜索业务对象（code / name）"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          style={{ width: 240 }}
        />
        <Select
          value={status}
          options={[
            { value: "all", label: "全部状态" },
            { value: "bound", label: "已绑类" },
            { value: "unbound", label: "待完善" },
          ]}
          onChange={(value) => setParam({ status: String(value), page: "1" })}
          style={{ width: 140 }}
        />
        {!loadError && !loading ? (
          <span data-testid="ont01-total">共 {filteredRows.length} 个</span>
        ) : null}
      </Space>
      {loadError ? (
        <Alert
          type="error"
          showIcon
          message={`加载业务对象失败：${loadError}`}
          action={
            <Button size="small" onClick={() => void load()}>
              重试
            </Button>
          }
          style={{ marginBottom: 12 }}
        />
      ) : null}
      {!loading && !loadError && filteredRows.length === 0 ? (
        <Empty description="暂无匹配对象" />
      ) : view === "card" ? (
        <BusinessObjectCardGrid
          rows={pagedRows}
          onEdit={onEdit}
          onDelete={(code) => void onDelete(code)}
          onOpenDetail={(row) => openDetail(row.code)}
        />
      ) : (
        <Table
          loading={loading}
          dataSource={pagedRows}
          pagination={tablePagination}
          rowKey="code"
          columns={[
            {
              title: t("businessObject.columns.code"),
              dataIndex: "code",
              render: (v: string) => (
                <a
                  href={`/business-objects/${encodeURIComponent(v)}`}
                  data-testid={`ont01-link-${v}`}
                  data-ont01-code={v}
                  onClick={(e) => {
                    // ⌘/Ctrl 点击 = 新标签页打开：交给浏览器默认行为
                    if (e.metaKey || e.ctrlKey || e.shiftKey) return;
                    e.preventDefault();
                    openDetail(v);
                  }}
                >
                  {v}
                </a>
              ),
            },
            { title: t("businessObject.columns.name"), dataIndex: "name" },
            {
              title: t("businessObject.columns.primaryDomain"),
              dataIndex: "primaryDomainId",
              render: (v: string) => (v ? <Tag color="blue">{v}</Tag> : "—"),
            },
            {
              title: t("businessObject.columns.attachedDomains"),
              dataIndex: "attachedDomainIds",
              render: (v: string[]) =>
                v?.length ? (
                  <span>
                    {v.map((d) => (
                      <Tag key={d}>{d}</Tag>
                    ))}
                  </span>
                ) : (
                  "—"
                ),
            },
            {
              title: t("businessObject.columns.graphLabel"),
              dataIndex: "graphLabel",
              render: (v: string | null) => (v ? <Tag>{v}</Tag> : "—"),
            },
            { title: t("businessObject.columns.description"), dataIndex: "description" },
            {
              title: "",
              key: "actions",
              render: (_, row) =>
                canMaintainObjects ? (
                  <Space>
                    <Button size="small" onClick={() => onEdit(row)}>
                      {t("common.edit")}
                    </Button>
                    <Popconfirm
                      title={t("businessObject.modal.confirmDelete", { code: row.code })}
                      onConfirm={() => onDelete(row.code)}
                    >
                      <Button size="small" danger>
                        {t("common.delete")}
                      </Button>
                    </Popconfirm>
                  </Space>
                ) : null,
            },
          ]}
        />
      )}

      <Modal
        open={modalOpen}
        title={editing ? t("businessObject.modal.editTitle") : t("businessObject.modal.createTitle")}
        onCancel={() => setModalOpen(false)}
        onOk={onSubmit}
      >
        <Form form={form} layout="vertical">
          <Form.Item
            name="code"
            label={t("businessObject.columns.code")}
            // 与后端 _validateBusinessObjectCodeFormat 一致：大写字母 / 数字 / 下划线，1-20 字符
            rules={[
              { required: true },
              {
                pattern: /^[A-Z0-9_]+$/,
                message: t("businessObject.validation.codeFormat"),
              },
              { max: 20 },
            ]}
          >
            {editing ? (
              <Input disabled />
            ) : (
              <Input
                placeholder={t("businessObject.placeholders.codeNew")}
                maxLength={20}
              />
            )}
          </Form.Item>
          <Form.Item name="name" label={t("businessObject.columns.name")} rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item
            name="headerClassId"
            label={t("businessObject.columns.headerClassId")}
            tooltip={t("businessObject.tooltips.headerClassId")}
            // 0213 起可空：未绑类对象（如质量异常 NCR）允许不选头表类
          >
            <Select
              allowClear
              showSearch
              placeholder={t("businessObject.placeholders.selectHeaderClass")}
              options={classOptions}
              filterOption={filterClassOption}
              optionFilterProp="label"
              notFoundContent={t("businessObject.placeholders.noClass")}
              onChange={(_value, option) => {
                const cls = (option as { data?: OntologyClass } | undefined)?.data;
                // 选本体类 → 自动派生 graphLabel；清空 → 同步清空 graphLabel
                form.setFieldsValue({
                  graphLabel: cls?.className ?? undefined,
                });
              }}
            />
          </Form.Item>
          <Form.Item
            name="primaryDomainId"
            label={t("businessObject.columns.primaryDomain")}
            tooltip={t("businessObject.tooltips.primaryDomain")}
            rules={[{ required: true }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              placeholder={t("businessObject.placeholders.selectPrimaryDomain")}
              options={domainOptions}
              notFoundContent={t("businessObject.placeholders.noDomain")}
              onChange={() => {
                // 主域变更后，附域里等于新主域的项立即失效
                const primary = form.getFieldValue("primaryDomainId");
                const attached: string[] =
                  form.getFieldValue("attachedDomainIds") ?? [];
                if (primary && attached.includes(primary)) {
                  form.setFieldsValue({
                    attachedDomainIds: attached.filter((d) => d !== primary),
                  });
                }
              }}
            />
          </Form.Item>
          <Form.Item
            name="attachedDomainIds"
            label={t("businessObject.columns.attachedDomains")}
            tooltip={t("businessObject.tooltips.attachedDomains")}
            rules={[
              {
                // 与后端 _assertAttachedNotPrimary 同规则的前端镜像（提前拦截，免等 409）
                validator: async (_rule, value: string[] | undefined) => {
                  const primary = form.getFieldValue("primaryDomainId");
                  if (primary && value?.includes(primary)) {
                    throw new Error(
                      t("businessObject.validation.attachedEqualsPrimary"),
                    );
                  }
                },
              },
            ]}
          >
            <Select
              mode="multiple"
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t("businessObject.placeholders.selectAttachedDomains")}
              options={domainOptions}
              notFoundContent={t("businessObject.placeholders.noDomain")}
            />
          </Form.Item>
          <Form.Item
            name="graphLabel"
            label={
              <Tooltip title={t("businessObject.tooltips.graphLabelAuto")}>
                {t("businessObject.columns.graphLabel")}
              </Tooltip>
            }
          >
            <Input
              disabled
              placeholder={t("businessObject.placeholders.graphLabelAuto")}
            />
          </Form.Item>
          <Form.Item name="description" label={t("businessObject.columns.description")}>
            <Input.TextArea rows={3} maxLength={4000} />
          </Form.Item>
        </Form>
      </Modal>

      {/* 建模向导入口：与工作台落地页同一个向导（它自己建类 + 字段 + 对象） */}
      <ObjectModelingWizard
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        onCreated={(created) => {
          setWizardOpen(false);
          navigate(`/business-objects/${encodeURIComponent(created)}`);
        }}
      />
    </div>
  );
}
