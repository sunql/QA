import { describe, expect, it, vi, beforeEach } from "vitest";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import { i18n } from "../i18n";

const { listClassesMock } = vi.hoisted(() => ({ listClassesMock: vi.fn() }));
vi.mock("../api/businessObject", () => ({
  listBusinessObjects: vi.fn().mockResolvedValue([]),
  createBusinessObject: vi.fn().mockResolvedValue({}),
  updateBusinessObject: vi.fn().mockResolvedValue({}),
  deleteBusinessObject: vi.fn(),
}));
vi.mock("../api/dataDomain", () => ({
  listDataDomains: vi.fn().mockResolvedValue([
    {
      code: "PROCUREMENT",
      name: "采购域",
      primaryOrgId: null,
      primaryOrgName: null,
      description: null,
      enabled: true,
      createdTime: "2026-10-25T00:00:00Z",
      updatedTime: "2026-10-25T00:00:00Z",
    },
  ]),
}));
vi.mock("../api/ontology", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/ontology")>();
  return { ...actual, listClasses: listClassesMock };
});

import BusinessObjectPage from "../pages/BusinessObjectPage";

const wrapper = ({ children }: { children: React.ReactNode }) => (
  <MemoryRouter>
    <ConfigProvider locale={zhCN}>
      <I18nextProvider i18n={i18n}>{children}</I18nextProvider>
    </ConfigProvider>
  </MemoryRouter>
);

const supplierClass = {
  id: 11,
  className: "Supplier",
  classAlias: "供应商",
  description: null,
  sourceTable: null,
  parentClassId: null,
  objectType: "Master",
  objectOwner: null,
  createdBy: null,
  createdTime: null,
  updatedTime: null,
  version: 1,
  validFrom: null,
  validTo: null,
};
const purchaseOrderClass = {
  id: 22,
  className: "PurchaseOrder",
  classAlias: "采购订单",
  description: null,
  sourceTable: null,
  parentClassId: null,
  objectType: "Transaction",
  objectOwner: null,
  createdBy: null,
  createdTime: null,
  updatedTime: null,
  version: 1,
  validFrom: null,
  validTo: null,
};

const modalScope = () => {
  const modal = document.querySelector(".ant-modal-content") as HTMLElement;
  if (!modal) throw new Error("modal not found");
  return modal;
};

/** UI-V07：写入口合并进「新建」下拉 ⇒ 先开菜单再点「新建业务对象」条目。 */
async function clickCreateMenuItem(): Promise<void> {
  fireEvent.click(screen.getByTestId("bizobj-new-menu"));
  fireEvent.click(await screen.findByRole("menuitem", { name: /新建业务对象/ }));
}

