/**
 * ONT-02 对象工作台与建模交互 —— 前端交互测试（T01–T07）。
 *
 * 覆盖验收矩阵：
 * - C01：切换对象只显示目标类字段
 * - C02：迟到响应不覆写当前对象
 * - C03：新旧入口读同一字段（标识 / 单位 / 值域一致）
 * - C04：共享字段展示受影响对象且禁写
 * - C05：并发冲突保留后提交者输入
 * - C06：未保存切换可取消；键盘关抽屉后焦点返回
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import userEvent from "@testing-library/user-event";
import { App as AntApp, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { i18n } from "../../i18n";
import type { KpiCatalog } from "../../types/kpiCatalog";

const api = vi.hoisted(() => ({
  getObjectWorkbench: vi.fn(),
  updateObjectWorkbenchField: vi.fn(),
  checkObjectModeling: vi.fn(),
  listAttachableKpis: vi.fn(),
  attachWorkbenchKpis: vi.fn(),
  detachWorkbenchKpi: vi.fn(),
}));

vi.mock("../../api/objectWorkbench", async () => {
  const actual = await vi.importActual<typeof import("../../api/objectWorkbench")>(
    "../../api/objectWorkbench",
  );
  return { ...actual, ...api };
});

const kpiApi = vi.hoisted(() => ({
  getKpi: vi.fn(),
  createKpi: vi.fn(),
}));

vi.mock("../../api/kpiCatalog", () => ({
  getKpi: kpiApi.getKpi,
  createKpi: kpiApi.createKpi,
}));

vi.mock("../../api/ontology", () => ({
  listClasses: vi.fn().mockResolvedValue([]),
  listAllProperties: vi.fn().mockResolvedValue([]),
  listMetrics: vi.fn().mockResolvedValue([]),
  listJoins: vi.fn().mockResolvedValue([]),
  listSemanticRelations: vi.fn().mockResolvedValue([]),
  createClass: vi.fn(),
  createProperty: vi.fn(),
  getMetric: vi.fn(),
  createMetric: vi.fn(),
}));

vi.mock("../../api/dataDomain", () => ({
  listDataDomains: vi.fn().mockResolvedValue([]),
}));

vi.mock("../../api/businessObject", () => ({
  createBusinessObject: vi.fn(),
}));

import ObjectWorkbenchPage from "../object-workbench/ObjectWorkbenchPage";
import { DataPerspectiveProvider } from "../data-perspective/DataPerspectiveContext";

const field = (overrides: Record<string, unknown> = {}) => ({
  id: 1,
  classId: 10,
  className: "PurchaseOrder",
  businessName: "承诺日期",
  technicalName: "PROMISE_DATE",
  dataType: "DATETIME",
  unit: "天",
  allowedValues: ["2026-01-01"],
  source: "PURCHASE.PURCHASE_ORDER.PROMISE_DATE",
  sourceColumn: "PROMISE_DATE",
  isNullable: true,
  isPrimaryKey: false,
  isForeignKey: false,
  refClassId: null,
  description: null,
  revision: "rev-1",
  editable: true,
  impactObjectCodes: [],
  ...overrides,
});

const poWorkbench = {
  code: "PO",
  name: "采购订单",
  description: null,
  primaryDomainId: "PROCUREMENT",
  attachedDomainIds: [],
  graphLabel: "PurchaseOrder",
  headerClassId: 10,
  bound: true,
  revision: "obj-rev-1",
  updatedTime: "2026-12-15T00:00:00Z",
  classes: [
    {
      id: 10,
      className: "PurchaseOrder",
      classAlias: null,
      role: "HEADER",
      sourceTable: "PURCHASE.PURCHASE_ORDER",
      objectType: "Master",
      objectOwner: "采购部",
      version: 3,
      updatedTime: "2026-12-15T00:00:00Z",
      sharedWithCount: 1,
      shared: false,
      impactObjectCodes: ["PO"],
    },
  ],
  fields: [field()],
  metrics: [],
  joins: [],
  relations: [],
  siblings: [{ code: "PO", name: "采购订单", headerClassId: 10, relation: "SELF" }],
  capabilities: {
    canEditFields: true,
    canQueryInstances: true,
    canPublish: true,
    reasons: [],
  },
};

const supplierWorkbench = {
  ...poWorkbench,
  code: "SUPPLIER",
  name: "供应商",
  classes: [
    {
      ...poWorkbench.classes[0],
      id: 20,
      className: "Supplier",
      role: "HEADER",
      sourceTable: "PURCHASE.SUPPLIER",
    },
  ],
  fields: [
    field({
      id: 2,
      classId: 20,
      className: "Supplier",
      businessName: "供应商名称",
      technicalName: "SUPPLIER_NAME",
      unit: null,
      allowedValues: null,
      source: "PURCHASE.SUPPLIER.SUPPLIER_NAME",
      revision: "rev-2",
    }),
  ],
  siblings: [
    { code: "SUPPLIER", name: "供应商", headerClassId: 20, relation: "SELF" },
  ],
};

/**
 * Q4-C02（任务书 §2.3）：工作台**只有一组**业务/技术页签，且**按视角区分** ——
 * 业务视角：定义 / 指标 / 知识；技术视角：类 / 映射 / 血缘 / 版本。
 *
 * ⇒ 视角取自 `useDataPerspective()`（context，不是 prop）⇒ 技术视角的用例
 * 必须包 `DataPerspectiveProvider` 并给出可用视角。
 */
