import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { ConfigProvider, message } from "antd";
import zhCN from "antd/locale/zh_CN";
import DatasourcePage from "../pages/DatasourcePage";
import { hasUnsavedChanges, resetUnsavedChangesGuard } from "../navigation/unsavedChangesGuard";
import type { DataSource } from "../types/datasource";

// vi.mock 工厂会被提升到顶部，用 vi.hoisted 保证 mockDataSource 先初始化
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
    createdBy: "system",
    createdTime: "2026-08-12T00:00:00Z",
    updatedTime: "2026-08-12T00:00:00Z",
  } as DataSource,
}));

const api = vi.hoisted(() => ({
  listDataSources: vi.fn(),
  createDataSource: vi.fn(),
  updateDataSource: vi.fn(),
  deleteDataSource: vi.fn(),
  testDataSource: vi.fn(),
  introspectDatasource: vi.fn(),
  startIntrospectJob: vi.fn(),
  getIntrospectJob: vi.fn(),
  getDatasourceLayers: vi.fn(),
}));

vi.mock("../api/datasource", () => api);

// 表单内「可见角色」子组件会拉角色列表；本文件不测该字段，返回空避免真实网络。
const rolesApi = vi.hoisted(() => ({ listRoles: vi.fn() }));
vi.mock("../api/roles", () => rolesApi);

// 与 DatasourcePage 的 POLL_INTERVAL_MS 对齐：等 2 个轮询周期（1.5s × 2）再加余量。
const TWO_POLL_CYCLES_MS = 3_500;

function renderPage() {
  return render(
    <ConfigProvider locale={zhCN}>
      <MemoryRouter initialEntries={["/datasource"]}>
        <Routes>
          <Route path="/datasource" element={<DatasourcePage />} />
        </Routes>
      </MemoryRouter>
    </ConfigProvider>
  );
}

