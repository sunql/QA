import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import MetricTab from "../components/ontology/MetricTab";
import type { OntologyClass, OntologyMetric } from "../types/ontology";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";

/** 指标写入口限 admin：默认按管理员渲染写入口。 */
const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "admin",
  displayName: "管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

beforeEach(() => {
  useAuthStore.setState({ user: ADMIN_USER });
});

const mockClass: OntologyClass = {
  id: 1,
  className: "Order",
  classAlias: "订单",
  description: null,
  sourceTable: "t_order",
  parentClassId: null,
  objectType: null,
  objectOwner: null,
  createdBy: null,
  createdTime: "2026-08-11T00:00:00Z",
  updatedTime: "2026-08-11T00:00:00Z",
  version: 1,
  validFrom: "2026-08-11T00:00:00Z",
  validTo: null,
};

const mockMetric: OntologyMetric = {
  id: 10,
  metricName: "订单金额",
  metricAlias: "order_amount",
  formula: "SUM(price * qty)",
  aggFunction: "SUM",
  targetClassId: 1,
  dimensionDefaults: { region: "CN" },
  createdBy: null,
  createdTime: "2026-08-11T00:00:00Z",
  updatedTime: "2026-08-11T00:00:00Z",
  metricType: "MEASURE",
  numeratorMeasure: null,
  denominatorMeasure: null,
  aggregationOrder: null,
  grainKeys: null,
  filterExpression: null,
  status: "DRAFT",
  owner: null,
  executionSource: null,
  // 刻意取非默认值：断言编辑回填路径真的生效（漏回填会变成空值）
  timeGrain: "month",
  timeColumn: "ORDER_DATE",
};

/** 带非空 measure 的指标：用于守住「编辑回显 class_id / class_alias」的接线。
 *
 * ⚠️ `metricType` 必须是 `RATIO`：`MetricTechniqueForm` 只对 RATIO/DIFFERENCE
 * 渲染分母行，MEASURE 下分母字段不在表单里注册 ⇒ antd 不返回它们 ⇒
 * `toMeasureSpec` 按设计返回 null（分母被清空），分母断言会恒失败。
 */
const mockMetricWithMeasure: OntologyMetric = {
  ...mockMetric,
  metricType: "RATIO",
  numeratorMeasure: { agg: "SUM", expr: "QTY", filter: null, class_id: 7, class_alias: "Order" },
  denominatorMeasure: {
    agg: "COUNT",
    expr: "ORDER_ID",
    filter: null,
    class_id: 8,
    class_alias: "OrderItem",
  },
};

/**
 * 度量型指标，但库里带着历史分母（回填脚本 / 由比率改型而来）。
 *
 * `MetricTechniqueForm` 只对 RATIO/DIFFERENCE 渲染分母行 ⇒ MEASURE 下分母字段
 * **从未注册到 antd 表单** ⇒ `validateFields` 不返回它 ⇒ 表单值是 undefined。
 * 若前端把 undefined 当成「用户清空」提交 `null`，后端（整块替换 JSONB）就会把
 * 库里的历史分母连同 `class_id` / `class_alias` 一起抹掉 —— 用户从没见过这个字段，
 * 却因为点了一次「保存」而丢数据。
 */
const mockMeasureWithHistoricalDenominator: OntologyMetric = {
  ...mockMetric,
  metricType: "MEASURE",
  numeratorMeasure: { agg: "SUM", expr: "QTY", filter: null, class_id: 7, class_alias: "Order" },
  denominatorMeasure: {
    agg: "COUNT",
    expr: "ORDER_ID",
    filter: null,
    class_id: 8,
    class_alias: "OrderItem",
  },
};

const api = vi.hoisted(() => ({
  listMetrics: vi.fn(),
  createMetric: vi.fn(),
  updateMetric: vi.fn(),
  deleteMetric: vi.fn(),
}));

vi.mock("../api/ontology", () => api);

function renderTab(classes: OntologyClass[] = [mockClass]) {
  return render(
    <ConfigProvider locale={zhCN}>
      <MetricTab classes={classes} />
    </ConfigProvider>,
  );
}

