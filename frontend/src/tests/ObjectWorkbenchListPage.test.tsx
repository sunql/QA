import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import ObjectWorkbenchListPage from "../pages/object-workbench/ObjectWorkbenchListPage";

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

describe("对象工作台落地页", () => {
  beforeEach(() => {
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

  it("加载失败给出可读提示", async () => {
    api.listBusinessObjects.mockRejectedValue(new Error("boom"));
    renderPage();
    await waitFor(() =>
      expect(screen.getByText(/加载对象工作台失败|失败/)).toBeInTheDocument(),
    );
  });
});