/** admin 身份（D02 · V1.4：写入口按服务端同口径的 admin 判定展示）。 */
const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "d02-admin",
  displayName: "D02 admin",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["user", "admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

describe("BusinessObjectPage", () => {

  beforeEach(async () => {
    useAuthStore.setState({ token: "test-jwt", user: ADMIN_USER });
    listClassesMock.mockReset();
    listClassesMock.mockResolvedValue([supplierClass, purchaseOrderClass]);
    const { listBusinessObjects } = await import("../api/businessObject");
    vi.mocked(listBusinessObjects).mockReset();
    vi.mocked(listBusinessObjects).mockResolvedValue([
      {
        code: "SUPPLIER",
        name: "供应商",
        graphLabel: "Supplier",
        headerClassId: 11,
        primaryDomainId: "PROCUREMENT",
        attachedDomainIds: [],
        description: null,
        createdTime: "2026-09-04T00:00:00Z",
        updatedTime: "2026-09-04T00:00:00Z",
      },
    ]);
  });

  it("非 admin 看不到写入口（D02 · V1.4：按服务端同口径展示）", async () => {
    useAuthStore.setState({
      token: "test-jwt",
      user: { ...ADMIN_USER, roles: ["user"] },
    });
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => {
      expect(screen.getByText("业务对象管理")).toBeInTheDocument();
    });
    // UI-V07：写入口收进「新建」下拉 ⇒ 无维护权时整个下拉不出现
    expect(screen.queryByTestId("bizobj-new-menu")).toBeNull();
    expect(screen.queryByRole("button", { name: /编\s*辑/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /删\s*除/ })).toBeNull();
  });

  it("renders title and new button", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => {
      expect(screen.getByText("业务对象管理")).toBeInTheDocument();
    });
  });

  it("UI-01：使用 PageHeader 输出唯一 h1 主标题，且页面不重复输出面包屑", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => {
      expect(screen.getByTestId("page-header")).toBeInTheDocument();
    });
    const headings = screen.getAllByRole("heading", { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent("业务对象管理");
    expect(screen.queryByTestId("center-breadcrumb")).toBeNull();
  });

  it("loads and renders business objects", async () => {
    const { listBusinessObjects } = await import("../api/businessObject");
    vi.mocked(listBusinessObjects).mockResolvedValue([
      {
        code: "SUPPLIER",
        name: "供应商",
        graphLabel: "Supplier",
        headerClassId: 11,
        primaryDomainId: "PROCUREMENT",
        attachedDomainIds: [],
        description: null,
        createdTime: "2026-09-04T00:00:00Z",
        updatedTime: "2026-09-04T00:00:00Z",
      },
    ]);
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => {
      expect(screen.getByText("供应商")).toBeInTheDocument();
    });
  });

  it("打开新建弹窗时加载本体类列表（一次）", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await clickCreateMenuItem();
    await waitFor(() => expect(listClassesMock).toHaveBeenCalled());
    expect(listClassesMock).toHaveBeenCalledTimes(1);
  });

  it("headerClassId 下拉框含 showSearch，可按 className 与 classAlias 模糊过滤", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await clickCreateMenuItem();
    await waitFor(() => expect(listClassesMock).toHaveBeenCalled());

    // 限定到 modal 内（避免与 Table column header 冲突）
    const modal = await waitFor(() => modalScope());
    // 用 Form.Item label 精确定位 headerClassId 对应的 ant-select
    const headerClassItem = (within(modal).getByText("头表类") as HTMLElement).closest(
      ".ant-form-item",
    ) as HTMLElement;
    const headerSelect = headerClassItem.querySelector(".ant-select-selector") as HTMLElement;
    fireEvent.mouseDown(headerSelect);

    // 两条都应该可见（dropdown 渲染到 body，但文字可全局查找）
    await within(document.body).findByText("Supplier（供应商）");
    expect(within(document.body).queryByText("PurchaseOrder（采购订单）")).toBeInTheDocument();

    // showSearch 的搜索输入框（antd 渲染在 selector 内）
    const searchInput = headerClassItem.querySelector(
      "input.ant-select-selection-search-input",
    ) as HTMLInputElement;

    // 输入 "采购" → Supplier 被过滤，PurchaseOrder 保留
    fireEvent.change(searchInput, { target: { value: "采购" } });
    await waitFor(() => {
      expect(within(document.body).queryByText("Supplier（供应商）")).toBeNull();
    });
    expect(within(document.body).queryByText("PurchaseOrder（采购订单）")).toBeInTheDocument();

    // "sup" 大小写不敏感匹配 Supplier
    fireEvent.change(searchInput, { target: { value: "sup" } });
    await waitFor(() => {
      expect(within(document.body).queryByText("Supplier（供应商）")).toBeInTheDocument();
    });
    expect(within(document.body).queryByText("PurchaseOrder（采购订单）")).toBeNull();
  });

  it("选择 headerClassId 后 graphLabel 自动填充本体类名，且 graphLabel 输入框被禁用", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await clickCreateMenuItem();
    await waitFor(() => expect(listClassesMock).toHaveBeenCalled());

    const modal = await waitFor(() => modalScope());
    const headerClassItem = within(modal).getByText("头表类").closest(".ant-form-item") as HTMLElement;
    const headerSelect = headerClassItem.querySelector(".ant-select-selector") as HTMLElement;
    fireEvent.mouseDown(headerSelect);
    // ⚠️ 用 **PurchaseOrder**（未被占用）而不是 Supplier（已被 SUPPLIER 占用 ⇒ 已禁用）
    fireEvent.click(await within(document.body).findByText("PurchaseOrder（采购订单）"));

    // graphLabel 字段应该是 Input.disabled，且值为 "PurchaseOrder"
    const graphLabelInput = (await screen.findByDisplayValue("PurchaseOrder")) as HTMLInputElement;
    expect(graphLabelInput).toBeDisabled();
  });

  it("清空 headerClassId 时 graphLabel 也被清空", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await clickCreateMenuItem();
    await waitFor(() => expect(listClassesMock).toHaveBeenCalled());

    const modal = await waitFor(() => modalScope());
    const headerClassItem = within(modal).getByText("头表类").closest(".ant-form-item") as HTMLElement;
    const headerSelect = headerClassItem.querySelector(".ant-select-selector") as HTMLElement;
    fireEvent.mouseDown(headerSelect);
    fireEvent.click(await within(document.body).findByText("PurchaseOrder（采购订单）"));
    await screen.findByDisplayValue("PurchaseOrder");

    // antd 在选中后才把 .ant-select-clear 放进 DOM；先等它出现
    const clearIcon = await waitFor(() => {
      const el = headerClassItem.querySelector(".ant-select-clear") as HTMLElement | null;
      if (!el) throw new Error("clear icon not rendered yet");
      return el;
    });
    fireEvent.mouseDown(clearIcon);

    await waitFor(() => {
      expect(screen.queryByDisplayValue("PurchaseOrder")).toBeNull();
    });
  });

  it("提交时 payload 携带 headerClassId + 自动派生的 graphLabel", async () => {
    const { createBusinessObject } = await import("../api/businessObject");
    vi.mocked(createBusinessObject).mockClear();
    render(<BusinessObjectPage />, { wrapper });
    await clickCreateMenuItem();
    await waitFor(() => expect(listClassesMock).toHaveBeenCalled());

    const modal = await waitFor(() => modalScope());

    // 填 code — 现在是自由输入的 Input（必须能输入新 code，否则无新增 UI）
    const codeInput = within(modal).getByLabelText("代码") as HTMLInputElement;
    fireEvent.change(codeInput, { target: { value: "INVOICE" } });

    const nameInput = within(modal).getByLabelText("名称") as HTMLInputElement;
    fireEvent.change(nameInput, { target: { value: "发票对象" } });

    // 选 headerClassId → PurchaseOrder（Supplier 已被 SUPPLIER 占用 ⇒ 前端已禁用）
    const headerClassItem = within(modal).getByText("头表类").closest(".ant-form-item") as HTMLElement;
    const headerSelect = headerClassItem.querySelector(".ant-select-selector") as HTMLElement;
    fireEvent.mouseDown(headerSelect);
    fireEvent.click(await within(document.body).findByText("PurchaseOrder（采购订单）"));

    // 选主数据域（0133 起必填）
    const domainItem = within(modal).getByText("主数据域").closest(".ant-form-item") as HTMLElement;
    const domainSelect = domainItem.querySelector(".ant-select-selector") as HTMLElement;
    fireEvent.mouseDown(domainSelect);
    fireEvent.click(await within(document.body).findByText("采购域（PROCUREMENT）"));

    // 提交
    fireEvent.click(within(modal).getByRole("button", { name: /保\s*存/ }));

    await waitFor(() => expect(createBusinessObject).toHaveBeenCalled());
    const payload = vi.mocked(createBusinessObject).mock.calls[0][0];
    expect(payload.code).toBe("INVOICE");
    expect(payload.name).toBe("发票对象");
    expect(payload.headerClassId).toBe(22);
    expect(payload.primaryDomainId).toBe("PROCUREMENT");
    expect(payload.graphLabel).toBe("PurchaseOrder");
  });

  it("新建时 code 字段必须是自由输入（不是已有 code 的下拉），且格式非法时**前置禁用**提交", async () => {
    const { createBusinessObject } = await import("../api/businessObject");
    vi.mocked(createBusinessObject).mockClear();
    render(<BusinessObjectPage />, { wrapper });
    await clickCreateMenuItem();
    await waitFor(() => expect(listClassesMock).toHaveBeenCalled());

    const modal = await waitFor(() => modalScope());

    // code 字段是 <input>，不是 <select>
    const codeInput = within(modal).getByLabelText("代码") as HTMLInputElement;
    expect(codeInput.tagName).toBe("INPUT");
    expect(codeInput.hasAttribute("disabled")).toBe(false);

    // 格式非法（小写 + 含 -）→ 前端**前置挡住**：保存按钮禁用 + 列出原因
    fireEvent.change(codeInput, { target: { value: "bad-code" } });
    const nameInput = within(modal).getByLabelText("名称") as HTMLInputElement;
    fireEvent.change(nameInput, { target: { value: "非法 code 测试" } });

    // 选头表类 + 主数据域（0133 起均必填；code 格式非法时才应拦下提交）
    const headerClassItem = within(modal).getByText("头表类").closest(".ant-form-item") as HTMLElement;
    const headerSelect = headerClassItem.querySelector(".ant-select-selector") as HTMLElement;
    fireEvent.mouseDown(headerSelect);
    fireEvent.click(await within(document.body).findByText("PurchaseOrder（采购订单）"));

    // 选主数据域（0133 起必填；code 格式非法时才应拦下提交）
    const domainItem = within(modal).getByText("主数据域").closest(".ant-form-item") as HTMLElement;
    const domainSelect = domainItem.querySelector(".ant-select-selector") as HTMLElement;
    fireEvent.mouseDown(domainSelect);
    fireEvent.click(await within(document.body).findByText("采购域（PROCUREMENT）"));

    // ⚠️ 《界面可用性与可理解性规范》§2.4：**前置禁用**，不许「填完才炸」。
    //    ⇒ 禁用发生在点按钮之前，且原因当场列出来。
    await waitFor(() => {
      expect(within(modal).getByText(/代码只能用大写字母、数字和下划线/)).toBeInTheDocument();
    });
    const saveButton = within(modal).getByRole("button", { name: /保\s*存/ });
    expect(saveButton).toBeDisabled();
    fireEvent.click(saveButton);
    expect(createBusinessObject).not.toHaveBeenCalled();

    // 修正为合法 code（INVOICE_2026） → 阻塞项消失 → 提交成功
    fireEvent.change(codeInput, { target: { value: "INVOICE_2026" } });
    await waitFor(() => {
      expect(within(modal).getByRole("button", { name: /保\s*存/ })).not.toBeDisabled();
    });
    fireEvent.click(within(modal).getByRole("button", { name: /保\s*存/ }));
    await waitFor(() => expect(createBusinessObject).toHaveBeenCalledTimes(1));
    expect(vi.mocked(createBusinessObject).mock.calls[0][0].code).toBe("INVOICE_2026");
  });

  it("编辑模式 code 字段被禁用", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    // 限定到表格行内（避免与其他同名按钮冲突）；antd 中文按钮默认字间加空格，用正则匹配
    const supplierRow = screen.getByText("供应商").closest("tr") as HTMLElement;
    const editButton = within(supplierRow).getByRole("button", { name: /编\s*辑/ });
    fireEvent.click(editButton);
    const modal = await waitFor(() => modalScope());

    const codeInput = within(modal).getByLabelText("代码") as HTMLInputElement;
    expect(codeInput.tagName).toBe("INPUT");
    expect(codeInput).toBeDisabled();
    expect(codeInput.value).toBe("SUPPLIER");
  });
});

