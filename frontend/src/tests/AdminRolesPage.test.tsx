import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider, message } from "antd";
import zhCN from "antd/locale/zh_CN";
import AdminRolesPage from "../pages/AdminRolesPage";
import type { RoleRow } from "../types/rbac";
import type { MenuRow } from "../types/menuConfig";

const rolesApi = vi.hoisted(() => ({
  listRoles: vi.fn(),
  createRole: vi.fn(),
  updateRole: vi.fn(),
  deleteRole: vi.fn(),
  setRolePermissions: vi.fn(),
  getRolePermissions: vi.fn(),
}));
vi.mock("../api/roles", () => rolesApi);

const menuApi = vi.hoisted(() => ({
  listMenuRows: vi.fn(),
  listMenuTree: vi.fn(),
  createMenu: vi.fn(),
  updateMenu: vi.fn(),
  deleteMenu: vi.fn(),
}));
vi.mock("../api/menuConfig", () => menuApi);

function makeRole(id: number, overrides: Partial<RoleRow> = {}): RoleRow {
  return {
    id,
    code: `role_${id}`,
    name: `角色 ${id}`,
    description: `desc ${id}`,
    isBuiltin: id === 1,
    createdTime: "2026-01-01T00:00:00Z",
    updatedTime: null,
    ...overrides,
  };
}

const MENU_ROWS: MenuRow[] = [
  {
    id: 1, code: "center.c1", path: null, parentId: null, parentCode: null,
    labelKey: "中心一", iconCode: null, sortOrder: 1, permissionCode: null,
    visible: true, hasChildren: true,
  },
  {
    id: 2, code: "item.p1", path: "/p1", parentId: 1, parentCode: "center.c1",
    labelKey: "页面一", iconCode: null, sortOrder: 10, permissionCode: null,
    visible: true, hasChildren: false,
  },
  {
    id: 3, code: "item.p2", path: "/p2", parentId: 1, parentCode: "center.c1",
    labelKey: "页面二", iconCode: null, sortOrder: 20, permissionCode: null,
    visible: true, hasChildren: false,
  },
  {
    id: 4, code: "item.hidden", path: "/hidden", parentId: 1, parentCode: "center.c1",
    labelKey: "隐藏页面", iconCode: null, sortOrder: 30, permissionCode: null,
    visible: false, hasChildren: false,
  },
];

function renderPage() {
  return render(
    <ConfigProvider locale={zhCN}>
      <AdminRolesPage />
    </ConfigProvider>,
  );
}