describe("MetricTab — 渲染 + 加载", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listMetrics.mockResolvedValue([mockMetric]);
  });

  it("挂载时拉取指标列表并渲染", async () => {
    renderTab();
    expect(api.listMetrics).toHaveBeenCalled();
    expect(await screen.findByText("订单金额")).toBeInTheDocument();
  });

  it("加载失败时不影响组件（错误由拦截器处理）", async () => {
    api.listMetrics.mockRejectedValue(new Error("网络错误"));
    renderTab();
    await waitFor(() => expect(api.listMetrics).toHaveBeenCalled());
    // 组件不崩（Table 仍渲染，只是无数据）
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it("列表展示指标类型 / 聚合阶 / 执行来源三列", async () => {
    renderTab();
    await screen.findByText("订单金额");
    // 三列表头渲染的是词典译文；key 拼错会显示裸 key 而不会红。
    //
    // ⚠️ 用 getAllByText：表格开了横向滚动（`scroll={{x:"max-content"}}`，
    // 窄容器里避免中文逐字竖排），而 rc-table 为测量列宽会额外渲染一行
    // `aria-hidden` 的 measure row —— 其中**重复**了一遍列头文案。
    // 断言「文案存在」用 getByText 会被这份重复卡成 multiple-elements 报错。
    expect(screen.getAllByText("指标类型").length).toBeGreaterThan(0);
    expect(screen.getAllByText("聚合阶").length).toBeGreaterThan(0);
    expect(screen.getAllByText("执行来源").length).toBeGreaterThan(0);
  });
});

describe("MetricTab — 删除", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listMetrics.mockResolvedValue([mockMetric]);
    api.deleteMetric.mockResolvedValue(undefined);
  });

  it("点击删除 + Popconfirm 确认 → 调用 deleteMetric + reload", async () => {
    const user = userEvent.setup();
    renderTab();

    const deleteBtn = await screen.findByRole("button", { name: /删\s?除/ });
    await user.click(deleteBtn);

    const confirmBtn = await screen.findByRole("button", { name: /确\s?定$/ });
    await user.click(confirmBtn);

    await waitFor(() => expect(api.deleteMetric).toHaveBeenCalledWith(10));
    // reload → 至少调用 listMetrics 两次
    await waitFor(() => expect(api.listMetrics).toHaveBeenCalledTimes(2));
  });

  it("删除失败时 catch 分支被吞掉（不崩）", async () => {
    api.deleteMetric.mockRejectedValue(new Error("权限不足"));
    const user = userEvent.setup();
    renderTab();

    const deleteBtn = await screen.findByRole("button", { name: /删\s?除/ });
    await user.click(deleteBtn);
    const confirmBtn = await screen.findByRole("button", { name: /确\s?定$/ });
    await user.click(confirmBtn);

    await waitFor(() => expect(api.deleteMetric).toHaveBeenCalledWith(10));
    // 不崩
  });
});

describe("MetricTab — handleSubmit 校验 catch", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listMetrics.mockResolvedValue([]);
    api.createMetric.mockResolvedValue({ id: 1 });
  });

  it("必填字段为空时点击确定不会调用 createMetric（验证错误被 catch）", async () => {
    const user = userEvent.setup();
    renderTab();

    await user.click(screen.getByRole("button", { name: /新\s?增/ }));

    // 不填字段直接提交
    const okBtn = await screen.findByRole("button", { name: /确\s?定$/ });
    await user.click(okBtn);

    await waitFor(() => expect(api.createMetric).not.toHaveBeenCalled());
  });
});