// ─────────────────────────────────────────────────────────────────────
// 卡片视图（ONT-01 双视图）：信息卡 + hover 右上角 编辑/删除 入口
// ─────────────────────────────────────────────────────────────────────
describe("业务对象卡片视图", () => {
  const richObject = {
    code: "AR",
    name: "到货单",
    graphLabel: "DWD_ARRIVAL_ORDER_DTL",
    headerClassId: 11,
    primaryDomainId: "PROCUREMENT",
    attachedDomainIds: ["FINANCE", "LOGISTICS"],
    description: "供应商的到货信息，INTER_COM_CODE=1 且 INTER_SITE_CODE=2",
    createdTime: "2026-09-04T00:00:00Z",
    updatedTime: "2026-09-04T00:00:00Z",
  };

  const cardWrapper = ({ children }: { children: React.ReactNode }) => (
    <MemoryRouter initialEntries={["/business-objects?view=card"]}>
      <ConfigProvider locale={zhCN}>
        <I18nextProvider i18n={i18n}>{children}</I18nextProvider>
      </ConfigProvider>
    </MemoryRouter>
  );

  beforeEach(async () => {
    // 本块自带 fixture（不依赖兄弟 describe 的 beforeEach）——
    // 否则单跑本块（-t 过滤 / 拆文件）时 listClasses 返回 undefined ⇒ 整块红。
    listClassesMock.mockReset();
    listClassesMock.mockResolvedValue([]);
    const { listBusinessObjects, deleteBusinessObject } = await import("../api/businessObject");
    vi.mocked(listBusinessObjects).mockReset();
    vi.mocked(listBusinessObjects).mockResolvedValue([richObject]);
    vi.mocked(deleteBusinessObject).mockReset();
  });

  it("卡片渲染名称/描述/主域/图标签/附域", async () => {
    render(<BusinessObjectPage />, { wrapper: cardWrapper });
    const card = await screen.findByTestId("ont01-card-item-AR");
    expect(card).toHaveTextContent("到货单");
    expect(card).toHaveTextContent("AR");
    expect(card).toHaveTextContent("供应商的到货信息");
    expect(card).toHaveTextContent("PROCUREMENT");
    expect(card).toHaveTextContent("DWD_ARRIVAL_ORDER_DTL");
    expect(card).toHaveTextContent("FINANCE");
    expect(card).toHaveTextContent("LOGISTICS");
  });

  it("未绑本体类的卡片标记「待完善」", async () => {
    const { listBusinessObjects } = await import("../api/businessObject");
    vi.mocked(listBusinessObjects).mockResolvedValue([{ ...richObject, headerClassId: null }]);
    render(<BusinessObjectPage />, { wrapper: cardWrapper });
    const card = await screen.findByTestId("ont01-card-item-AR");
    // 断言渲染值 == 字典值（不是中文字面量）：组件里写死中文会导致本用例红
    expect(card).toHaveTextContent(i18n.t("businessObject.card.pendingBinding"));
  });

  it("卡片提供编辑入口：点击后打开编辑弹窗并回填 code（禁用）", async () => {
    render(<BusinessObjectPage />, { wrapper: cardWrapper });
    fireEvent.click(await screen.findByTestId("ont01-card-edit-AR"));
    const modal = await waitFor(() => modalScope());
    expect(within(modal).getByText("编辑业务对象")).toBeInTheDocument();
    const codeInput = within(modal).getByLabelText("代码") as HTMLInputElement;
    expect(codeInput.value).toBe("AR");
    expect(codeInput).toBeDisabled();
  });

  it("卡片提供删除入口：二次确认后调用删除", async () => {
    const { deleteBusinessObject } = await import("../api/businessObject");
    render(<BusinessObjectPage />, { wrapper: cardWrapper });
    fireEvent.click(await screen.findByTestId("ont01-card-delete-AR"));
    fireEvent.click(await screen.findByRole("button", { name: /确\s*定/ }));
    await waitFor(() => expect(deleteBusinessObject).toHaveBeenCalledWith("AR"));
  });

  it("卡片主体可进入详情页（点击卡片即登记焦点 code 并跳转）", async () => {
    render(<BusinessObjectPage />, { wrapper: cardWrapper });
    const link = await screen.findByTestId("ont01-link-AR");
    expect(link).toHaveAttribute("href", "/business-objects/AR");
    // 点卡片主体（描述区）也要走详情入口：登记焦点 code 是 openDetail 的可观测副作用
    fireEvent.click(screen.getByText("供应商的到货信息，INTER_COM_CODE=1 且 INTER_SITE_CODE=2"));
    await waitFor(() => expect(sessionStorage.getItem("ont01:focusCode")).toBe("AR"));
  });

  it("卡片可键盘聚焦并用 Enter 进入详情", async () => {
    render(<BusinessObjectPage />, { wrapper: cardWrapper });
    const card = await screen.findByTestId("ont01-card-item-AR");
    expect(card).toHaveAttribute("role", "link");
    expect(card).toHaveAttribute("tabindex", "0");
    fireEvent.keyDown(card, { key: "Enter" });
    await waitFor(() => expect(sessionStorage.getItem("ont01:focusCode")).toBe("AR"));
  });

  it("点编辑按钮不会误触发卡片跳转", async () => {
    render(<BusinessObjectPage />, { wrapper: cardWrapper });
    fireEvent.click(await screen.findByTestId("ont01-card-edit-AR"));
    await waitFor(() => expect(document.querySelector(".ant-modal-content")).not.toBeNull());
    expect(sessionStorage.getItem("ont01:focusCode")).toBeNull();
  });

  it("视图切换用 i18n 文案（列表 / 卡片），不硬编码", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => expect(screen.getByText("业务对象管理")).toBeInTheDocument());
    expect(screen.getByText("列表")).toBeInTheDocument();
    expect(screen.getByText("卡片")).toBeInTheDocument();
    // 文案必须来自字典（双语都补齐），而不是组件里写死的中文
    const { zhCN: zhDict, enUS: enDict } = await import("../i18n");
    expect(zhDict.businessObject.view.list).toBe("列表");
    expect(zhDict.businessObject.view.card).toBe("卡片");
    expect(enDict.businessObject.view.list).toBe("List");
    expect(enDict.businessObject.view.card).toBe("Cards");
  });
});

// ── 建模向导入口（2026-12-15 本地反馈：入口要出现在业务对象主页）──────────
describe("业务对象主页的建模向导入口", () => {
  beforeEach(() => {
    useAuthStore.setState({ token: "test-jwt", user: ADMIN_USER });
  });

  it("提供「新建对象并建模」按钮并能打开向导", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <BusinessObjectPage />
      </MemoryRouter>,
    );
    // UI-V07：建模入口收进「新建」下拉 ⇒ 先开菜单再点条目
    const trigger = await screen.findByTestId("bizobj-new-menu");
    await user.click(trigger);
    const entry = await screen.findByRole("menuitem", { name: /新建对象并建模/ });
    expect(entry).toBeInTheDocument();
    await user.click(entry);
    await waitFor(() => expect(document.querySelector(".ant-modal")).toBeTruthy());
  });
});
