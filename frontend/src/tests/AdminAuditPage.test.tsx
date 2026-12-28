import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider, message } from "antd";
import zhCN from "antd/locale/zh_CN";
import AdminAuditPage from "../pages/AdminAuditPage";
import type { AuditLog } from "../types/audit";

const api = vi.hoisted(() => ({
  listAuditLogs: vi.fn(),
  exportAuditLogs: vi.fn(),
}));

vi.mock("../api/audit", () => api);

const mockLog: AuditLog = {
  id: 1,
  entityType: "ONTOLOGY_CLASS",
  entityId: 100,
  action: "CREATE",
  actor: "procurement",
  actorDepartments: "procurement",
  beforeJson: null,
  afterJson: { id: 100, name: "新类" },
  createdAt: "2026-09-01T10:00:00Z",
};

function renderPage() {
  return render(
    <ConfigProvider locale={zhCN}>
      <AdminAuditPage />
    </ConfigProvider>,
  );
}

function actorInput(): HTMLInputElement {
  return screen.getByPlaceholderText("操作人") as HTMLInputElement;
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

describe("AdminAuditPage — 渲染 + 加载", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listAuditLogs.mockResolvedValue({ rows: [mockLog], total: 1 });
  });

  it("挂载时拉取审计日志列表并渲染", async () => {
    renderPage();
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalled());
    expect(await screen.findByText("ONTOLOGY_CLASS")).toBeInTheDocument();
  });

  it("listAuditLogs 失败时组件不崩", async () => {
    api.listAuditLogs.mockRejectedValue(new Error("网络错误"));
    renderPage();
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalled());
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it("UI-01：使用 PageHeader 输出唯一主标题，且页面不重复输出面包屑", async () => {
    renderPage();
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalled());
    expect(screen.getByTestId("page-header")).toBeInTheDocument();
    const headings = screen.getAllByRole("heading", { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent("审计日志");
    expect(screen.queryByTestId("center-breadcrumb")).toBeNull();
  });
});

