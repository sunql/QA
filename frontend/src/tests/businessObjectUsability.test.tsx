import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import { enUS, i18n, zhCN } from "../i18n";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";

const { listClassesMock } = vi.hoisted(() => ({ listClassesMock: vi.fn() }));
vi.mock("../api/businessObject", () => ({
  listBusinessObjects: vi.fn().mockResolvedValue([]),
  getBusinessObject: vi.fn().mockResolvedValue({}),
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
import {
  describeBusinessObjectError,
  explainDomain,
  explainGraphLabel,
} from "../pages/business-object/businessObjectLabels";

const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "bizobj-admin",
  displayName: "Bizobj admin",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["user", "admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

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

const freeClass = {
  ...supplierClass,
  id: 22,
  className: "PurchaseOrder",
  classAlias: "采购订单",
};

const BO_ROW = {
  code: "SUPPLIER",
  name: "供应商",
  graphLabel: "Supplier",
  headerClassId: 11,
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: [],
  description: null,
  createdTime: "2026-09-04T00:00:00Z",
  updatedTime: "2026-09-04T00:00:00Z",
};

const wrapper = ({ children }: { children: React.ReactNode }) => (
  <MemoryRouter>
    <ConfigProvider locale={zhCNLocale}>
      <I18nextProvider i18n={i18n}>{children}</I18nextProvider>
    </ConfigProvider>
  </MemoryRouter>
);

const modalScope = () => {
  const modal = document.querySelector(".ant-modal-content") as HTMLElement;
  if (!modal) throw new Error("modal not found");
  return modal;
};

/** UI-V07：新建入口合并进「新建」下拉 ⇒ 先开菜单再点条目。 */
async function openNewMenu(): Promise<HTMLElement> {
  fireEvent.click(screen.getByTestId("bizobj-new-menu"));
  return await screen.findByRole("menu");
}

/** 走「新建」下拉 → 「新建业务对象」条目（等价于旧版直接点主按钮）。 */
async function clickNewBusinessObject(): Promise<void> {
  await openNewMenu();
  fireEvent.click(
    await screen.findByRole("menuitem", { name: /新建业务对象/ }),
  );
}

/** 递归收集叶子键（用于双语键集对比）。 */
function leafKeys(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value as Record<string, unknown>).flatMap(([key, child]) =>
    leafKeys(child, prefix ? `${prefix}.${key}` : key),
  );
}

describe("业务对象页 · 界面可用性（《界面可用性与可理解性规范》）", () => {
  beforeEach(async () => {
    useAuthStore.setState({ token: "test-jwt", user: ADMIN_USER });
    listClassesMock.mockReset();
    listClassesMock.mockResolvedValue([supplierClass, freeClass]);
    const { listBusinessObjects } = await import("../api/businessObject");
    vi.mocked(listBusinessObjects).mockReset();
    vi.mocked(listBusinessObjects).mockResolvedValue([BO_ROW]);
  });

  it("说明默认收起；点击「使用帮助」展开原文：这页干什么 / 四步工作流 / 副作用边界", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => expect(screen.getByText("业务对象管理")).toBeInTheDocument());
    // UI-02：长篇说明改为标题右侧「使用帮助」，默认关闭不占首屏
    expect(screen.queryByText("这页是干什么的？")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /使用帮助/ }));
    const content = await screen.findByTestId("ui02-business-object-help-content");
    expect(within(content).getByText("这页是干什么的？")).toBeInTheDocument();
    expect(within(content).getByText(/工作流一共四步/)).toBeInTheDocument();
    expect(within(content).getByText(/副作用边界/)).toBeInTheDocument();
    // 副作用边界必须说清「不碰业务数据」与「和 AI 建模的关系」
    expect(within(content).getByText(/不会改任何业务数据表/)).toBeInTheDocument();
    expect(within(content).getByText(/和「AI 建模」的区别/)).toBeInTheDocument();
  });

  it("表格每一列都带「这一列是什么」的说明图标", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());
    const headers = document.querySelectorAll("thead th");
    // ⚠️ 钉死列数：只断言「> 0」的话，掉列也会全绿。
    // C01：技术视角列表 = 代码 + 名称 + 主域 + 附域 + 状态 + 责任归属 + 图标签 + 描述 + 操作 = 9 列
    expect(headers.length).toBe(9);
    for (const header of headers) {
      expect(
        header.querySelector(".anticon-question-circle"),
        `表头「${header.textContent}」缺少说明图标`,
      ).not.toBeNull();
    }
  });

  it("数据域列显示中文名并保留原始 code（标识符旁注中文解释）", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());
    const row = screen.getByText("供应商").closest("tr") as HTMLElement;
    expect(within(row).getByText("采购域")).toBeInTheDocument();
    expect(within(row).getByText("PROCUREMENT")).toBeInTheDocument();
  });

  it("非 admin 在**卡片视图**下同样看不到写入口（与列表视图同口径）", async () => {
    useAuthStore.setState({
      token: "test-jwt",
      user: { ...ADMIN_USER, roles: ["user"] },
    });
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    fireEvent.click(screen.getByText("卡片"));
    await waitFor(() => expect(screen.getByTestId("ont01-card-item-SUPPLIER")).toBeInTheDocument());
    expect(screen.queryByTestId("ont01-card-edit-SUPPLIER")).toBeNull();
    expect(screen.queryByTestId("ont01-card-delete-SUPPLIER")).toBeNull();
  });

  it("动作按钮悬停给出「做了什么 + 有无不可逆后果」的一句话说明", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => expect(screen.getByText("业务对象管理")).toBeInTheDocument());
    // UI-V07：动作收进「新建」下拉 ⇒ 说明挂在下拉条目上
    const menu = await openNewMenu();
    const item = within(menu).getByRole("menuitem", { name: /新建业务对象/ });
    fireEvent.mouseEnter(within(item).getByText("新建业务对象"));
    const tooltip = await screen.findByRole("tooltip");
    expect(tooltip).toHaveTextContent(/只写登记信息/);
  });

  it("已被别的业务对象占用的本体类**不可选**（避免选了必吃 409）", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await clickNewBusinessObject();
    await waitFor(() => expect(listClassesMock).toHaveBeenCalled());

    const modal = await waitFor(() => modalScope());
    const headerClassItem = within(modal)
      .getByText("头表类")
      .closest(".ant-form-item") as HTMLElement;
    fireEvent.mouseDown(
      headerClassItem.querySelector(".ant-select-selector") as HTMLElement,
    );

    const occupied = await within(document.body).findByText(
      "Supplier（供应商）",
    );
    const option = occupied.closest(".ant-select-item-option") as HTMLElement;
    expect(option.className).toContain("ant-select-item-option-disabled");
    // 占用方要写清楚（用户知道为什么选不了）
    expect(
      within(document.body).getByText(/已被业务对象「SUPPLIER」占用/),
    ).toBeInTheDocument();
  });

  it("代码与已有对象重复时**前置禁用保存**并说明原因", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await clickNewBusinessObject();
    await waitFor(() => expect(listClassesMock).toHaveBeenCalled());

    const modal = await waitFor(() => modalScope());
    fireEvent.change(within(modal).getByLabelText("代码") as HTMLInputElement, {
      target: { value: "SUPPLIER" },
    });
    await waitFor(() => {
      expect(
        within(modal).getByText(/已被另一个业务对象占用/),
      ).toBeInTheDocument();
    });
    expect(within(modal).getByRole("button", { name: /保\s*存/ })).toBeDisabled();
  });

  it("编辑模式不误报阻塞项（回填后的表单可直接保存）", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    const row = screen.getByText("供应商").closest("tr") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: /编\s*辑/ }));
    const modal = await waitFor(() => modalScope());

    // ⚠️ 回填是通过 setFieldsValue 完成的 ⇒ 阻塞项判定必须跟着更新，
    //    否则编辑一个完整对象会被「代码必填」之类的假阻塞挡住。
    await waitFor(() => {
      expect(within(modal).getByRole("button", { name: /保\s*存/ })).not.toBeDisabled();
    });
    expect(within(modal).queryByText(/还不能保存/)).toBeNull();
  });

  it("编辑时清空本体类 ⇒ 载荷显式带 null（否则后端按「保持原值」判定成 422）", async () => {
    const { updateBusinessObject } = await import("../api/businessObject");
    vi.mocked(updateBusinessObject).mockReset();
    vi.mocked(updateBusinessObject).mockResolvedValue(BO_ROW);
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() => expect(screen.getByText("供应商")).toBeInTheDocument());

    const row = screen.getByText("供应商").closest("tr") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: /编\s*辑/ }));
    const modal = await waitFor(() => modalScope());

    // 清空「头表类」（后端 0213 起允许为空 = 对象回到「待完善」）
    const headerClassItem = within(modal)
      .getByText("头表类")
      .closest(".ant-form-item") as HTMLElement;
    const clearIcon = await waitFor(() => {
      const el = headerClassItem.querySelector(".ant-select-clear") as HTMLElement | null;
      if (!el) throw new Error("clear icon not rendered yet");
      return el;
    });
    fireEvent.mouseDown(clearIcon);
    await waitFor(() => {
      expect(within(modal).queryByDisplayValue("Supplier")).toBeNull();
    });

    fireEvent.click(within(modal).getByRole("button", { name: /保\s*存/ }));
    await waitFor(() => expect(updateBusinessObject).toHaveBeenCalled());
    const [, payload] = vi.mocked(updateBusinessObject).mock.calls[0];
    // ⚠️ 必须**显式**是 null：省略字段会被后端 exclude_unset 判成「保持原值」
    //    ⇒ 旧本体类 + 空图标签 ⇒ 每次保存都 422。
    expect(payload.headerClassId).toBeNull();
    expect(payload.graphLabel).toBeNull();
  });

  it("列表加载失败：中文说明 + 下一步 + 保留原始信息（可操作报错）", async () => {
    const { listBusinessObjects } = await import("../api/businessObject");
    vi.mocked(listBusinessObjects).mockRejectedValueOnce(
      new Error("timeout of 30000ms exceeded"),
    );
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() =>
      expect(screen.getByText(/加载业务对象失败/)).toBeInTheDocument(),
    );
    expect(screen.getByText(/请点「重试」重新加载/)).toBeInTheDocument();
    expect(
      screen.getByText(/原始信息：timeout of 30000ms exceeded/),
    ).toBeInTheDocument();
  });

  it("参考清单加载失败：提示可见；点「重试」只补拉失败的那份并清除提示", async () => {
    const { listDataDomains } = await import("../api/dataDomain");
    vi.mocked(listDataDomains).mockReset();
    vi.mocked(listDataDomains).mockRejectedValueOnce(new Error("domains down"));
    vi.mocked(listDataDomains).mockResolvedValue([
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
    ]);
    render(<BusinessObjectPage />, { wrapper });
    await waitFor(() =>
      expect(screen.getByText(/参考清单没加载出来/)).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: /重\s*试/ }));
    await waitFor(() =>
      expect(screen.queryByText(/参考清单没加载出来/)).toBeNull(),
    );
  });

  it("弹窗字段按用户心智分组并标注归属模块（含「留空 = 什么」）", async () => {
    render(<BusinessObjectPage />, { wrapper });
    await clickNewBusinessObject();
    await waitFor(() => expect(listClassesMock).toHaveBeenCalled());

    const modal = await waitFor(() => modalScope());
    // 分组（用户心智：标识 / 归属 / 本体 / 说明）
    expect(within(modal).getByText(/标识 · 这个对象叫什么/)).toBeInTheDocument();
    expect(within(modal).getByText(/归属 · 这个对象归哪块业务/)).toBeInTheDocument();
    expect(within(modal).getByText(/本体 · 这个对象接到本体哪一类/)).toBeInTheDocument();
    expect(within(modal).getByText(/说明 · 补充业务含义/)).toBeInTheDocument();
    // 归属标注 + 留空的含义
    expect(within(modal).getAllByText(/归属：标识/).length).toBeGreaterThan(0);
    expect(within(modal).getAllByText(/归属：归属/).length).toBeGreaterThan(0);
    expect(within(modal).getAllByText(/归属：本体/).length).toBeGreaterThan(0);
    expect(within(modal).getAllByText(/归属：说明/).length).toBeGreaterThan(0);
    expect(within(modal).getAllByText(/留空 = /).length).toBeGreaterThan(0);
  });
});

