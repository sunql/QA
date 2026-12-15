import { useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Empty,
  Form,
  Input,
  message,
  Modal,
  Popconfirm,
  Segmented,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
} from "antd";
import { useTranslation } from "react-i18next";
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
  listBusinessObjects,
  updateBusinessObject,
} from "../api/businessObject";
import { listDataDomains } from "../api/dataDomain";
import type { DataDomain } from "../types/dataDomain";
import { listClasses } from "../api/ontology";
import type { OntologyClass } from "../types/ontology";
import BusinessObjectCardGrid from "./business-object/BusinessObjectCardGrid";

const SEARCH_DEBOUNCE_MS = 300;

export default function BusinessObjectPage() {
  const { t } = useTranslation();
  const [rows, setRows] = useState<BusinessObject[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<BusinessObject | null>(null);
  const [classes, setClasses] = useState<OntologyClass[]>([]);
  const [domains, setDomains] = useState<DataDomain[]>([]);
  const [form] = Form.useForm();
  const [searchParams, setSearchParams] = useSearchParams();
  const [loadError, setLoadError] = useState<string | null>(null);
  const { code: detailCode } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const restoredRef = useRef(false);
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

  // 本体类选项（label 含别名，方便模糊匹配时一眼看出）
  const classOptions = useMemo(
    () =>
      classes.map((c) => ({
        value: c.id,
        label: c.classAlias ? `${c.className}（${c.classAlias}）` : c.className,
        data: c,
      })),
    [classes],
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
    void load();
    void loadClasses();
    void listDataDomains(true)
      .then(setDomains)
      .catch(() => setDomains([]));
  }, []);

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
    if (detailCode || loading || restoredRef.current) return;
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
    const target = rows.find((r) => r.code === detailCode);
    return (
      <div style={{ padding: 24 }}>
        <Button style={{ marginBottom: 12 }} onClick={() => navigate(-1)}>
          返回列表
        </Button>
        {target ? (
          <Card title={`${target.name}（${target.code}）`}>
            <p>{`主域：${target.primaryDomainId || "—"}`}</p>
            <p>{`附域：${(target.attachedDomainIds ?? []).join("、") || "—"}`}</p>
            <p>{`头表类 ID：${target.headerClassId ?? "待完善"}`}</p>
            <p>{`图标签：${target.graphLabel ?? "—"}`}</p>
            <p>{`说明：${target.description ?? "—"}`}</p>
          </Card>
        ) : (
          <Empty description="对象不存在或无权访问" />
        )}
      </div>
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
        <Button type="primary" onClick={onCreate}>
          {t("businessObject.newButton")}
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
        <span data-testid="ont01-total">共 {filteredRows.length} 个</span>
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
              render: (_, row) => (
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
              ),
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
    </div>
  );
}