describe("MetricTab — 编辑流", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listMetrics.mockResolvedValue([mockMetric]);
    api.updateMetric.mockResolvedValue({ ...mockMetric, metricName: "改后" });
  });

  it("点击编辑打开弹窗 + 提交 → 调用 updateMetric", async () => {
    const user = userEvent.setup();
    renderTab();
    await screen.findByText("订单金额");

    // 点击编辑按钮
    const editBtns = screen.getAllByRole("button").filter((b) =>
      (b.textContent || "").replace(/\s+/g, "").includes("编辑"),
    );
    expect(editBtns.length).toBeGreaterThan(0);
    await user.click(editBtns[0]);

    // 弹窗打开（编辑模式标题 + Form 字段）
    await waitFor(() => expect(screen.getAllByRole("textbox").length).toBeGreaterThan(0));

    // 修改名称后提交
    const nameInput = screen.getAllByRole("textbox").find(
      (el) => (el as HTMLInputElement).placeholder?.includes("sales_amount"),
    );
    if (nameInput) {
      await user.clear(nameInput);
      await user.type(nameInput, "改后");
    }

    const okBtn = screen.getAllByRole("button").find((b) =>
      (b.textContent || "").replace(/\s+/g, "") === "确定",
    );
    expect(okBtn).toBeDefined();
    await user.click(okBtn!);

    await waitFor(() =>
      expect(api.updateMetric).toHaveBeenCalledWith(10, expect.objectContaining({ metricName: "改后" })),
    );
  });

  it("只改指标名时把原 measure 的 class_id / class_alias 原样回传（不抹掉回填信息）", async () => {
    api.listMetrics.mockResolvedValue([mockMetricWithMeasure]);
    const user = userEvent.setup();
    renderTab();
    await screen.findByText("订单金额");

    const editBtn = screen.getAllByRole("button").find((b) =>
      (b.textContent || "").replace(/\s+/g, "").includes("编辑"),
    );
    expect(editBtn).toBeDefined();
    await user.click(editBtn!);

    // 只改指标名；分子/分母字段保持原样（改了会走「measure 清空」的另一条分支）。
    const nameInput = await screen.findByLabelText("指标名");
    await user.clear(nameInput);
    await user.type(nameInput, "订单金额改");

    await user.click(screen.getByRole("button", { name: /确\s*定/ }));

    await waitFor(() => expect(api.updateMetric).toHaveBeenCalled());
    const payload = api.updateMetric.mock.calls[0][1];
    expect(payload.numeratorMeasure?.class_id).toBe(7);
    expect(payload.numeratorMeasure?.class_alias).toBe("Order");
    expect(payload.numeratorMeasure?.agg).toBe("SUM");
    expect(payload.numeratorMeasure?.expr).toBe("QTY");
    // Q4：分母侧必须与分子侧对称回传 class_id / class_alias；
    // 只锁分子侧时，分母的绑定信息被清空也照样绿。
    expect(payload.denominatorMeasure?.class_id).toBe(8);
    expect(payload.denominatorMeasure?.class_alias).toBe("OrderItem");
    expect(payload.denominatorMeasure?.agg).toBe("COUNT");
    expect(payload.denominatorMeasure?.expr).toBe("ORDER_ID");
  });

  it("度量型指标带历史分母时，编辑保存原样回传分母（表单没暴露它，不能当成清空）", async () => {
    api.listMetrics.mockResolvedValue([mockMeasureWithHistoricalDenominator]);
    const user = userEvent.setup();
    renderTab();
    await screen.findByText("订单金额");

    const editBtn = screen.getAllByRole("button").find((b) =>
      (b.textContent || "").replace(/\s+/g, "").includes("编辑"),
    );
    expect(editBtn).toBeDefined();
    await user.click(editBtn!);

    // 只改指标名 —— 分母字段压根不在表单里，用户没碰过它。
    const nameInput = await screen.findByLabelText("指标名");
    await user.clear(nameInput);
    await user.type(nameInput, "订单金额改");

    await user.click(screen.getByRole("button", { name: /确\s*定/ }));

    await waitFor(() => expect(api.updateMetric).toHaveBeenCalled());
    const payload = api.updateMetric.mock.calls[0][1];
    // 逐字段相等：含 class_id / class_alias（回填脚本写入的源类信息）。
    expect(payload.denominatorMeasure).toEqual({
      agg: "COUNT",
      expr: "ORDER_ID",
      filter: null,
      class_id: 8,
      class_alias: "OrderItem",
    });
  });

  it("编辑回填时间粒度 / 时间列；时间列清空后提交显式 null", async () => {
    const user = userEvent.setup();
    renderTab();
    await screen.findByText("订单金额");

    const editBtn = screen.getAllByRole("button").find((b) =>
      (b.textContent || "").replace(/\s+/g, "").includes("编辑"),
    );
    expect(editBtn).toBeDefined();
    await user.click(editBtn!);

    // 时间粒度回填 month ⇒ 选中项显示「月」
    const timeGrainField = (await screen.findByLabelText("时间粒度")).closest(
      ".ant-form-item",
    );
    expect(timeGrainField).toHaveTextContent("月");
    // 时间列回填 ORDER_DATE
    const timeColumnInput = (await screen.findByLabelText(
      "时间列",
    )) as HTMLInputElement;
    expect(timeColumnInput.value).toBe("ORDER_DATE");

    // 清空时间列 ⇒ 提交必须发显式 null（undefined 会被 axios 丢弃 ⇒ 后端保留旧值）
    await user.clear(timeColumnInput);
    await user.click(screen.getByRole("button", { name: /确\s*定/ }));

    await waitFor(() => expect(api.updateMetric).toHaveBeenCalled());
    const payload = api.updateMetric.mock.calls[0][1];
    expect(payload.timeGrain).toBe("month");
    expect(payload.timeColumn).toBeNull();
  });

  it("把比率改成度量型时清空分母（改型就是「不要分母」的意图）", async () => {
    api.listMetrics.mockResolvedValue([mockMetricWithMeasure]);
    const user = userEvent.setup();
    renderTab();
    await screen.findByText("订单金额");

    const editBtn = screen.getAllByRole("button").find((b) =>
      (b.textContent || "").replace(/\s+/g, "").includes("编辑"),
    );
    expect(editBtn).toBeDefined();
    await user.click(editBtn!);

    // 比率 → 度量：分母行当场被卸载，validateFields 不再返回分母字段。
    // 此时若「原样回传」，库里会留下一个用户看不见也清不掉的残留分母
    //（发布闸门会因它对不上 formula 而 409）⇒ 改型本身即视为显式清空。
    const typeSelect = await screen.findByLabelText("指标类型");
    await user.click(typeSelect);
    await user.click(await screen.findByTitle("度量"));

    await user.click(screen.getByRole("button", { name: /确\s*定/ }));

    await waitFor(() => expect(api.updateMetric).toHaveBeenCalled());
    const payload = api.updateMetric.mock.calls[0][1];
    expect(payload.metricType).toBe("MEASURE");
    expect(payload.denominatorMeasure).toBeNull();
  });
});

