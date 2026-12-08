/** 数据源「可见角色」配置（批 6 T9）。
 *
 * 覆盖：列表「全员可见」/ 角色标记；表单选择角色后随 update 提交；
 * 不选 ⇒ 提交 null（后端存 NULL = 全员可见）。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";

import DatasourcePage from "../pages/DatasourcePage";
import type { DataSource } from "../types/datasource";

const { mockDataSource } = vi.hoisted(() => ({
  mockDataSource: {
    id: 1,
    name: "ZJTH-Oracle",
    type: "oracle",
    host: "192.168.205.70",
    port: 1521,
    databaseName: "X3V71ORA",
    username: "ZJTH",
    description: "Sage X3 Oracle",
    isActive: true,
    isDefault: true,
    oracleVersion: "11g",
    visibleRoles: null,
    createdBy: "system",
    createdTime: "2026-08-12T00:00:00Z",
    updatedTime: "2026-08-12T00:00:00Z",
  } as DataSource,
}));

const datasourceApi = vi.hoisted(() => ({
  listDataSources: vi.fn(),
  createDataSource: vi.fn(),
  updateDataSource: vi.fn(),
  deleteDataSource: vi.fn(),
  testDataSource: vi.fn(),
  startIntrospectJob: vi.fn(),
  getIntrospectJob: vi.fn(),
}));

const rolesApi = vi.hoisted(() => ({ listRoles: vi.fn() }));

vi.mock("../api/datasource", () => datasourceApi);
vi.mock("../api/roles", () => rolesApi);

function renderPage() {
  return render(
    <ConfigProvider locale={zhCN}>
      <MemoryRouter initialEntries={["/datasource"]}>
        <Routes>
          <Route path="/datasource" element={<DatasourcePage />} />
        </Routes>
      </MemoryRouter>
    </ConfigProvider>,
  );
}

async function openEditModal(): Promise<void> {
  const user = userEvent.setup();
  await waitFor(() =>
    expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument(),
  );
  await user.click(screen.getByRole("button", { name: /更\s?多/ }));
  await user.click(await screen.findByRole("menuitem", { name: /编\s?辑/ }));
}

describe("DatasourcePage 可见角色", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    datasourceApi.listDataSources.mockResolvedValue([mockDataSource]);
    datasourceApi.updateDataSource.mockResolvedValue({ ...mockDataSource });
    rolesApi.listRoles.mockResolvedValue([
      {
        id: 1,
        code: "admin",
        name: "管理员",
        description: null,
        isBuiltin: true,
        createdTime: "2026-01-01T00:00:00Z",
        updatedTime: null,
      },
      {
        id: 2,
        code: "buyer",
        name: "采购员",
        description: null,
        isBuiltin: false,
        createdTime: "2026-01-01T00:00:00Z",
        updatedTime: null,
      },
    ]);
  });

  it("visibleRoles 为空 ⇒ 列表显示「全员可见」", async () => {
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument(),
    );
    expect(screen.getByText("全员可见")).toBeInTheDocument();
  });

  it("编辑时选择一个角色 ⇒ update 提交 visibleRoles 数组", async () => {
    renderPage();
    await openEditModal();

    const rolesSelect = await screen.findByRole("combobox", {
      name: /可见角色/,
    });
    await userEvent.click(rolesSelect);
    await userEvent.click(await screen.findByText("管理员 (admin)"));
    await userEvent.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => {
      expect(datasourceApi.updateDataSource).toHaveBeenCalledTimes(1);
    });
    const payload = datasourceApi.updateDataSource.mock.calls[0][1];
    expect(payload.visibleRoles).toEqual(["admin"]);
  });

  it("不选角色 ⇒ update 提交 visibleRoles: null（后端存 NULL = 全员可见）", async () => {
    renderPage();
    await openEditModal();

    await userEvent.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => {
      expect(datasourceApi.updateDataSource).toHaveBeenCalledTimes(1);
    });
    const payload = datasourceApi.updateDataSource.mock.calls[0][1];
    expect(payload.visibleRoles).toBeNull();
  });
});