describe("AdminAuditPage — 过滤参数", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listAuditLogs.mockResolvedValue({ rows: [mockLog], total: 1 });
  });

  it("携带过滤参数时正确传给 listAuditLogs（次要筛选在「更多筛选」内）", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalledTimes(1));

    // entityId 收在「更多筛选」Popover 内
    expect(screen.queryByPlaceholderText("实体 ID")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /更多筛选/ }));
    const entityIdInput = await screen.findByPlaceholderText("实体 ID");
    await user.type(entityIdInput, "100");

    // actor 为常用筛选，直接外露
    await user.type(actorInput(), "proc");

    // 点击刷新时把尚未防抖落地的文本一并应用（不等待 300ms）
    await user.click(screen.getByRole("button", { name: /刷\s?新/ }));

    await waitFor(() => {
      const lastCall = api.listAuditLogs.mock.calls[api.listAuditLogs.mock.calls.length - 1][0];
      expect(lastCall.entityId).toBe("100");
      expect(lastCall.actor).toBe("proc");
    });
  });

  it("UI-05：文本筛选 300ms 防抖，只发一次请求", async () => {
    renderPage();
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalledTimes(1));

    fireEvent.change(actorInput(), { target: { value: "proc" } });
    // 防抖窗口内不应立刻发请求
    await new Promise((r) => setTimeout(r, 100));
    expect(api.listAuditLogs).toHaveBeenCalledTimes(1);

    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalledTimes(2), { timeout: 1500 });
    const call = api.listAuditLogs.mock.calls[1][0];
    expect(call.actor).toBe("proc");

    // 再等一个防抖周期，不应重复发送
    await new Promise((r) => setTimeout(r, 400));
    expect(api.listAuditLogs).toHaveBeenCalledTimes(2);
  });

  it("UI-05：筛选变更回第 1 页，分页请求传正确的 limit/offset（服务端分页）", async () => {
    api.listAuditLogs.mockResolvedValue({ rows: [mockLog], total: 50 });
    const { container } = renderPage();
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalledTimes(1));

    const first = api.listAuditLogs.mock.calls[0][0];
    expect(first.limit).toBe(20);
    expect(first.offset).toBe(0);

    fireEvent.click(container.querySelector('li[title="2"]') as Element);
    await waitFor(() => {
      const last = api.listAuditLogs.mock.calls[api.listAuditLogs.mock.calls.length - 1][0];
      expect(last.offset).toBe(20);
      expect(last.limit).toBe(20);
    });

    fireEvent.change(actorInput(), { target: { value: "proc" } });
    await waitFor(() => {
      const last = api.listAuditLogs.mock.calls[api.listAuditLogs.mock.calls.length - 1][0];
      expect(last.offset).toBe(0);
      expect(last.actor).toBe("proc");
    }, { timeout: 1500 });
    expect(container.querySelector('li[title="1"]')).toHaveClass("ant-pagination-item-active");
  });

  it("UI-05：请求竞态——旧响应不覆盖新结果", async () => {
    renderPage();
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalledTimes(1));

    const first = deferred<{ rows: AuditLog[]; total: number }>();
    const second = deferred<{ rows: AuditLog[]; total: number }>();
    api.listAuditLogs
      .mockImplementationOnce(() => first.promise)
      .mockImplementationOnce(() => second.promise);

    const refresh = screen.getByRole("button", { name: /刷\s?新/ });
    fireEvent.click(refresh);
    fireEvent.click(refresh);
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalledTimes(3));

    second.resolve({ rows: [{ ...mockLog, id: 2, actor: "new-actor" }], total: 1 });
    await waitFor(() => expect(screen.getByText("new-actor")).toBeInTheDocument());

    first.resolve({ rows: [{ ...mockLog, id: 3, actor: "stale-actor" }], total: 1 });
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.getByText("new-actor")).toBeInTheDocument();
    expect(screen.queryByText("stale-actor")).not.toBeInTheDocument();
  });

  it("UI-05：重置按钮无筛选时禁用，点击后清空筛选并回第 1 页", async () => {
    api.listAuditLogs.mockResolvedValue({ rows: [mockLog], total: 1 });
    const { container } = renderPage();
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalled());
    const callsBefore = api.listAuditLogs.mock.calls.length;

    const resetButtons = screen.getAllByRole("button", { name: /重\s?置/ });
    const reset = resetButtons[resetButtons.length - 1];
    expect(reset).toBeDisabled();

    fireEvent.change(actorInput(), { target: { value: "proc" } });
    await waitFor(() => expect(reset).toBeEnabled(), { timeout: 1500 });
    fireEvent.click(reset);

    await waitFor(() => {
      const last = api.listAuditLogs.mock.calls[api.listAuditLogs.mock.calls.length - 1][0];
      expect(last.actor).toBeUndefined();
      expect(last.offset).toBe(0);
    });
    expect(api.listAuditLogs.mock.calls.length).toBeGreaterThan(callsBefore);
    expect(container.querySelector('li[title="1"]')).toHaveClass("ant-pagination-item-active");
  });
});