function renderPage(code = "PO", perspective: "business" | "technical" = "business") {
  const page = <ObjectWorkbenchPage code={code} />;
  return render(
    <ConfigProvider locale={zhCN}>
      <AntApp>
        <I18nextProvider i18n={i18n}>
          {perspective === "business" ? (
            page
          ) : (
            <MemoryRouter
              initialEntries={[`/business-objects/${code}?perspective=technical`]}
            >
              <DataPerspectiveProvider
                perspectives={[perspective, "technical"] as never}
              >
                {page}
              </DataPerspectiveProvider>
            </MemoryRouter>
          )}
        </I18nextProvider>
      </AntApp>
    </ConfigProvider>,
  );
}

describe("ONT-02 对象工作台", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getObjectWorkbench.mockResolvedValue(poWorkbench);
  });

  it("C01 只显示当前对象的字段（不串用上一对象）", async () => {
    renderPage("PO");
    await waitFor(() => {
      expect(screen.getAllByText("PROMISE_DATE").length).toBeGreaterThan(0);
    });
    expect(screen.queryAllByText("SUPPLIER_NAME")).toHaveLength(0);
  });

  it("C02 迟到响应不覆写当前对象", async () => {
    // 用可变容器持有 resolve（TS 不会对回调内的赋值做控制流收窄）。
    const pending: { resolve?: (value: unknown) => void } = {};
    api.getObjectWorkbench.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          pending.resolve = resolve;
        }),
    );
    api.getObjectWorkbench.mockResolvedValueOnce(supplierWorkbench);

    const { rerender } = renderPage("PO");
    rerender(
      <ConfigProvider locale={zhCN}>
        <AntApp>
          <I18nextProvider i18n={i18n}>
            <ObjectWorkbenchPage code="SUPPLIER" />
          </I18nextProvider>
        </AntApp>
      </ConfigProvider>,
    );

    await waitFor(() => {
      expect(screen.getAllByText("SUPPLIER_NAME").length).toBeGreaterThan(0);
    });
    // 先前的响应此刻才到 —— 不得覆盖当前对象
    pending.resolve?.(poWorkbench);
    await waitFor(() => {
      expect(screen.queryAllByText("PROMISE_DATE")).toHaveLength(0);
    });
    expect(screen.getAllByText("SUPPLIER_NAME").length).toBeGreaterThan(0);
  });

  it("C03 抽屉读到的字段标识/单位/值域与列表一致", async () => {
    renderPage("PO");
    // 字段表里的「编辑」按钮（右侧栏已合并进字段表）
    const editButtons = await screen.findAllByRole("button", { name: /编\s*辑/ });
    fireEvent.click(editButtons[0]);

    const drawer = await screen.findByText("字段维护：承诺日期");
    expect(drawer).toBeTruthy();
    expect(screen.getAllByText("PROMISE_DATE").length).toBeGreaterThan(0);
    expect(screen.getAllByText("天").length).toBeGreaterThan(0);
  });

  it("C04 共享字段展示受影响对象且禁写", async () => {
    api.getObjectWorkbench.mockResolvedValue({
      ...poWorkbench,
      fields: [
        field({
          id: 3,
          technicalName: "LINE_AMT",
          businessName: "行金额",
          editable: false,
          impactObjectCodes: ["PO", "PO_LINE"],
        }),
      ],
    });
    renderPage("PO");
    // 共享标记在字段表的「共享」列
    expect((await screen.findAllByText("共享")).length).toBeGreaterThan(0);

    const editButtons = await screen.findAllByRole("button", { name: /编\s*辑/ });
    fireEvent.click(editButtons[0]);
    expect(await screen.findByText("该字段只读")).toBeTruthy();
    expect(screen.getByText(/PO、PO_LINE/)).toBeTruthy();
  });

  it("C05 并发冲突保留后提交者输入并提示服务端当前值", async () => {
    const { WorkbenchConflictError } = await import("../../api/objectWorkbench");
    api.updateObjectWorkbenchField.mockRejectedValue(
      new WorkbenchConflictError({
        code: "REVISION_CONFLICT",
        currentRevision: "rev-2",
        current: { ...field(), revision: "rev-2", businessName: "他人的改名" },
      }),
    );
    renderPage("PO");
    const editButtons = await screen.findAllByRole("button", { name: /编\s*辑/ });
    fireEvent.click(editButtons[0]);

    const input = await screen.findByLabelText("业务名");
    fireEvent.change(input, { target: { value: "我的改名" } });
    // antd 对双汉字按钮自动插入空格（"保 存"）⇒ 用正则匹配（仓内同款约定）。
    fireEvent.click(screen.getByRole("button", { name: /保\s*存/ }));

    expect(
      await screen.findByText(/字段已被他人修改，请复核服务端当前值后再提交/),
    ).toBeTruthy();
    expect(screen.getByText("他人的改名")).toBeTruthy();
    // 后提交者的输入保留
    expect((input as HTMLInputElement).value).toBe("我的改名");
  });

  it("C06 未保存切换可取消，内容保留；关闭后焦点返回触发元素", async () => {
    renderPage("PO");
    const editButtons = await screen.findAllByRole("button", { name: /编\s*辑/ });
    fireEvent.click(editButtons[0]);

    const input = await screen.findByLabelText("业务名");
    fireEvent.change(input, { target: { value: "未保存的值" } });
    fireEvent.click(screen.getByRole("button", { name: /取\s*消/ }));

    // 弹确认 ⇒ 取消 ⇒ 抽屉保持打开、内容保留
    const confirms = await screen.findAllByText("有未保存的修改");
    expect(confirms.length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "继续编辑" }));
    expect((input as HTMLInputElement).value).toBe("未保存的值");

    // 再次关闭并确认放弃 ⇒ 抽屉关闭，焦点回到触发元素
    fireEvent.click(screen.getByRole("button", { name: /取\s*消/ }));
    const discard = await screen.findByRole("button", { name: "放弃修改并关闭" });
    fireEvent.click(discard);
    await waitFor(() => {
      expect(document.activeElement).toBe(editButtons[0]);
    });
  });

  it("键盘可达：字段表里的业务名是按钮（可聚焦）", async () => {
    renderPage("PO");
    const item = await screen.findByRole("button", { name: /承诺日期/ });
    expect(item.tagName).toBe("BUTTON");
    item.focus();
    fireEvent.keyDown(item, { key: "Enter" });
    expect(document.activeElement).toBe(item);
  });
  it("未绑定的对象：查实例 / 发布按钮禁用并解释原因", async () => {
    api.getObjectWorkbench.mockResolvedValue({
      ...poWorkbench,
      bound: false,
      headerClassId: null,
      classes: [],
      fields: [],
      capabilities: {
        canEditFields: false,
        canQueryInstances: false,
        canPublish: false,
        reasons: ["对象未绑定主类：不可查询实例", "对象未绑定主类：不可发布"],
      },
    });
    // Q4-C02（任务书 §2.3）：「版本与运行」属**技术视角**分区 ⇒ 按技术视角渲染
    renderPage("PO", "technical");
    await screen.findByText("待完善（未绑定主类）");
    fireEvent.click(screen.getByRole("button", { name: "版本与运行" }));
    const queryButton = await screen.findByRole("button", { name: "查询实例" });
    expect((queryButton as HTMLButtonElement).disabled).toBe(true);
    const publishButton = screen.getByRole("button", { name: /发\s*布/ });
    expect((publishButton as HTMLButtonElement).disabled).toBe(true);
  });

  it("权限治理段展示服务端判定的能力位与受限原因", async () => {
    api.getObjectWorkbench.mockResolvedValue({
      ...poWorkbench,
      capabilities: {
        canEditFields: false,
        canQueryInstances: false,
        canPublish: true,
        reasons: ["字段所属类被其他对象共享，缺少版本隔离，只能在原入口维护"],
      },
    });
    // Q4-C02（任务书 §2.3）：「权限治理」属**技术视角**分区 ⇒ 按技术视角渲染
    renderPage("PO", "technical");
    fireEvent.click(await screen.findByRole("button", { name: "权限治理" }));
    expect(
      await screen.findByText(
        "字段所属类被其他对象共享，缺少版本隔离，只能在原入口维护",
      ),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "打开本体管理（原入口）" })).toBeTruthy();
  });

  it("数据与知识段把未验证的语义关系标为无可执行 Join", async () => {
    api.getObjectWorkbench.mockResolvedValue({
      ...poWorkbench,
      relations: [
        {
          id: 9,
          sourceClassId: 10,
          targetClassId: 11,
          relationType: "RELATED_TO",
          description: null,
          hasExecutableJoin: false,
        },
      ],
    });
    renderPage("PO");
    fireEvent.click(await screen.findByRole("button", { name: "数据与知识" }));
    expect(await screen.findByText("未验证")).toBeTruthy();
  });

  it("加载失败时给出可重试的错误提示", async () => {
    api.getObjectWorkbench.mockRejectedValue(new Error("boom"));
    renderPage("PO");
    expect(
      await screen.findByText("加载对象工作台失败：boom"),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: /重\s*试/ })).toBeTruthy();
  });

  it("同域导航：点击关联对象触发跳转", async () => {
    const onNavigate = vi.fn();
    api.getObjectWorkbench.mockResolvedValue({
      ...poWorkbench,
      siblings: [
        { code: "PO", name: "采购订单", headerClassId: 10, relation: "SELF" },
        { code: "PO_LINE", name: "采购订单明细", headerClassId: 11, relation: "RELATED" },
      ],
    });
    render(
      <ConfigProvider locale={zhCN}>
        <AntApp>
          <I18nextProvider i18n={i18n}>
            <ObjectWorkbenchPage code="PO" onNavigate={onNavigate} />
          </I18nextProvider>
        </AntApp>
      </ConfigProvider>,
    );
    fireEvent.click(await screen.findByRole("button", { name: /采购订单明细/ }));
    expect(onNavigate).toHaveBeenCalledWith("PO_LINE");
  });
  it("字段表搜索按关键词过滤字段", async () => {
    api.getObjectWorkbench.mockResolvedValue({
      ...poWorkbench,
      fields: [
        field(),
        field({
          id: 4,
          technicalName: "SUPPLIER_NAME",
          businessName: "供应商名称",
          className: "Supplier",
          source: "PURCHASE.SUPPLIER.SUPPLIER_NAME",
        }),
      ],
    });
    renderPage("PO");
    expect((await screen.findAllByText("SUPPLIER_NAME")).length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText("搜索字段"), {
      target: { value: "供应商" },
    });
    await waitFor(() => {
      expect(screen.queryByText("PROMISE_DATE")).toBeNull();
    });
    expect(screen.getByText("SUPPLIER_NAME")).toBeTruthy();
  });

  it("字段表「编辑」按钮可打开抽屉（键盘可达）", async () => {
    renderPage("PO");
    const buttons = await screen.findAllByRole("button", { name: /编\s*辑/ });
    fireEvent.click(buttons[0]);
    expect(await screen.findByText("字段维护：承诺日期")).toBeTruthy();
  });
  it("业务能力段复用指标页签；字段表行点击可打开抽屉", async () => {
    renderPage("PO");
    // 等待工作台加载完成
    await screen.findByRole("button", { name: "业务能力" });

    // 定义段的字段行点击 ⇒ 打开抽屉
    fireEvent.click(screen.getByRole("button", { name: "打开字段 承诺日期 的维护抽屉" }));
    expect(await screen.findByText("字段维护：承诺日期")).toBeTruthy();
    // 未修改时「取消」直接关闭
    fireEvent.click(screen.getByRole("button", { name: /取\s*消/ }));
    await waitFor(() => {
      expect(screen.queryByText("字段维护：承诺日期")).toBeNull();
    });

    // 业务能力段复用指标页签
    fireEvent.click(screen.getByRole("button", { name: "业务能力" }));
    expect((await screen.findAllByText(/指标|Metric/i)).length).toBeGreaterThan(0);
  });

  it("冲突后可一键载入服务端当前值", async () => {
    const { WorkbenchConflictError } = await import("../../api/objectWorkbench");
    api.updateObjectWorkbenchField.mockRejectedValue(
      new WorkbenchConflictError({ code: "REVISION_CONFLICT", currentRevision: "r2" }),
    );
    renderPage("PO");
    const editButtons = await screen.findAllByRole("button", { name: /编\s*辑/ });
    fireEvent.click(editButtons[0]);
    const input = await screen.findByLabelText("业务名");
    fireEvent.change(input, { target: { value: "我的改名" } });
    fireEvent.click(screen.getByRole("button", { name: /保\s*存/ }));
    await screen.findByText(/字段已被他人修改/);
    fireEvent.click(screen.getByRole("button", { name: "载入服务端当前值" }));
    await waitFor(() => {
      expect(api.getObjectWorkbench).toHaveBeenCalledTimes(2);
    });
  });
  it("空值字段按占位符展示（不渲染 null）", async () => {
    api.getObjectWorkbench.mockResolvedValue({
      ...poWorkbench,
      classes: [
        {
          ...poWorkbench.classes[0],
          classAlias: null,
          sourceTable: null,
          objectType: null,
          objectOwner: null,
          shared: true,
          sharedWithCount: 2,
          impactObjectCodes: ["PO", "PO_LINE"],
        },
      ],
      fields: [
        field({
          businessName: null,
          unit: null,
          allowedValues: null,
          source: null,
          description: null,
        }),
      ],
    });
    renderPage("PO");
    await screen.findByRole("button", { name: "业务能力" });
    // 字段表：业务名为空时回落技术标识
    expect(screen.getAllByText("PROMISE_DATE").length).toBeGreaterThan(0);
    // 定义段：来源 / 责任 / 共享列走占位符或共享标签
    expect(screen.getAllByText(/共享/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/PO、PO_LINE/).length).toBeGreaterThan(0);
  });
});