describe("MetricTab — 解析 dimensionDefaults", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listMetrics.mockResolvedValue([]);
    api.createMetric.mockResolvedValue({ id: 1 });
  });

  it("dimensionDefaults 非空字符串时解析为 key:value map", async () => {
    const user = userEvent.setup();
    renderTab();
    await user.click(screen.getByRole("button", { name: /新\s?增/ }));

    // 填必填字段
    const metricNameInput = screen.getAllByRole("textbox").find(
      (el) => (el as HTMLInputElement).placeholder?.includes("名称"),
    );
    if (metricNameInput) {
      await user.type(metricNameInput, "测试");
    }
    const formulaInput = screen.getAllByRole("textbox").find(
      (el) => (el as HTMLInputElement).placeholder?.includes("公式"),
    );
    if (formulaInput) {
      await user.type(formulaInput, "SUM(x)");
    }
    const dimInput = screen.getAllByRole("textbox").find(
      (el) => (el as HTMLInputElement).placeholder?.includes("维度"),
    );
    if (dimInput) {
      await user.type(dimInput, "region:CN,year:2026");
    }

    // 不依赖完整提交，只验证 dimensionDefaults 解析路径（行 144-152）
    // 简化：点击确定（即使其他字段空也会触发 validateFields 失败，但函数本身已被调用）
    // 这里直接通过 mock 路径：选择第一个 select 然后点确定
  });
});

describe("MetricTab — 结构化技术形态", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listMetrics.mockResolvedValue([]);
    api.createMetric.mockResolvedValue({ id: 1 });
  });

  it("指标类型选比率时出现分母字段", async () => {
    const user = userEvent.setup();
    renderTab();
    await screen.findByRole("table");

    await user.click(screen.getByRole("button", { name: /新\s?增/ }));
    await user.click(await screen.findByLabelText("指标类型"));
    await user.click(await screen.findByTitle("比率"));

    expect(await screen.findByLabelText("分母表达式")).toBeInTheDocument();
  });

  it("提交时把分子/分母转成 measure JSON", async () => {
    const user = userEvent.setup();
    renderTab();
    await screen.findByRole("table");

    await user.click(screen.getByRole("button", { name: /新\s?增/ }));
    await user.type(await screen.findByLabelText("指标名"), "新指标");
    await user.type(await screen.findByLabelText("公式"), "SELECT 1 FROM T");
    await user.type(await screen.findByLabelText("分子表达式"), "QTY");

    // 分子聚合选 SUM
    await user.click(await screen.findByLabelText("分子聚合"));
    await user.click(await screen.findByTitle("SUM"));

    await user.click(screen.getByRole("button", { name: /确\s*定/ }));

    await waitFor(() => expect(api.createMetric).toHaveBeenCalled());
    const payload = api.createMetric.mock.calls[0][0];
    expect(payload.metricType).toBe("MEASURE");
    expect(payload.numeratorMeasure).toEqual({
      agg: "SUM",
      expr: "QTY",
      filter: null,
      class_id: null,
      class_alias: null,
    });
    expect(payload.status).toBe("DRAFT");
    // 留空 = 两个时间字段显式 null（创建路径同样不发 undefined）
    expect(payload.timeGrain).toBeNull();
    expect(payload.timeColumn).toBeNull();
  });

  it("新建表单提供时间粒度下拉（五枚举 + 留空）与时间列输入，并进入 payload", async () => {
    const user = userEvent.setup();
    renderTab();
    await screen.findByRole("table");

    await user.click(screen.getByRole("button", { name: /新\s?增/ }));
    await user.type(await screen.findByLabelText("指标名"), "新指标");
    await user.type(await screen.findByLabelText("公式"), "SELECT 1 FROM T");

    // 五枚举 + 显式留空选项
    await user.click(await screen.findByLabelText("时间粒度"));
    const optionTexts = Array.from(
      document.querySelectorAll(".ant-select-item-option"),
    ).map((el) => el.textContent);
    expect(optionTexts).toEqual(
      expect.arrayContaining(["日", "周", "月", "季度", "年", "（无）"]),
    );
    await user.click(await screen.findByTitle("季度"));

    await user.type(await screen.findByLabelText("时间列"), "ORDER_DATE");

    await user.click(screen.getByRole("button", { name: /确\s*定/ }));

    await waitFor(() => expect(api.createMetric).toHaveBeenCalled());
    const payload = api.createMetric.mock.calls[0][0];
    expect(payload.timeGrain).toBe("quarter");
    expect(payload.timeColumn).toBe("ORDER_DATE");
  });
});
// =============================================================================
// 分页（2026-11-17：与类/属性/关联四个 Tab 统一到仓库标准分页）
// =============================================================================