describe("DatasourcePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetUnsavedChangesGuard();
    api.listDataSources.mockResolvedValue([mockDataSource]);
    rolesApi.listRoles.mockResolvedValue([]);
    api.startIntrospectJob.mockReset();
    api.getIntrospectJob.mockReset();
  });

  it("渲染标题与表格，并加载数据源列表", async () => {
    renderPage();

    expect(screen.getByText("数据源管理")).toBeInTheDocument();
    expect(screen.getByText("新增数据源")).toBeInTheDocument();

    // 等待异步数据加载后行渲染
    await waitFor(() => {
      expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument();
      expect(screen.getByText("192.168.205.70")).toBeInTheDocument();
      expect(screen.getByText("ORACLE")).toBeInTheDocument();
    });
  });

  it("点击新增并提交调用 createDataSource", async () => {
    const user = userEvent.setup();
    api.createDataSource.mockResolvedValue({ ...mockDataSource, id: 2 });
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByText("新增数据源"));
    await user.type(screen.getByPlaceholderText("如 ZJTH-Oracle / RuoYi-MySQL"), "RuoYi-MySQL");
    await user.type(screen.getByPlaceholderText("IP 或域名"), "db.example.com");
    await user.type(
      screen.getByPlaceholderText("PG/MySQL 填数据库名，Oracle 填 service_name"),
      "wms"
    );
    await user.type(screen.getByLabelText("用户名"), "root");
    await user.type(screen.getByPlaceholderText("连接密码"), "secret");

    // 模态框确定按钮（antd 对两字中文按钮自动加空格："确 定"）
    await user.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => {
      expect(api.createDataSource).toHaveBeenCalledTimes(1);
      const payload = api.createDataSource.mock.calls[0][0];
      expect(payload.name).toBe("RuoYi-MySQL");
      expect(payload.type).toBe("postgresql");
      expect(payload.host).toBe("db.example.com");
      expect(payload.databaseName).toBe("wms");
      expect(payload.username).toBe("root");
      expect(payload.password).toBe("secret");
    });
  });

  it("点击编辑并提交调用 updateDataSource，且不传空密码", async () => {
    const user = userEvent.setup();
    api.updateDataSource.mockResolvedValue({ ...mockDataSource });
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /更\s?多/ }));
    await user.click(await screen.findByRole("menuitem", { name: /编\s?辑/ }));
    // 模态框打开，名称输入框预填了 ZJTH-Oracle
    expect(screen.getByDisplayValue("ZJTH-Oracle")).toBeInTheDocument();
    // 不填密码即提交（编辑时密码可选，留空表示不修改）
    await user.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => {
      expect(api.updateDataSource).toHaveBeenCalledTimes(1);
      const payload = api.updateDataSource.mock.calls[0][1];
      expect(payload.name).toBe("ZJTH-Oracle");
      expect(payload.password).toBeUndefined();
    });
  });

  it("点击删除并在确认后调用 deleteDataSource", async () => {
    const user = userEvent.setup();
    api.deleteDataSource.mockResolvedValue(undefined);
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /更\s?多/ }));
    await user.click(await screen.findByRole("menuitem", { name: /删\s?除/ }));
    const confirmBtns = screen.getAllByRole("button", { name: /确\s?定$/ });
    await user.click(confirmBtns[confirmBtns.length - 1]);

    await waitFor(() => {
      expect(api.deleteDataSource).toHaveBeenCalledWith(1);
    });
  });

  it("在弹窗内填写密码后测试连接，并显示结果", async () => {
    const user = userEvent.setup();
    api.testDataSource.mockResolvedValue({ success: true, message: "连接成功" });
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    // 打开编辑弹窗，填写密码后点测试连接
    await user.click(screen.getByRole("button", { name: /更\s?多/ }));
    await user.click(await screen.findByRole("menuitem", { name: /编\s?辑/ }));
    await user.type(screen.getByPlaceholderText("留空表示不修改"), "secret");
    await user.click(screen.getByRole("button", { name: "测试连接" }));

    await waitFor(() => {
      expect(api.testDataSource).toHaveBeenCalledTimes(1);
      const req = api.testDataSource.mock.calls[0][0];
      expect(req.type).toBe("oracle");
      expect(req.host).toBe("192.168.205.70");
      expect(req.port).toBe(1521);
      expect(req.databaseName).toBe("X3V71ORA");
      expect(req.username).toBe("ZJTH");
      expect(req.password).toBe("secret");
    });
    expect(await screen.findByText(/连接成功/)).toBeInTheDocument();
  });

  it("未填密码时点测试连接给出提示，不调用接口", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /更\s?多/ }));
    await user.click(await screen.findByRole("menuitem", { name: /编\s?辑/ }));
    await user.click(screen.getByRole("button", { name: "测试连接" }));

    expect(api.testDataSource).not.toHaveBeenCalled();
    expect(await screen.findByText(/请先填写密码/)).toBeInTheDocument();
  });

  it("数据行渲染后显示「智能导入到本体」入口按钮", async () => {
    renderPage();

    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /智能导入到本体/i })).toBeInTheDocument();
  });

  it("点击「缓存 Schema」启动内省任务并提示成功", async () => {
    const user = userEvent.setup();
    api.startIntrospectJob.mockResolvedValue({
      jobId: "j0",
      status: "running",
      total: 2,
      completed: 0,
    });
    api.getIntrospectJob.mockResolvedValue({
      jobId: "j0",
      status: "succeeded",
      total: 2,
      completed: 2,
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /缓存 Schema/i }));

    await waitFor(() => {
      expect(api.startIntrospectJob).toHaveBeenCalledWith(1);
    });
    expect(await screen.findByText(/缓存成功/)).toBeInTheDocument();
  });

  // ---- 缓存 Schema 进度弹窗（异步 job + 轮询） ----

  it("缓存 Schema：打开进度弹窗并按轮询推进", async () => {
    const successSpy = vi.spyOn(message, "success").mockReturnValue(1 as unknown as ReturnType<typeof message.success>);
    const user = userEvent.setup();
    api.startIntrospectJob.mockResolvedValue({
      jobId: "j1", status: "running", total: 200, completed: 0,
    });
    // ⚠️ 第二次之后的轮询一律返回 succeeded（mockImplementation 兜底，不是 Once 链）：
    // Once 链对「轮询次数恰好 = 2」脆弱 —— CI 时序下多一次/少一次调用 ⇒ succeeded 错位
    // ⇒ toast 永不出现 ⇒ 多长的 timeout 都救不了（3 个 CI run 实证）。
    api.getIntrospectJob
      .mockResolvedValueOnce({ jobId: "j1", status: "running", total: 200, completed: 100 })
      .mockImplementation(async () => ({
        jobId: "j1", status: "succeeded", total: 200, completed: 200,
      }));

    renderPage();
    await user.click(await screen.findByRole("button", { name: /缓存 Schema/i }));

    expect(api.startIntrospectJob).toHaveBeenCalled();
    expect(await screen.findByText(/正在缓存 schema/)).toBeTruthy();
    // 轮询首次返回 {completed:100,total:200} ⇒ 页面必须显示真实进度数值 100/200
    // （只断言“正在缓存 schema”证明不了进度被渲染）。
    expect(await screen.findByText(/100\/200/)).toBeInTheDocument();
    // ⚠️ 断言用 vi.waitFor **等**成功事件，而不是与 1.5s 真实轮询竞速：
    // - 不能 findByText 追「缓存成功」toast：antd message 默认 3s 后自动卸载，CI 时序下
    //   等到时可能已卸载（结构性 flaky）；
    // - 上面那层「弹窗隐藏」waitFor 是空转的：poll#1 后「正在缓存 schema」已被进度数字
    //   替换 ⇒ queryByText 为 null ⇒ 立即通过（不证明弹窗关闭）。
    // spy message.success 与同文件 message.error 范式一致（:448）。
    await vi.waitFor(
      () => expect(successSpy).toHaveBeenCalledWith(expect.stringMatching(/缓存成功/)),
      { timeout: 10000 },
    );
  });

  it("缓存 Schema：total 尚未统计时显示「正在统计表数量」，不渲染 0/0", async () => {
    const user = userEvent.setup();
    // 新建 job 在后台任务执行前 total 恒为 0（表名列表尚未查完）。
    api.startIntrospectJob.mockResolvedValue({
      jobId: "j0", status: "running", total: 0, completed: 0,
    });
    api.getIntrospectJob.mockResolvedValue({
      jobId: "j0", status: "running", total: 0, completed: 0,
    });

    renderPage();
    await user.click(await screen.findByRole("button", { name: /缓存 Schema/i }));

    expect(await screen.findByText(/正在统计表数量/)).toBeInTheDocument();
    expect(screen.queryByText(/0\/0/)).not.toBeInTheDocument();
  });

  it("缓存 Schema 失败：弹窗保持可见且停止轮询（不自动关闭）", async () => {
    const user = userEvent.setup();
    api.startIntrospectJob.mockResolvedValue({
      jobId: "j2", status: "running", total: 10, completed: 0,
    });
    api.getIntrospectJob.mockResolvedValue({
      jobId: "j2", status: "failed", total: 10, completed: 3,
      error: "无法连接数据源",
    });

    renderPage();
    await user.click(await screen.findByRole("button", { name: /缓存 Schema/i }));

    expect(await screen.findByText("无法连接数据源")).toBeInTheDocument();
    // antd Modal 关闭后 DOM 仍保留 ⇒ 「文本存在」是恒真断言，必须断言弹窗**可见**。
    // 打开动画首帧 opacity=0，故用 waitFor 等动画结束再判可见。
    await waitFor(() => expect(screen.getByRole("dialog")).toBeVisible());

    // 终态失败 ⇒ stopPolling：等 2 个轮询周期后调用次数不再增长。
    const callsAtFailure = api.getIntrospectJob.mock.calls.length;
    await new Promise((resolve) => setTimeout(resolve, TWO_POLL_CYCLES_MS));
    expect(api.getIntrospectJob.mock.calls.length).toBe(callsAtFailure);
  });

  it("关闭弹窗后再次点击「缓存 Schema」：重新启动并显示同一 job 的进度", async () => {
    const user = userEvent.setup();
    // 后端 findRunning 返回同一 job（携带当前进度）：mock 成同一 jobId + 已完成 100。
    const sameJob = { jobId: "j4", status: "running", total: 200, completed: 100 };
    api.startIntrospectJob.mockResolvedValue(sameJob);
    api.getIntrospectJob.mockResolvedValue(sameJob);

    renderPage();
    await user.click(await screen.findByRole("button", { name: /缓存 Schema/i }));
    expect(await screen.findByText(/100\/200/)).toBeInTheDocument();
    expect(api.startIntrospectJob).toHaveBeenCalledTimes(1);

    // 关闭弹窗：后台任务继续；轮询随 activeJob 清空而停止。
    await user.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    // 再次点击必须重新调用接口（不是只复用本地状态），弹窗重开并显示同一 job 的进度。
    await user.click(screen.getByRole("button", { name: /缓存 Schema/i }));
    expect(api.startIntrospectJob).toHaveBeenCalledTimes(2);
    await waitFor(() => expect(screen.getByRole("dialog")).toBeVisible());
    expect(await screen.findByText(/100\/200/)).toBeInTheDocument();
  });

  it("轮询返回 404（job 已淘汰）：提示任务失效而不是连接中断", async () => {
    const user = userEvent.setup();
    api.startIntrospectJob.mockResolvedValue({
      jobId: "j5", status: "running", total: 10, completed: 0,
    });
    // AppError 形状：轮询接口 reject 带 status=404。
    api.getIntrospectJob.mockRejectedValue(
      Object.assign(new Error("内省任务不存在"), { status: 404 }),
    );

    renderPage();
    await user.click(await screen.findByRole("button", { name: /缓存 Schema/i }));

    // toast 与弹窗 Alert 同文案 ⇒ getAllByText 容忍多匹配。
    await waitFor(
      () => expect(screen.getAllByText(/内省任务已失效/).length).toBeGreaterThan(0),
      { timeout: 5000 },
    );
    // 404 不应被计成「与服务器连接中断」。
    expect(screen.queryByText(/与服务器连接中断/)).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("dialog")).toBeVisible());
  });

  it("轮询连续失败 5 次 ⇒ 提示连接中断并停止", async () => {
    const user = userEvent.setup();
    api.startIntrospectJob.mockResolvedValue({
      jobId: "j3", status: "running", total: 10, completed: 0,
    });
    api.getIntrospectJob.mockRejectedValue(new Error("down"));

    renderPage();
    await user.click(await screen.findByRole("button", { name: /缓存 Schema/i }));

    // 提示同时出现在弹窗 Alert 与 message toast 中 ⇒ 用 getAllByText 容忍多匹配。
    // 轮询间隔 1.5s × 5 次失败：真实计时器约需 6s，放宽 waitFor 超时。
    await waitFor(
      () => expect(screen.getAllByText(/与服务器连接中断/).length).toBeGreaterThan(0),
      { timeout: 12000 },
    );
  });

  // ---- Oracle type 切换 + 校验错误 + catch 分支 ----

  it("切换类型为 Oracle 时端口自动填 1521 且显示 Oracle 版本下拉", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByText("新增数据源"));
    // 类型下拉（Modal 内）
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("combobox", { name: /类型/ }));
    await user.click(await screen.findByText("Oracle", { selector: ".ant-select-item-option-content" }));

    // 端口字段自动填 1521（InputNumber 通过 aria-label 或 spinbutton 定位）
    await waitFor(() => {
      const portInput = document.querySelector(
        'input[role="spinbutton"]',
      ) as HTMLInputElement | null;
      expect(portInput?.value).toBe("1521");
    });
  });

  it("表单校验失败：必填字段未填写时阻止提交", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByText("新增数据源"));
    // 不填写任何字段直接提交
    await user.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => {
      expect(api.createDataSource).not.toHaveBeenCalled();
      // antd 校验错误提示出现
      expect(screen.getAllByText("必填项").length).toBeGreaterThan(0);
    });
  });

  it("listDataSources 失败时表格为空（catch 分支）", async () => {
    api.listDataSources.mockRejectedValue(new Error("服务不可用"));
    renderPage();
    await waitFor(() => {
      expect(screen.getByText("数据源管理")).toBeInTheDocument();
    });
    // 错误被 catch 静默，表格为空
    expect(screen.queryByText("ZJTH-Oracle")).not.toBeInTheDocument();
  });

  it("createDataSource 失败时 catch 静默，不关闭弹窗", async () => {
    const user = userEvent.setup();
    api.createDataSource.mockRejectedValue(new Error("创建失败"));
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByText("新增数据源"));
    await user.type(screen.getByPlaceholderText("如 ZJTH-Oracle / RuoYi-MySQL"), "NewDS");
    await user.type(screen.getByPlaceholderText("IP 或域名"), "host");
    await user.type(screen.getByPlaceholderText("PG/MySQL 填数据库名，Oracle 填 service_name"), "db");
    await user.type(screen.getByLabelText("用户名"), "u");
    await user.type(screen.getByPlaceholderText("连接密码"), "p");
    await user.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => {
      expect(api.createDataSource).toHaveBeenCalled();
    });
    // 弹窗因错误未关闭
    expect(screen.getByRole("button", { name: /确\s?定$/ })).toBeInTheDocument();
  });

  it("deleteDataSource 失败时 catch 静默不弹错", async () => {
    const user = userEvent.setup();
    api.deleteDataSource.mockRejectedValue(new Error("删除失败"));
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /更\s?多/ }));
    await user.click(await screen.findByRole("menuitem", { name: /删\s?除/ }));
    const confirmBtns = screen.getAllByRole("button", { name: /确\s?定$/ });
    await user.click(confirmBtns[confirmBtns.length - 1]);

    await waitFor(() => {
      expect(api.deleteDataSource).toHaveBeenCalledWith(1);
    });
  });

  it("测试连接：非成功响应时调用 message.error", async () => {
    const user = userEvent.setup();
    const errorSpy = vi.spyOn(message, "error").mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    api.testDataSource.mockResolvedValue({ success: false, message: "认证失败" });
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /更\s?多/ }));
    await user.click(await screen.findByRole("menuitem", { name: /编\s?辑/ }));
    await user.type(screen.getByPlaceholderText("留空表示不修改"), "secret");
    await user.click(screen.getByRole("button", { name: "测试连接" }));

    await waitFor(() => {
      expect(errorSpy).toHaveBeenCalledWith(expect.stringContaining("认证失败"));
    });
    errorSpy.mockRestore();
  });

  it("测试连接：testDataSource 抛错时走 catch 分支", async () => {
    const user = userEvent.setup();
    const errorSpy = vi.spyOn(message, "error").mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    api.testDataSource.mockRejectedValue(new Error("网络异常"));
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /更\s?多/ }));
    await user.click(await screen.findByRole("menuitem", { name: /编\s?辑/ }));
    await user.type(screen.getByPlaceholderText("留空表示不修改"), "secret");
    await user.click(screen.getByRole("button", { name: "测试连接" }));

    await waitFor(() => {
      expect(errorSpy).toHaveBeenCalledWith(expect.stringContaining("网络异常"));
    });
    errorSpy.mockRestore();
  });

  function makeSource(id: number, overrides: Partial<DataSource> = {}): DataSource {
    return {
      ...mockDataSource,
      id,
      name: `src-${id}`,
      host: `host-${id}.example.com`,
      databaseName: `db${id}`,
      username: `user${id}`,
      isDefault: false,
      ...overrides,
    };
  }

  // ---- UI-05：检索 / 筛选 / 分页模板 / 状态态 / 未保存 / scroll.x ----

  it("UI-05：按关键词搜索 name/host/databaseName/username 并区分无匹配态", async () => {
    const user = userEvent.setup();
    const rows = [
      makeSource(1, { name: "Alpha-PG", host: "pg.internal" }),
      makeSource(2, { name: "Beta-Oracle", host: "oracle.internal" }),
      makeSource(3, { name: "Gamma-MySQL", databaseName: "wms_orders", username: "wms_ro" }),
    ];
    api.listDataSources.mockResolvedValue(rows);
    renderPage();
    await waitFor(() => expect(screen.getByText("Alpha-PG")).toBeInTheDocument());

    const search = screen.getByPlaceholderText("搜索名称 / 主机 / 库名 / 用户名");
    await user.type(search, "wms_ro");
    await waitFor(() => expect(screen.getByText("Gamma-MySQL")).toBeInTheDocument());
    expect(screen.queryByText("Alpha-PG")).not.toBeInTheDocument();
    expect(screen.queryByText("Beta-Oracle")).not.toBeInTheDocument();

    await user.clear(search);
    await user.type(search, "no-such-thing");
    await waitFor(() => expect(screen.getByText("无匹配结果")).toBeInTheDocument());
    const clearBtn = screen.getByRole("button", { name: "清除筛选" });
    await user.click(clearBtn);
    await waitFor(() => expect(screen.getByText("Alpha-PG")).toBeInTheDocument());
  });

  it("UI-05：接入 useTablePagination（总量口径 + 翻页），筛选变更回第 1 页", async () => {
    const rows = Array.from({ length: 25 }, (_, i) => makeSource(i + 1));
    api.listDataSources.mockResolvedValue(rows);
    const user = userEvent.setup();
    const { container } = renderPage();
    await waitFor(() => expect(screen.getByText("src-1")).toBeInTheDocument());

    // 模板默认 pageSize=20（不再是硬编码 10）
    expect(screen.getByText("共 25 条")).toBeInTheDocument();
    expect(screen.getAllByText(/^src-\d+$/)).toHaveLength(20);
    expect(container.querySelector(".ant-pagination-options")).toBeTruthy();
    expect(container.querySelector(".ant-pagination-options-quick-jumper")).toBeTruthy();

    // 翻到第 2 页
    const page2 = container.querySelector('li[title="2"]');
    expect(page2).toBeTruthy();
    fireEvent.click(page2 as Element);
    await waitFor(() => expect(screen.getByText("src-25")).toBeInTheDocument());
    expect(container.querySelector('li[title="2"]')).toHaveClass("ant-pagination-item-active");

    // 输入关键词后必须回到第 1 页
    await user.type(screen.getByPlaceholderText("搜索名称 / 主机 / 库名 / 用户名"), "src-1");
    await waitFor(() => expect(container.querySelector('li[title="1"]')).toHaveClass("ant-pagination-item-active"));
    expect(screen.getAllByText(/^src-\d+$/).length).toBeLessThanOrEqual(20);
  });

  it("UI-05：类型/状态筛选靠左且重置按钮无筛选时禁用，重置后回到第 1 页", async () => {
    const rows = [
      makeSource(1, { type: "oracle", isActive: true }),
      makeSource(2, { type: "postgresql", isActive: false }),
    ];
    api.listDataSources.mockResolvedValue(rows);
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("src-1")).toBeInTheDocument());

    const resetBtn = screen.getByRole("button", { name: /重\s?置/ });
    expect(resetBtn).toBeDisabled();

    const typeSelect = screen.getByTestId("datasource-type-filter");
    fireEvent.mouseDown(typeSelect.querySelector(".ant-select-selector") as Element);
    fireEvent.click(await screen.findByText("Oracle", { selector: ".ant-select-item-option-content" }));
    await waitFor(() => expect(screen.queryByText("src-2")).not.toBeInTheDocument());
    expect(screen.getByText("src-1")).toBeInTheDocument();
    expect(resetBtn).toBeEnabled();

    const statusSelect = screen.getByTestId("datasource-status-filter");
    fireEvent.mouseDown(statusSelect.querySelector(".ant-select-selector") as Element);
    fireEvent.click(await screen.findByText("启用", { selector: ".ant-select-item-option-content" }));
    await waitFor(() => expect(screen.getByText("src-1")).toBeInTheDocument());

    await user.click(resetBtn);
    await waitFor(() => expect(screen.getByText("src-2")).toBeInTheDocument());
    expect(resetBtn).toBeDisabled();
  });

  it("UI-05：列表加载失败显示内联错误与重试按钮，重试成功后恢复列表", async () => {
    api.listDataSources
      .mockRejectedValueOnce(new Error("服务不可用"))
      .mockResolvedValue([mockDataSource]);
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByText("加载失败")).toBeInTheDocument();
    expect(screen.queryByText("ZJTH-Oracle")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /重\s?试/ }));

    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());
    expect(api.listDataSources).toHaveBeenCalledTimes(2);
  });

  it("UI-05：编辑表单 dirty 时关闭需确认并接入 useUnsavedChangesGuard", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());

    await user.click(screen.getByText("新增数据源"));
    await user.type(screen.getByPlaceholderText("如 ZJTH-Oracle / RuoYi-MySQL"), "Dirty-Name");
    expect(hasUnsavedChanges()).toBe(true);

    await user.click(screen.getByRole("button", { name: /取\s?消/ }));
    const confirmTitle = () =>
      screen.queryByText("放弃未保存的修改？", { selector: ".ant-modal-confirm-title" });
    expect(await screen.findByText("放弃未保存的修改？", { selector: ".ant-modal-confirm-title" })).toBeInTheDocument();
    expect(hasUnsavedChanges()).toBe(true);

    // 继续编辑：弹窗保留，未保存状态仍在
    await user.click(screen.getByRole("button", { name: "继续编辑" }));
    await waitFor(() => {
      const el = confirmTitle();
      if (el) expect(el).not.toBeVisible();
    });
    expect(screen.getByDisplayValue("Dirty-Name")).toBeInTheDocument();
    expect(hasUnsavedChanges()).toBe(true);

    // 再次关闭并放弃
    await user.click(screen.getByRole("button", { name: /取\s?消/ }));
    await user.click(await screen.findByRole("button", { name: "放弃修改" }));
    await waitFor(() => expect(screen.queryByDisplayValue("Dirty-Name")).not.toBeInTheDocument());
    expect(hasUnsavedChanges()).toBe(false);
  });

  it("UI-05：保留表宽局部滚动 scroll.x=1360 与行操作（缓存/导入/更多）", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());
    const table = document.querySelector(".ant-table-content table");
    expect(table).toBeTruthy();
    expect((table as HTMLElement).getAttribute("style") ?? "").toContain("1360");
    expect(screen.getByRole("button", { name: /缓存 Schema/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /智能导入到本体/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /更\s?多/ })).toBeInTheDocument();
  });

  it("刷新按钮重新调用 listDataSources", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("ZJTH-Oracle")).toBeInTheDocument());
    expect(api.listDataSources).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: /刷\s?新/ }));
    await waitFor(() => {
      expect(api.listDataSources).toHaveBeenCalledTimes(2);
    });
  });
});