// ── 业务能力：把已有指标关联到业务对象（ONT-02 / 迁移 0215）──────────────
describe("业务能力 · 指标挂载", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getObjectWorkbench.mockResolvedValue(poWorkbench);
    api.listAttachableKpis.mockResolvedValue([
      {
        id: 31,
        kpiCode: "KPI_PURCHASE_AMT",
        kpiName: "PURCHASE_AMT",
        businessDefinition: "按供应商统计采购金额",
        unit: "元",
        grain: "供应商+月",
        datasourceId: 1,
        status: "DRAFT",
        owner: null,
        attached: false,
      },
      {
        id: 32,
        kpiCode: "KPI_ON_HAND",
        kpiName: "ON_HAND",
        businessDefinition: null,
        unit: null,
        grain: null,
        datasourceId: 1,
        status: "DRAFT",
        owner: null,
        attached: true,
      },
    ]);
    api.attachWorkbenchKpis.mockResolvedValue([31]);
    api.detachWorkbenchKpi.mockResolvedValue(undefined);
  });

  it("业务能力区列出可挂载指标并区分已关联/未关联", async () => {
    const user = userEvent.setup();
    renderPage("PO");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "业务能力" })).toBeTruthy(),
    );
    await user.click(screen.getByRole("button", { name: "业务能力" }));
    await waitFor(() => expect(screen.getByText("PURCHASE_AMT")).toBeInTheDocument());
    expect(screen.getAllByText("已关联").length).toBeGreaterThan(0);
    expect(screen.getAllByText("未关联").length).toBeGreaterThan(0);
  });

  it("点「关联到本对象」调用挂载接口", async () => {
    const user = userEvent.setup();
    renderPage("PO");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "业务能力" })).toBeTruthy(),
    );
    await user.click(screen.getByRole("button", { name: "业务能力" }));
    await waitFor(() => expect(screen.getByText("PURCHASE_AMT")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /关联到本对象/ }));
    await waitFor(() =>
      expect(api.attachWorkbenchKpis).toHaveBeenCalledWith("PO", [31]),
    );
  });

  it("已关联的指标可取消关联", async () => {
    const user = userEvent.setup();
    renderPage("PO");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "业务能力" })).toBeTruthy(),
    );
    await user.click(screen.getByRole("button", { name: "业务能力" }));
    await waitFor(() => expect(screen.getByText("ON_HAND")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /取消关联/ }));
    await waitFor(() => expect(api.detachWorkbenchKpi).toHaveBeenCalledWith("PO", 32));
  });
});

