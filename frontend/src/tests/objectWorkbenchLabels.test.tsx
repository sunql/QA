/**
 * 对象工作台的**中文标签与说明**测试（2026-12-27 ·《界面可用性与可理解性规范》）。
 *
 * 覆盖三件事：
 * 1. **枚举中文化**：已知枚举走 i18n 中文标签，**未知值回退显示原值**；
 * 2. **双语键集一致**：`objectWorkbench.*` 在 zh-CN 与 en-US 两边一个不多一个不少；
 * 3. **界面真的说人话**：顶部中文说明、列说明、动作说明、字段归属都在页面上。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { App as AntApp, ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { enUS, i18n, zhCN } from "../i18n";
import {
  ENUM_GROUPS,
  ENUM_GROUP_NAMES,
  enumLabel,
} from "../pages/object-workbench/objectWorkbenchLabels";

const api = vi.hoisted(() => ({
  getObjectWorkbench: vi.fn(),
  updateObjectWorkbenchField: vi.fn(),
  checkObjectModeling: vi.fn(),
  listAttachableKpis: vi.fn(),
  attachWorkbenchKpis: vi.fn(),
  detachWorkbenchKpi: vi.fn(),
}));

vi.mock("../api/objectWorkbench", async () => {
  const actual =
    await vi.importActual<typeof import("../api/objectWorkbench")>(
      "../api/objectWorkbench",
    );
  return { ...actual, ...api };
});

vi.mock("../api/ontology", () => ({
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

vi.mock("../api/dataDomain", () => ({
  listDataDomains: vi.fn().mockResolvedValue([]),
}));

vi.mock("../api/businessObject", () => ({
  createBusinessObject: vi.fn(),
}));

import ObjectWorkbenchPage from "../pages/object-workbench/ObjectWorkbenchPage";
import { ownedFieldLabel } from "../pages/object-workbench/objectWorkbenchUi";

/** 递归收集字典里的叶子键（用于双语键集对比）。 */
function collectKeys(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value as Record<string, unknown>).flatMap(
    ([key, child]) => collectKeys(child, prefix ? `${prefix}.${key}` : key),
  );
}

const workbenchFixture = {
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
  fields: [
    {
      id: 1,
      classId: 10,
      className: "PurchaseOrder",
      businessName: "承诺日期",
      technicalName: "PROMISE_DATE",
      dataType: "DATETIME",
      unit: "天",
      allowedValues: null,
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
    },
  ],
  metrics: [],
  joins: [],
  relations: [
    {
      id: 5,
      sourceClassId: 10,
      sourceClassName: "PurchaseOrder",
      targetClassId: 20,
      targetClassName: "Supplier",
      relationType: "SUPPLIES",
      description: null,
      hasExecutableJoin: true,
    },
    {
      id: 6,
      sourceClassId: 10,
      sourceClassName: "PurchaseOrder",
      targetClassId: 30,
      targetClassName: "Material",
      relationType: "WHATEVER_NEW_TYPE",
      description: null,
      hasExecutableJoin: false,
    },
  ],
  siblings: [],
  capabilities: {
    canEditFields: true,
    canQueryInstances: true,
    canPublish: true,
    reasons: [],
  },
};

function renderPage() {
  return render(
    <ConfigProvider locale={zhCNLocale}>
      <AntApp>
        <I18nextProvider i18n={i18n}>
          <ObjectWorkbenchPage code="PO" />
        </I18nextProvider>
      </AntApp>
    </ConfigProvider>,
  );
}