describe("业务对象页 · 可读标签与可操作报错（纯函数）", () => {
  const t = (key: string, vars?: Record<string, string | number | boolean>) =>
    i18n.t(key, vars ?? {});

  it("数据域：中文名 + 原始 code；未知数据域回退显示原值", () => {
    const known = explainDomain(
      "PROCUREMENT",
      new Map([["PROCUREMENT", "采购域"]]),
      t,
    );
    expect(known.label).toBe("采购域");
    expect(known.raw).toBe("PROCUREMENT");

    const unknown = explainDomain(
      "UNKNOWN_DOM",
      new Map([["PROCUREMENT", "采购域"]]),
      t,
    );
    expect(unknown.label).toContain("UNKNOWN_DOM");
    expect(unknown.label).not.toContain("undefined");
  });

  it("图标签：保留原始类名并旁注中文类别", () => {
    const explained = explainGraphLabel("Supplier", t);
    expect(explained.raw).toBe("Supplier");
    expect(explained.label).toBe("本体类");
    expect(explainGraphLabel(null, t).raw).toBe("");
  });

  it("409 冲突按真实原因给「怎么办」（代码重复 / 本体类占用 / 附域重复 / 被引用）", () => {
    const code = describeBusinessObjectError(
      { status: 409, message: "业务对象代码「X」已存在" },
      t,
    );
    expect(code.summary).toContain("已存在");
    expect(code.hint).toContain("换一个代码");

    const header = describeBusinessObjectError(
      { status: 409, message: "本体类 id=11 已被业务对象「SUPPLIER」占用" },
      t,
    );
    expect(header.summary).toContain("占用");
    expect(header.hint).toContain("一个本体类只能挂一个业务对象");

    const domain = describeBusinessObjectError(
      { status: 409, message: "业务对象「X」的附域「D」与主域重复" },
      t,
    );
    expect(domain.summary).toContain("重复");
    expect(domain.hint).toContain("去掉");

    const inUse = describeBusinessObjectError(
      { status: 409, message: "业务对象「X」正被以下表引用，无法删除" },
      t,
    );
    expect(inUse.summary).toContain("引用");
    expect(inUse.hint).toContain("先解除这些引用");
  });

  it("403 / 404 / 422 / 网络异常各有中文说明与下一步", () => {
    const denied = describeBusinessObjectError({ status: 403, message: "无权" }, t);
    expect(denied.summary).toContain("权限");
    expect(denied.hint).toContain("管理员");

    const missing = describeBusinessObjectError({ status: 404, message: "不存在" }, t);
    expect(missing.summary).toContain("不存在");
    expect(missing.hint).toContain("刷新");

    const invalid = describeBusinessObjectError({ status: 422, message: "字段错" }, t);
    expect(invalid.summary).toContain("校验");
    expect(invalid.hint).toContain("填写的内容");

    const network = describeBusinessObjectError({ status: 0, message: "" }, t);
    expect(network.summary).toContain("连上服务器");
    expect(network.hint).toContain("重试");
  });

  it("原始错误信息一律保留（便于反查），且不出现 undefined", () => {
    const info = describeBusinessObjectError(
      { status: 409, message: "原始文案 XYZ" },
      t,
    );
    expect(info.raw).toBe("原始文案 XYZ");
    expect(info.summary).not.toContain("undefined");
    expect(info.hint).not.toContain("undefined");
  });
});

describe("业务对象页 · i18n 双语键集一致", () => {
  it("zh-CN 与 en-US 的 businessObject.* 叶子键集合完全一致", () => {
    const zh = leafKeys(zhCN.businessObject).sort();
    const en = leafKeys(enUS.businessObject).sort();
    expect(zh).toEqual(en);
    expect(zh.length).toBeGreaterThan(60);
  });

  it("关键文案不是裸英文（中文面向非专家）", () => {
    expect(zhCN.businessObject.intro.title).toBe("这页是干什么的？");
    expect(zhCN.businessObject.filters.bound).toBe("已绑本体类");
    expect(zhCN.businessObject.filters.unbound).toContain("待完善");
    expect(zhCN.businessObject.actionHint.delete).toContain("不可撤销");
    expect(zhCN.businessObject.errors.inUseHint).toContain("先解除这些引用");
  });
});