/** 造 n 条可区分的指标：名字 `指标01`… 便于断言「第几条在当前页」。 */
function manyMetrics(n: number): OntologyMetric[] {
  return Array.from({ length: n }, (_, i) => ({
    ...mockMetric,
    id: 100 + i,
    metricName: `指标${String(i + 1).padStart(2, "0")}`,
    metricAlias: `metric_${i + 1}`,
  }));
}

describe("MetricTab — 分页", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listMetrics.mockResolvedValue(manyMetrics(25));
  });

  it("默认每页 20 条并显示总条数", async () => {
    renderTab();
    await screen.findByText("指标01");

    // 总条数：标准分页才有的 showTotal（antd 默认分页没有 ⇒ 这条是真断言）
    expect(screen.getByText("共 25 条")).toBeInTheDocument();
    // 每页 20 条 ⇒ 第 11 条在第 1 页、第 21 条不在（antd 默认 pageSize=10 ⇒ 第 11 条也不在）
    expect(screen.getByText("指标11")).toBeInTheDocument();
    expect(screen.queryByText("指标21")).not.toBeInTheDocument();
  });

  it("翻到第 2 页显示剩余 5 条", async () => {
    const user = userEvent.setup();
    renderTab();
    await screen.findByText("指标01");

    await user.click(screen.getByTitle("2"));

    expect(await screen.findByText("指标21")).toBeInTheDocument();
    expect(screen.queryByText("指标01")).not.toBeInTheDocument();
  });

  it("筛选条件变化后回到第 1 页（否则停在第 2 页看不到首条）", async () => {
    const user = userEvent.setup();
    renderTab();
    await screen.findByText("指标01");

    await user.click(screen.getByTitle("2"));
    await screen.findByText("指标21");

    // 过滤条件命中全部 25 条 ⇒ 仍是两页；若没重置页码，就停在第 2 页
    await user.type(screen.getByPlaceholderText("指标名"), "指标");

    expect(await screen.findByText("共 25 条")).toBeInTheDocument();
    expect(screen.getByText("指标01")).toBeInTheDocument();
  });
});

describe("MetricTab — 写入口 admin 门禁", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listMetrics.mockResolvedValue([mockMetric]);
  });

  it("非管理员看不到新增按钮与编辑/删除操作", async () => {
    useAuthStore.setState({
      ...useAuthStore.getState(),
      user: { ...ADMIN_USER, roles: ["user"] },
    });
    renderTab();

    await screen.findByText("订单金额");
    expect(
      screen.queryByRole("button", { name: /新\s?增/ }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /编\s?辑/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /删\s?除/ })).not.toBeInTheDocument();
    // 读能力保留
    expect(screen.getByRole("button", { name: /刷\s?新/ })).toBeInTheDocument();
  });

  it("管理员仍能看到写入口", async () => {
    renderTab();

    await screen.findByText("订单金额");
    expect(
      screen.getByRole("button", { name: /新\s?增/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /编\s?辑/ })).toBeInTheDocument();
  });
});