// ── ① 所属类 → 业务名 联动 ────────────────────────────────────────────
describe("对象定义 · 所属类与字段表联动", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getObjectWorkbench.mockResolvedValue({
      ...poWorkbench,
      classes: [
        {
          id: 10,
          className: "ORDER",
          classAlias: "订单",
          sourceTable: "t_order",
          role: "HEADER",
          objectType: null,
          objectOwner: null,
          version: 1,
          updatedTime: null,
          shared: false,
          sharedWithCount: 1,
          impactObjectCodes: ["PO"],
        },
        {
          id: 11,
          className: "ORDER_LINE",
          classAlias: "订单行",
          sourceTable: "t_order_line",
          role: "RELATED",
          objectType: null,
          objectOwner: null,
          version: 1,
          updatedTime: null,
          shared: false,
          sharedWithCount: 1,
          impactObjectCodes: ["PO"],
        },
      ],
      fields: [
        field({ id: 1, classId: 10, technicalName: "ORDER_AMT", className: "ORDER" }),
        field({ id: 2, classId: 11, technicalName: "LINE_AMT", className: "ORDER_LINE" }),
      ],
    });
  });

  it("不选类 ⇒ 显示全部字段；选中某类 ⇒ 只显示该类；再点一次 ⇒ 恢复全部", async () => {
    const user = userEvent.setup();
    renderPage("PO");
    await waitFor(() => expect(screen.getByText("ORDER_AMT")).toBeTruthy());
    expect(screen.getByText("LINE_AMT")).toBeTruthy();

    // 选中 ORDER_LINE ⇒ 只剩该类字段（表里有多处同名 ⇒ 取所属类表那一处）
    const classCell = screen.getAllByText("ORDER_LINE")[0];
    await user.click(classCell);
    await waitFor(() => expect(screen.queryByText("ORDER_AMT")).toBeNull());
    expect(screen.getByText("LINE_AMT")).toBeTruthy();

    // 再点一次 ⇒ 恢复全部
    await user.click(screen.getAllByText("ORDER_LINE")[0]);
    await waitFor(() => expect(screen.getByText("ORDER_AMT")).toBeTruthy());
    expect(screen.getByText("LINE_AMT")).toBeTruthy();
  });
});