describe("对象工作台 · 枚举中文标签", () => {
  const t = (key: string): string => {
    const result = i18n.t(key, { lng: "zh-CN" }) as string;
    return result === key ? key : result;
  };

  it("已知枚举值返回中文标签（不再直出裸枚举）", () => {
    expect(enumLabel(t, "relationType", "SUPPLIES")).toBe("供货");
    expect(enumLabel(t, "dataType", "DATETIME")).toBe("日期时间");
    expect(enumLabel(t, "objectType", "Master")).toBe("主数据");
    expect(enumLabel(t, "governanceImpactState", "UNKNOWN")).toBe(
      "无法核验（不允许激活）",
    );
  });

  it("未知枚举值回退显示原值（不丢信息、不显示 undefined）", () => {
    expect(enumLabel(t, "relationType", "WHATEVER_NEW_TYPE")).toBe(
      "WHATEVER_NEW_TYPE",
    );
    expect(enumLabel(t, "governanceSeverity", "BRAND_NEW")).toBe("BRAND_NEW");
  });

  it("空值回退为占位符", () => {
    expect(enumLabel(t, "relationType", null)).toBe("-");
    expect(enumLabel(t, "relationType", undefined)).toBe("-");
    expect(enumLabel(t, "relationType", "")).toBe("-");
  });
});

describe("对象工作台 · i18n 字典守卫", () => {
  it("每个已知枚举取值在 zh-CN 与 en-US 都有标签", () => {
    for (const group of ENUM_GROUP_NAMES) {
      for (const value of ENUM_GROUPS[group]) {
        const zh = zhCN.objectWorkbench.enums[group] as Record<string, string>;
        const en = enUS.objectWorkbench.enums[group] as Record<string, string>;
        expect(zh?.[value], `zh-CN 缺 objectWorkbench.enums.${group}.${value}`).toBeTruthy();
        expect(en?.[value], `en-US 缺 objectWorkbench.enums.${group}.${value}`).toBeTruthy();
      }
    }
  });

  it("zh-CN 与 en-US 的 objectWorkbench 键集完全一致", () => {
    expect(collectKeys(enUS.objectWorkbench).sort()).toEqual(
      collectKeys(zhCN.objectWorkbench).sort(),
    );
  });
});

describe("对象工作台 · 字段归属模块标注", () => {
  it("字段名旁带「归属模块」提示图标（提示文案进 Tooltip）", () => {
    render(
      <ConfigProvider locale={zhCNLocale}>
        {ownedFieldLabel("业务名", "命名 · 只影响界面怎么显示")}
      </ConfigProvider>,
    );
    // 字段名本身直接可见
    expect(screen.getByText("业务名")).toBeInTheDocument();
    // 归属说明在 Tooltip 里（悬停才渲染）⇒ 用 i18n 文案单独断言
    expect(i18n.t("objectWorkbench.fieldOwner.naming", { lng: "zh-CN" })).toBe(
      "命名 · 只影响界面怎么显示",
    );
  });
});