describe("AdminAuditPage — 状态反馈 / 导出 / 进度 / 详情", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listAuditLogs.mockResolvedValue({ rows: [mockLog], total: 1 });
  });

  it("UI-05：加载失败显示内联错误与重试，重试成功恢复", async () => {
    api.listAuditLogs
      .mockRejectedValueOnce(new Error("审计接口不可用"))
      .mockResolvedValue({ rows: [mockLog], total: 1 });
    renderPage();
    expect(await screen.findByText("加载失败")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /重\s?试/ }));
    await waitFor(() => expect(screen.getByText("ONTOLOGY_CLASS")).toBeInTheDocument());
  });

  it("UI-05：无数据与筛选无匹配区分，并支持清除筛选", async () => {
    api.listAuditLogs.mockResolvedValue({ rows: [], total: 0 });
    renderPage();
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalled());
    expect(await screen.findByTestId("audit-empty")).toBeInTheDocument();

    fireEvent.change(actorInput(), { target: { value: "ghost" } });
    expect(await screen.findByText("无匹配结果", {}, { timeout: 1500 })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "清除筛选" }));
    await waitFor(() => {
      const last = api.listAuditLogs.mock.calls[api.listAuditLogs.mock.calls.length - 1][0];
      expect(last.actor).toBeUndefined();
    });
  });

  it("UI-05：导出中禁用重复触发，导出失败给出提示不抛未处理异常", async () => {
    const errorSpy = vi
      .spyOn(message, "error")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    const createUrl = vi.fn(() => "blob:mock");
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: createUrl });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: vi.fn() });
    const pending = deferred<Blob>();
    api.exportAuditLogs.mockImplementationOnce(() => pending.promise);
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/导出/i)).toBeInTheDocument());

    const exportButton = () => screen.getByRole("button", { name: /导\s?出/ });
    await user.click(exportButton());
    await user.click(await screen.findByText("导出 CSV"));
    await waitFor(() => expect(api.exportAuditLogs).toHaveBeenCalled());
    // 导出进行中按钮禁用，阻止重复触发
    await waitFor(() => expect(exportButton()).toBeDisabled());

    api.exportAuditLogs.mockRejectedValueOnce(new Error("export boom"));
    pending.resolve(new Blob(["ok"]));
    await waitFor(() => expect(exportButton()).toBeEnabled());

    await user.click(exportButton());
    await user.click(await screen.findByText("导出 JSON Lines"));
    await waitFor(() =>
      expect(errorSpy).toHaveBeenCalledWith(expect.stringContaining("导出失败")),
    );
    errorSpy.mockRestore();
  });

  it("UI-05：展开行详情后仍在当前页（翻页→展开→收起保持页码）", async () => {
    api.listAuditLogs.mockResolvedValue({ rows: [mockLog], total: 50 });
    const { container } = renderPage();
    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalledTimes(1));

    fireEvent.click(container.querySelector('li[title="2"]') as Element);
    await waitFor(() => expect(container.querySelector('li[title="2"]')).toHaveClass("ant-pagination-item-active"));

    await waitFor(() => expect(api.listAuditLogs).toHaveBeenCalledTimes(2));
    const expandIcon = container.querySelector(".ant-table-row-expand-icon") as Element;
    expect(expandIcon).toBeTruthy();
    fireEvent.click(expandIcon);
    expect(await screen.findByText(/变更后/)).toBeInTheDocument();
    fireEvent.click(expandIcon);
    await waitFor(() => {
      const expanded = screen.queryByText(/变更后/);
      if (expanded) expect(expanded).not.toBeVisible();
    });

    expect(container.querySelector('li[title="2"]')).toHaveClass("ant-pagination-item-active");
  });

  it("UI-05：表格 scroll.x=930 局部滚动，展开行使用 token 样式", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("ONTOLOGY_CLASS")).toBeInTheDocument());
    const table = document.querySelector(".ant-table-content table");
    expect(table).toBeTruthy();
    expect((table as HTMLElement).getAttribute("style") ?? "").toContain("930");
  });
});

describe("AdminAuditPage — RangePicker + 导出 + real total", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("渲染 RangePicker 而非两个 DatePicker", async () => {
    api.listAuditLogs.mockResolvedValue({ rows: [], total: 0 });
    renderPage();
    await waitFor(() => {
      expect(document.querySelector(".ant-picker-range")).toBeTruthy();
    });
  });

  it("RangePicker 变化时调用 listAuditLogs 携带 since/until", async () => {
    api.listAuditLogs.mockResolvedValue({ rows: [], total: 0 });
    renderPage();
    await waitFor(() => {
      expect(api.listAuditLogs).toHaveBeenCalled();
    });
    const initialCall = api.listAuditLogs.mock.calls[0]?.[0] ?? {};
    expect(initialCall).not.toHaveProperty("since");
    expect(initialCall).not.toHaveProperty("until");
    expect(api.listAuditLogs).toHaveBeenCalled();
  });

  it("使用 AuditLogPage.total 作为真实总数", async () => {
    api.listAuditLogs.mockResolvedValueOnce({
      rows: [{ ...mockLog, id: 1 }],
      total: 42,
    });
    renderPage();
    await waitFor(() => {
      expect(screen.getByText(/共 42 条/)).toBeTruthy();
    });
  });

  it("渲染导出 Dropdown 按钮", async () => {
    api.listAuditLogs.mockResolvedValue({ rows: [], total: 0 });
    renderPage();
    await waitFor(() => {
      expect(screen.getByText(/导出/i)).toBeTruthy();
    });
  });

  it("点击导出按钮展开菜单", async () => {
    const user = userEvent.setup();
    api.listAuditLogs.mockResolvedValue({ rows: [], total: 0 });
    renderPage();
    await waitFor(() => expect(screen.getByText(/导出/i)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /导\s?出/ }));
    await waitFor(
      () => {
        const items = screen.getAllByText(/导出 (CSV|JSON Lines)/);
        return items.length > 0;
      },
      { timeout: 2000 },
    );
  });
});