// ── 业务能力：指标详情 / 新增指标；数据与知识：类名 + 分页 ────────────────
describe("业务能力与数据与知识", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getObjectWorkbench.mockResolvedValue(poWorkbench);
    api.listAttachableKpis.mockResolvedValue([
      {
        id: 31,
        kpiCode: "KPI_PURCHASE_AMT",
        kpiName: "PURCHASE_AMT",
        businessDefinition: "按供应商统计采购金额",
        unit: "元",
        grain: "供应商+月",
        datasourceId: 1,
        status: "DRAFT",
        owner: null,
        attached: false,
      },
    ]);
    api.attachWorkbenchKpis.mockResolvedValue([31]);
    api.detachWorkbenchKpi.mockResolvedValue(undefined);
  });

  const gotoCapability = async () => {
    const user = userEvent.setup();
    renderPage("PO");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "业务能力" })).toBeTruthy(),
    );
    await user.click(screen.getByRole("button", { name: "业务能力" }));
    return user;
  };

  it("点指标名打开指标详情", async () => {
    const { getKpi } = await import("../../api/kpiCatalog");
    vi.mocked(getKpi).mockResolvedValue({
      id: 31,
      kpiCode: "KPI_PURCHASE_AMT",
      kpiName: "PURCHASE_AMT",
      businessDefinition: "按供应商统计采购金额",
      formula: "SUM(AMT)",
      numerator: "准时交付数",
      denominator: "应交数",
      grain: "供应商+月",
      unit: "元",
      dataSource: "采购订单",
      datasourceId: 1,
      owner: "采购部",
      version: "v1",
      status: "DRAFT",
      updatedTime: "2026-12-16T00:00:00Z",
    } as unknown as KpiCatalog);
    await gotoCapability();
    await waitFor(() => expect(screen.getByText("PURCHASE_AMT")).toBeTruthy());
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /查看业务指标 PURCHASE_AMT 的详情/ }));
    // 详情抽屉拉取指标详情并展示公式
    await waitFor(() => expect(getKpi).toHaveBeenCalledWith(31));
    // KPI 目录的完整字段（业务定义 / 分子 / 分母 / 粒度…）
    expect(await screen.findByText("SUM(AMT)")).toBeTruthy();
    expect((await screen.findAllByText("按供应商统计采购金额")).length).toBeGreaterThan(0);
    expect((await screen.findAllByText("准时交付数")).length).toBeGreaterThan(0);
  });

  it("业务能力区提供「新增指标」入口（不再是「管理指标」）", async () => {
    await gotoCapability();
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /新建业务指标/ }),
      ).toBeTruthy(),
    );
    expect(screen.queryByRole("button", { name: /管理指标/ })).toBeNull();
  });

  it("数据与知识的源类/目标类显示类名而不是 id", async () => {
    const user = userEvent.setup();
    api.getObjectWorkbench.mockResolvedValue({
      ...poWorkbench,
      relations: [
        {
          id: 1,
          sourceClassId: 10,
          sourceClassName: "PurchaseOrder",
          targetClassId: 11,
          targetClassName: "OrderLine",
          relationType: "CONTAINS",
          hasExecutableJoin: true,
          description: null,
        },
      ],
    });
    renderPage("PO");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "数据与知识" })).toBeTruthy(),
    );
    await user.click(screen.getByRole("button", { name: "数据与知识" }));
    await waitFor(() =>
      expect(screen.getAllByText("PurchaseOrder").length).toBeGreaterThan(0),
    );
    // 两侧都显示**服务端解析的类名**，不显示裸 id
    expect(screen.getAllByText("OrderLine").length).toBeGreaterThan(0);
    expect(screen.queryByText("10")).toBeNull();
    expect(screen.queryByText("11")).toBeNull();
  });
});