describe("AdminRolesPage — UI-05 样板", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    rolesApi.listRoles.mockResolvedValue([
      makeRole(1, { code: "admin", name: "管理员", description: "内置超管" }),
      makeRole(2, { code: "viewer", name: "只读用户", description: "只能看" }),
    ]);
    rolesApi.getRolePermissions.mockResolvedValue({ menuCodes: ["item.p1", "item.hidden"] });
    rolesApi.setRolePermissions.mockResolvedValue(undefined);
    menuApi.listMenuRows.mockResolvedValue(MENU_ROWS);
  });

  it("使用 PageHeader 输出唯一主标题和操作区，根节点不再自加 padding", async () => {
    const { container } = renderPage();
    await waitFor(() => expect(screen.getByText("管理员")).toBeInTheDocument());
    expect(screen.getByTestId("page-header")).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("角色管理");
    const root = container.firstElementChild as HTMLElement;
    expect(root.style.padding).toBe("");
    expect(screen.getByRole("button", { name: /刷\s?新/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /新建角色/ })).toBeInTheDocument();
  });

  it("关键词与角色类型筛选（靠左）生效，重置清空并回第 1 页", async () => {
    const user = userEvent.setup();
    const { container } = renderPage();
    await waitFor(() => expect(screen.getByText("管理员")).toBeInTheDocument());

    const reset = screen.getByRole("button", { name: /重\s?置/ });
    expect(reset).toBeDisabled();

    await user.type(screen.getByPlaceholderText("搜索角色代码 / 名称 / 描述"), "viewer");
    await waitFor(() => expect(screen.queryByText("管理员")).not.toBeInTheDocument());
    expect(screen.getByText("只读用户")).toBeInTheDocument();
    expect(reset).toBeEnabled();

    // 类型筛选：内置
    const typeSelect = screen.getByTestId("roles-type-filter");
    fireEvent.mouseDown(typeSelect.querySelector(".ant-select-selector") as Element);
    fireEvent.click(await screen.findByText("自定义", { selector: ".ant-select-item-option-content" }));
    await waitFor(() => expect(screen.getByText("只读用户")).toBeInTheDocument());

    await user.click(reset);
    await waitFor(() => expect(screen.getByText("管理员")).toBeInTheDocument());
    expect(reset).toBeDisabled();
    expect(container.querySelector('li[title="1"]')).toBeTruthy();
  });

  it("筛选无匹配显示「无匹配结果」+ 清除筛选；空数据区分", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("管理员")).toBeInTheDocument());

    await user.type(screen.getByPlaceholderText("搜索角色代码 / 名称 / 描述"), "zzzz");
    expect(await screen.findByText("无匹配结果")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "清除筛选" }));
    await waitFor(() => expect(screen.getByText("管理员")).toBeInTheDocument());
  });

  it("列表加载失败显示内联错误与重试", async () => {
    rolesApi.listRoles
      .mockRejectedValueOnce(new Error("角色接口不可用"))
      .mockResolvedValue([makeRole(2)]);
    renderPage();
    expect(await screen.findByText("加载失败")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /重\s?试/ }));
    await waitFor(() => expect(screen.getByText("角色 2")).toBeInTheDocument());
  });

  it("接入 useTablePagination 替换硬编码 20：共 25 条、翻页、表宽局部滚动", async () => {
    rolesApi.listRoles.mockResolvedValue(Array.from({ length: 25 }, (_, i) => makeRole(i + 1)));
    const { container } = renderPage();
    await waitFor(() => expect(screen.getByText("角色 1")).toBeInTheDocument());

    expect(screen.getByText("共 25 条")).toBeInTheDocument();
    expect(container.querySelector(".ant-pagination-options")).toBeTruthy();
    expect(container.querySelector(".ant-pagination-options-quick-jumper")).toBeTruthy();
    const table = container.querySelector(".ant-table-content table");
    expect((table as HTMLElement).getAttribute("style") ?? "").toContain("1090");

    fireEvent.click(container.querySelector('li[title="2"]') as Element);
    await waitFor(() => expect(screen.getByText("角色 25")).toBeInTheDocument());
  });

  it("权限弹窗标题与对象一致（授权/查看），并保留隐藏授权提示", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("管理员")).toBeInTheDocument());

    const grantButtons = screen.getAllByRole("button", { name: /授\s?权/ });
    await user.click(grantButtons[0]);
    expect(await screen.findByText(/菜单授权[:：]\s*管理员/)).toBeInTheDocument();
    expect(await screen.findByText(/隐藏菜单项/)).toBeInTheDocument();
    expect(await screen.findByText("已保留 1 项隐藏授权")).toBeInTheDocument();

    // 关闭（无改动直接关闭）
    await user.click(screen.getByRole("button", { name: /取\s?消/ }));
    await waitFor(() => expect(screen.queryByText(/菜单授权[:：]\s*管理员/)).not.toBeInTheDocument());

    const viewButtons = screen.getAllByRole("button", { name: /查看权限/ });
    await user.click(viewButtons[0]);
    expect(await screen.findByText(/查看权限[:：]\s*管理员/)).toBeInTheDocument();
  });

  it("保存授权失败时保持弹窗打开并提示错误", async () => {
    const errorSpy = vi
      .spyOn(message, "error")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    rolesApi.setRolePermissions.mockRejectedValueOnce(new Error("权限不足"));
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("管理员")).toBeInTheDocument());

    await user.click(screen.getAllByRole("button", { name: /授\s?权/ })[0]);
    expect(await screen.findByText(/菜单授权[:：]\s*管理员/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /保\s?存/ }));

    await waitFor(() => expect(errorSpy).toHaveBeenCalledWith(expect.stringContaining("权限不足")));
    expect(screen.getByText(/菜单授权[:：]\s*管理员/)).toBeInTheDocument();
    errorSpy.mockRestore();
  });
});
