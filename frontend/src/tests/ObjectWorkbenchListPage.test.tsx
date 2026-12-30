import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import ObjectWorkbenchListPage from "../pages/object-workbench/ObjectWorkbenchListPage";
import { useAuthStore } from "../stores/authStore";

const api = vi.hoisted(() => ({ listBusinessObjects: vi.fn() }));
vi.mock("../api/businessObject", () => api);

function renderPage() {
  return render(
    <ConfigProvider locale={zhCN}>
      <MemoryRouter initialEntries={["/object-workbench"]}>
        <ObjectWorkbenchListPage />
      </MemoryRouter>
    </ConfigProvider>,
  );
}

/** admin 身份（建模入口按 admin 闸门收口 ⇒ 需要 admin 才可见）。 */
const ADMIN_USER = {
  id: 1,
  username: "admin-a",
  displayName: "A",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

/** 只读身份（角色不含 admin）。 */
const READONLY_USER = { ...ADMIN_USER, id: 9, username: "readonly-a", roles: ["user"] };

describe("对象工作台落地页", () => {
  beforeEach(() => {
    useAuthStore.setState({
      token: "tok-admin",
      user: ADMIN_USER,
      mustChangePassword: false,
    });
    api.listBusinessObjects.mockReset();
    api.listBusinessObjects.mockResolvedValue([
      {
        code: "AR",
        name: "到货单",
        headerClassId: 6,
        primaryDomainId: "PROCUREMENT",
        attachedDomainIds: [],
        graphLabel: "DWD_ARRIVAL_ORDER_DTL",
        description: "供应商的到货信息",
        createdTime: "2026-12-01T00:00:00Z",
        updatedTime: "2026-12-01T00:00:00Z",
      },
      {
        code: "GR",
        name: "收货",
        headerClassId: 6,
        primaryDomainId: "PROCUREMENT",
        attachedDomainIds: [],
        graphLabel: null,
        description: null,
        createdTime: "2026-12-01T00:00:00Z",
        updatedTime: "2026-12-01T00:00:00Z",
      },
    ]);
  });

  it("列出业务对象并给出进入工作台的入口", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("到货单")).toBeInTheDocument());
    expect(screen.getByText("收货")).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: /进入工作台/ });
    expect(links.length).toBe(2);
    expect(links[0]).toHaveAttribute("href", "/business-objects/AR");
  });

  it("按名称/代码搜索过滤", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("到货单")).toBeInTheDocument());
    await user.type(screen.getByPlaceholderText(/搜索/), "GR");
    await waitFor(() => expect(screen.queryByText("到货单")).toBeNull());
    expect(screen.getByText("收货")).toBeInTheDocument();
  });

  it("未绑类对象显示待完善标记", async () => {
    api.listBusinessObjects.mockResolvedValue([
      {
        code: "NCR",
        name: "质量异常",
        headerClassId: null,
        primaryDomainId: "QUALITY",
        attachedDomainIds: [],
        graphLabel: null,
        description: null,
        createdTime: "2026-12-01T00:00:00Z",
        updatedTime: "2026-12-01T00:00:00Z",
      },
    ]);
    renderPage();
    await waitFor(() => expect(screen.getByText("质量异常")).toBeInTheDocument());
    expect(screen.getByText("待完善（未绑定主类）")).toBeInTheDocument();
  });

  it("提供「新建对象并建模」入口（从零开始的路径）", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("到货单")).toBeInTheDocument());
    const entry = screen.getByRole("button", { name: /新建对象并建模/ });
    expect(entry).toBeInTheDocument();
    await user.click(entry);
    // 建模向导（自己会建类 + 属性 + 对象）：出现向导弹窗即可
    await waitFor(() => expect(document.querySelector(".ant-modal")).toBeTruthy());
  });

  it("只读身份看不到「新建对象并建模」入口（写面按 admin 闸门收口）", async () => {
    useAuthStore.setState({
      token: "tok-readonly",
      user: READONLY_USER,
      mustChangePassword: false,
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("到货单")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /新建对象并建模/ })).toBeNull();
    // 向导本体也不挂载（防御：只读身份无法打开建模向导）
    expect(document.querySelector(".ant-modal")).toBeNull();
  });

  it("UI-02：帮助默认收起；用途收进帮助，副作用边界仍可见；开关不重置搜索、不重复请求", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("到货单")).toBeInTheDocument());
    expect(api.listBusinessObjects).toHaveBeenCalledTimes(1);
    // 长篇用途说明默认收起；执行后果仍留在页面
    expect(screen.queryByText("对象工作台入口")).toBeNull();
    expect(screen.getByText(/副作用边界：这一页本身只读/)).toBeInTheDocument();

    const search = screen.getByPlaceholderText(/搜索/);
    await user.type(search, "AR");
    await waitFor(() => expect(screen.queryByText("收货")).toBeNull());

    await user.click(screen.getByTestId("ui02-workbench-list-help-trigger"));
    const help = await screen.findByTestId("ui02-workbench-list-help-content");
    expect(within(help).getByText("对象工作台入口")).toBeInTheDocument();
    expect(
      within(help).getByText(/这一页列出你能看到的全部业务对象/),
    ).toBeInTheDocument();

    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(document.querySelector(".ant-drawer.ant-drawer-open")).toBeNull(),
    );
    expect(search).toHaveValue("AR");
    expect(api.listBusinessObjects).toHaveBeenCalledTimes(1);
  });

  it("加载失败给出可读提示", async () => {
    api.listBusinessObjects.mockRejectedValue(new Error("boom"));
    renderPage();
    await waitFor(() =>
      expect(screen.getByText(/加载对象工作台失败|失败/)).toBeInTheDocument(),
    );
  });

  it("D02 身份切换：清空旧列表并丢弃迟到响应", async () => {
    let resolveFirst: ((rows: unknown[]) => void) | undefined;
    const first = new Promise<unknown[]>((resolve) => {
      resolveFirst = resolve;
    });
    api.listBusinessObjects.mockImplementationOnce(() => first);
    api.listBusinessObjects.mockResolvedValueOnce([
      {
        code: "PO",
        name: "采购订单",
        headerClassId: 1,
        primaryDomainId: "PROCUREMENT",
        attachedDomainIds: [],
        graphLabel: null,
        description: null,
        createdTime: "2026-12-01T00:00:00Z",
        updatedTime: "2026-12-01T00:00:00Z",
      },
    ]);
    useAuthStore.setState({
      token: "tok-a",
      user: {
        id: 1,
        username: "demo-a",
        displayName: "A",
        email: null,
        enabled: true,
        mustChangePassword: false,
        roles: ["user"],
        organizations: [],
        tenantId: "default",
        lastLoginAt: null,
      },
      mustChangePassword: false,
    });
    renderPage();
    await act(async () => {
      useAuthStore.setState({
        token: "tok-b",
        user: {
          id: 2,
          username: "demo-b",
          displayName: "B",
          email: null,
          enabled: true,
          mustChangePassword: false,
          roles: ["user"],
          organizations: [],
          tenantId: "default",
          lastLoginAt: null,
        },
      });
    });
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());

    await act(async () => {
      resolveFirst?.([
        {
          code: "SUPPLIER",
          name: "供应商",
          headerClassId: 2,
          primaryDomainId: "PROCUREMENT",
          attachedDomainIds: [],
          graphLabel: null,
          description: null,
          createdTime: "2026-12-01T00:00:00Z",
          updatedTime: "2026-12-01T00:00:00Z",
        },
      ]);
      await Promise.resolve();
    });
    expect(screen.getByText("采购订单")).toBeInTheDocument();
    expect(screen.queryByText("供应商")).toBeNull();
  });
});

afterEach(() => {
  useAuthStore.setState({ token: null, user: null, mustChangePassword: false });
});