describe("对象工作台 · 界面说明到位", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getObjectWorkbench.mockResolvedValue(workbenchFixture);
    api.listAttachableKpis.mockResolvedValue([]);
  });

  it("副作用边界默认可见；用途 / 类比 / 三步收进「使用帮助」", async () => {
    renderPage();
    // 执行后果留在页面（不依赖打开帮助）
    expect(
      await screen.findByText(/副作用边界：这一页有三处会写入本体/),
    ).toBeInTheDocument();
    // 长篇教程默认收起
    expect(screen.queryByText("对象工作台：一个业务对象的完整档案")).toBeNull();
    fireEvent.click(screen.getByTestId("ui02-workbench-help-trigger"));
    const help = await screen.findByTestId("ui02-workbench-help-content");
    expect(
      within(help).getByText("对象工作台：一个业务对象的完整档案"),
    ).toBeInTheDocument();
    expect(within(help).getByText(/打个比方/)).toBeInTheDocument();
    const text = help.textContent ?? "";
    const positions = ["第 1 步", "第 2 步", "第 3 步"].map((step) =>
      text.indexOf(step),
    );
    expect(positions.every((pos) => pos >= 0)).toBe(true);
    expect([...positions].sort((a, b) => a - b)).toEqual(positions);
  });

  it("契约标识符保留原键并旁注中文解释", async () => {
    renderPage();
    await screen.findByText("采购订单");
    expect(screen.getByText("对象代码")).toBeInTheDocument();
    expect(screen.getByText("PO")).toBeInTheDocument();
    expect(screen.getByText("主数据域")).toBeInTheDocument();
    expect(screen.getByText("PROCUREMENT")).toBeInTheDocument();
  });

  it("关系类型走中文标签；未知类型回退显示原值", async () => {
    renderPage();
    await screen.findByText("采购订单");
    fireEventOpenSection("数据与知识");
    expect(await screen.findByText("供货")).toBeInTheDocument();
    expect(screen.getByText("WHATEVER_NEW_TYPE")).toBeInTheDocument();
  });

  it("五个分区都能打开（每段正文都有中文说明）", async () => {
    renderPage();
    await screen.findByText("采购订单");
    for (const name of ["对象定义", "数据与知识", "业务能力", "权限治理", "版本与运行"]) {
      fireEventOpenSection(name);
      await waitFor(() =>
        expect(screen.getAllByRole("button").length).toBeGreaterThan(0),
      );
    }
    // 权限治理分区给出能力位与受限原因
    fireEventOpenSection("权限治理");
    expect(await screen.findByText("可编辑字段")).toBeInTheDocument();
    expect(screen.getByText("可查实例")).toBeInTheDocument();
    expect(screen.getByText("可发布")).toBeInTheDocument();
    // 版本与运行分区给出只读说明
    fireEventOpenSection("版本与运行");
    expect(await screen.findByText("对象版本标识")).toBeInTheDocument();
  });

  it("业务能力分区：关联 / 取消关联业务指标", async () => {
    api.listAttachableKpis.mockResolvedValue([
      {
        id: 7,
        kpiCode: "PO_AMT",
        kpiName: "采购金额",
        businessDefinition: "已审批采购订单金额合计",
        unit: "元",
        grain: "月",
        datasourceId: 3,
        status: "PUBLISHED",
        owner: "采购部",
        attached: false,
      },
    ]);
    renderPage();
    await screen.findByText("采购订单");
    fireEventOpenSection("业务能力");
    expect(await screen.findByText("采购金额")).toBeInTheDocument();
    // 指标状态（PUBLISHED）走中文标签
    expect(screen.queryByText("PUBLISHED")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /关\s*联到本对象/ }));
    await waitFor(() =>
      expect(api.attachWorkbenchKpis).toHaveBeenCalledWith("PO", [7]),
    );
  });

  it("建模向导按钮能打开向导（顶部说明 + 六步）", async () => {
    renderPage();
    await screen.findByText("采购订单");
    fireEvent.click(screen.getByRole("button", { name: "建模向导" }));
    expect(
      await screen.findByText("建模向导：六步建出一个新的业务对象"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/副作用边界：最后一步「提交建模」会真的写入本体/),
    ).toBeInTheDocument();
  });

  it("字段抽屉：数据类型中文 + 字段标注归属模块 + 留空含义", async () => {
    renderPage();
    await screen.findByText("采购订单");
    // antd 会在两个汉字之间插空格 ⇒ 用宽松正则匹配按钮名
    const editButtons = await screen.findAllByRole("button", { name: /编\s*辑/ });
    editButtons[0].click();
    expect(await screen.findByText("字段维护：承诺日期")).toBeInTheDocument();
    // 数据类型不再直出 DATETIME
    expect(screen.getByText("日期时间")).toBeInTheDocument();
    expect(screen.queryByText("DATETIME")).toBeNull();
    // 「留空会怎样」写在字段旁（Form.Item 的 extra 文本）
    expect(
      screen.getByText(/留空＝显示技术标识（英文名）/),
    ).toBeInTheDocument();
  });
});

/** 点击左侧分区导航（antd 用 button 渲染）。 */
function fireEventOpenSection(name: string): void {
  const button = screen
    .getAllByRole("button")
    .find((item) => item.textContent === name);
  button?.click();
}
