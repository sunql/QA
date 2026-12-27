import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { message } from "antd";
import React from "react";

// 全局共享的 echarts 实例 mock：暴露 getDataURL / resize，便于断言导出与 resize 路径。
const echartsInstance = vi.hoisted(() => ({
  getDataURL: vi.fn(() => "data:image/png;base64,x"),
  resize: vi.fn(),
}));

// 离屏渲染替身：导出改走 renderChartPng（亮色口径在内部完成），不再摸在线实例。
const renderChartPngMock = vi.hoisted(() => vi.fn());

vi.mock("../utils/chartSnapshot", () => ({
  __esModule: true,
  renderChartPng: renderChartPngMock,
  needsSnapshot: (chartType: string) => chartType !== "table" && chartType !== "kpi",
}));

// ResizeObserver 替身：jsdom 未实现；捕获回调以便手动触发「容器尺寸变化」。
class ResizeObserverMock {
  static instances: ResizeObserverMock[] = [];
  callback: ResizeObserverCallback;
  observe = vi.fn();
  disconnect = vi.fn();
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback;
    ResizeObserverMock.instances.push(this);
  }
}

function installResizeObserver(): void {
  ResizeObserverMock.instances = [];
  vi.stubGlobal("ResizeObserver", ResizeObserverMock);
}

// mock echarts-for-react：转发 ref 暴露 getEchartsInstance，避免在 jsdom 中实例化 ECharts 画布。
// 图表导出依赖 ref.current.getEchartsInstance()，普通函数 mock 无法承载。
vi.mock("echarts-for-react", () => ({
  __esModule: true,
  default: React.forwardRef(function EChartsMock(
    props: { option?: Record<string, unknown>; style?: { height?: number } },
    ref: React.ForwardedRef<unknown>
  ) {
    React.useImperativeHandle(ref, () => ({
      getEchartsInstance: () => echartsInstance,
    }));
    return (
      <div
        data-testid="echarts-mock"
        data-height={String(props.style?.height ?? "")}
      >
        {JSON.stringify(props.option)}
      </div>
    );
  }),
}));

import ChartRenderer from "../components/chat/ChartRenderer";
import { useThemeStore } from "../stores/themeStore";

const createObjectUrl = vi.fn();
const revokeObjectUrl = vi.fn();
const anchorClick = vi.fn();

// jsdom 不实现 URL.createObjectURL / revokeObjectURL 的完整下载语义，且 anchor.click 不会真正导航。
// 用 defineProperty 注入 spy，与 MessageItem.test.tsx 的 navigator.clipboard 同模式。
function mockBlobDownload() {
  Object.defineProperty(URL, "createObjectURL", {
    configurable: true,
    value: createObjectUrl,
  });
  Object.defineProperty(URL, "revokeObjectURL", {
    configurable: true,
    value: revokeObjectUrl,
  });
  Object.defineProperty(HTMLAnchorElement.prototype, "click", {
    configurable: true,
    value: anchorClick,
  });
}

// jsdom 的 Blob 未实现 .text()/.arrayBuffer()，用 FileReader 读取（真实定时器下可用）。
function readBlobText(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(blob);
  });
}

function readBlobBytes(blob: Blob): Promise<Uint8Array> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(new Uint8Array(reader.result as ArrayBuffer));
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(blob);
  });
}

describe("ChartRenderer", () => {
  beforeEach(() => {
    createObjectUrl.mockReset().mockReturnValue("blob:mock");
    revokeObjectUrl.mockReset();
    anchorClick.mockReset();
    echartsInstance.getDataURL.mockReset().mockReturnValue("data:image/png;base64,x");
    echartsInstance.resize.mockReset();
    renderChartPngMock.mockReset().mockResolvedValue("data:image/png;base64,iVBORw0KGgoAAAANSUhEUg==");
    mockBlobDownload();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("TABLE 类型渲染 antd 表格", () => {
    render(
      <ChartRenderer
        chartType="table"
        chartOption={{ columns: ["A", "B"] }}
        data={[
          { A: 1, B: "x" },
          { A: 2, B: "y" },
        ]}
      />
    );
    expect(screen.getByText("A")).toBeInTheDocument();
    expect(screen.getByText("x")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
  });

  it("BAR 类型渲染 echarts 组件并透传 option", () => {
    render(<ChartRenderer chartType="bar" chartOption={{ series: [{ type: "bar" }] }} />);
    const mock = screen.getByTestId("echarts-mock");
    expect(mock).toBeInTheDocument();
    expect(mock.textContent).toContain("bar");
  });

  it("横向条形图按类别数增高（30 类 → 936px）", () => {
    render(
      <ChartRenderer
        chartType="hbar"
        chartOption={{
          yAxis: {
            type: "category",
            data: Array.from({ length: 30 }, (_, i) => `S${i}`),
          },
          xAxis: { type: "value" },
          series: [{ type: "bar", data: 30 }],
        }}
      />
    );

    expect(screen.getByTestId("echarts-mock").getAttribute("data-height")).toBe("936");
  });

  it("无类型时渲染为空", () => {
    const { container } = render(<ChartRenderer />);
    expect(container).toBeEmptyDOMElement();
  });

  // ===== KPI 指标卡（决策 7）：不是 ECharts，走 KpiCard =====

  it("KPI 类型渲染指标卡而不是 ECharts 画布", () => {
    const { container } = render(
      <ChartRenderer
        chartType="kpi"
        chartOption={{ kpi: { label: "供应商及时交货率", value: 0.954, unit: "%", delta: null } }}
      />
    );

    expect(screen.getByText("供应商及时交货率")).toBeInTheDocument();
    // antd Statistic 把整数位与小数位拆成两个 span，整体文本要读容器
    expect(container.textContent).toContain("0.954");
    expect(screen.getByText("%")).toBeInTheDocument();
    // 没有 echarts 节点 —— KPI 走 ECharts 会渲染出一张空画布
    expect(screen.queryByTestId("echarts-mock")).toBeNull();
  });

  it("KPI 承前端主题色（服务端不发颜色）", () => {
    const { container } = render(
      <ChartRenderer
        chartType="kpi"
        chartOption={{ kpi: { label: "收货量", value: 9812, unit: null, delta: null } }}
      />
    );

    // valueStyle 落在 .ant-statistic-content 上；antd 默认把数值按千分位格式化
    expect(container.textContent).toContain("9,812");
    const content = container.querySelector<HTMLElement>(".ant-statistic-content");
    expect(content).not.toBeNull();
    // LIGHT_TOKEN.colorPrimary（默认非暗色）—— 颜色只可能来自前端 token
    expect(content?.style.color).toBe("rgb(49, 107, 186)");
  });

  it("KPI 无负载（后端降级为不发卡）时整块不渲染", () => {
    const { container } = render(<ChartRenderer chartType="kpi" chartOption={{ kpi: null }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("KPI 的 delta 为空时不渲染涨跌行（一期恒 null）", () => {
    render(
      <ChartRenderer
        chartType="kpi"
        chartOption={{ kpi: { label: "收货量", value: 9812, unit: null, delta: null } }}
      />
    );

    expect(screen.queryByText("+undefined")).toBeNull();
  });



  it("表格渲染「导出 CSV」按钮，点击导出当前展示数据", async () => {
    render(
      <ChartRenderer
        chartType="table"
        data={[
          { 物料: "A", 数量: 1 },
          { 物料: "B,2", 数量: 2 },
        ]}
      />
    );
    // 图标 SVG 带 aria-label="download"，按钮可访问名称为 "download 导出 CSV"，用子串匹配
    fireEvent.click(screen.getByRole("button", { name: /导出 CSV/ }));

    expect(createObjectUrl).toHaveBeenCalledTimes(1);
    const blob = createObjectUrl.mock.calls[0][0] as Blob;
    expect(blob.type).toBe("text/csv;charset=utf-8");
    // BOM 前缀由 exportCsv.test.ts 的 toCsv 单测覆盖；FileReader.readAsText 解码时会剥离 BOM
    const content = await readBlobText(blob);
    expect(content).toContain("物料,数量\r\nA,1");
    expect(content).toContain('"B,2",2');

    // 触发下载的 anchor 使用固定文件名 result.csv
    // （downloadBlob 点击后即从 DOM 移除，改从 click 调用的 this 捕获实例）
    const anchor = anchorClick.mock.instances[0] as HTMLAnchorElement | undefined;
    expect(anchor).toBeDefined();
    expect(anchor?.getAttribute("download")).toBe("result.csv");
    expect(anchor?.getAttribute("href")).toBe("blob:mock");
    expect(anchorClick).toHaveBeenCalled();
  });

  it("导出 PNG 走离屏渲染：以原始 chartOption 调用，下载解码后的 PNG 字节", async () => {
    const chartOption = { series: [{ type: "bar", data: [1] }] };
    render(<ChartRenderer chartType="bar" chartOption={chartOption} />);
    fireEvent.click(screen.getByRole("button", { name: /导出 PNG/ }));

    await waitFor(() => expect(createObjectUrl).toHaveBeenCalledTimes(1));

    // 传的是**原始结构**（服务端 JSON），不带任何主题注入 —— 亮色口径在离屏渲染内部完成
    expect(renderChartPngMock).toHaveBeenCalledWith(chartOption);
    // 不再从在线实例取图：暗色在线实例直接 getDataURL 会得到白底白字
    expect(echartsInstance.getDataURL).not.toHaveBeenCalled();

    const blob = createObjectUrl.mock.calls[0][0] as Blob;
    expect(blob.type).toBe("image/png");
    // 回归钉：base64 字符串曾原样写进 .png（打不开）；现在必须是解码后的 PNG 魔数
    const bytes = await readBlobBytes(blob);
    expect(Array.from(bytes.slice(0, 4))).toEqual([0x89, 0x50, 0x4e, 0x47]);

    const anchor = anchorClick.mock.instances[0] as HTMLAnchorElement | undefined;
    expect(anchor?.getAttribute("download")).toBe("chart.png");
    expect(anchorClick).toHaveBeenCalled();
  });

  it("暗色模式下导出仍传原始结构（不把暗色注入烤进 PNG）", async () => {
    const chartOption = { series: [{ type: "bar" }] };
    useThemeStore.setState({ isDark: true });

    render(<ChartRenderer chartType="bar" chartOption={chartOption} />);
    fireEvent.click(screen.getByRole("button", { name: /导出 PNG/ }));
    await waitFor(() => expect(createObjectUrl).toHaveBeenCalledTimes(1));

    expect(renderChartPngMock).toHaveBeenCalledWith(chartOption);
    expect(renderChartPngMock).toHaveBeenCalledTimes(1);
  });

  it("离屏渲染返回 null（渲染失败）时 message.error 提示", async () => {
    const errorSpy = vi.spyOn(message, "error").mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    renderChartPngMock.mockResolvedValue(null);

    render(<ChartRenderer chartType="bar" chartOption={{ series: [{ type: "bar" }] }} />);
    fireEvent.click(screen.getByRole("button", { name: /导出 PNG/ }));

    await waitFor(() => expect(errorSpy).toHaveBeenCalled());
    expect(createObjectUrl).not.toHaveBeenCalled();
    errorSpy.mockRestore();
  });

  // ===== ResizeObserver（侧栏开合只改 flex 宽度，不触发 window resize）=====

  it("容器尺寸变化时调用实例 resize 重绘", () => {
    installResizeObserver();
    render(<ChartRenderer chartType="bar" chartOption={{ series: [{ type: "bar" }] }} />);

    const container = screen.getByTestId("chart-container");
    Object.defineProperty(container, "clientWidth", { configurable: true, value: 400 });
    const observer = ResizeObserverMock.instances[0];
    expect(observer.observe).toHaveBeenCalledWith(container);

    observer.callback([], observer as unknown as ResizeObserver);
    expect(echartsInstance.resize).toHaveBeenCalledTimes(1);
  });

  it("宽度为 0 的回调被忽略（侧栏收起瞬间的过渡尺寸不重绘）", () => {
    installResizeObserver();
    render(<ChartRenderer chartType="bar" chartOption={{ series: [{ type: "bar" }] }} />);

    const container = screen.getByTestId("chart-container");
    Object.defineProperty(container, "clientWidth", { configurable: true, value: 0 });
    const observer = ResizeObserverMock.instances[0];

    observer.callback([], observer as unknown as ResizeObserver);
    expect(echartsInstance.resize).not.toHaveBeenCalled();
  });

  it("卸载时 disconnect，不留观察器", () => {
    installResizeObserver();
    const { unmount } = render(
      <ChartRenderer chartType="bar" chartOption={{ series: [{ type: "bar" }] }} />
    );

    const observer = ResizeObserverMock.instances[0];
    unmount();
    expect(observer.disconnect).toHaveBeenCalledTimes(1);
  });

  it("环境无 ResizeObserver API 时不抛错", () => {
    // 不 stub —— jsdom 默认没有 ResizeObserver
    expect(() =>
      render(<ChartRenderer chartType="bar" chartOption={{ series: [{ type: "bar" }] }} />)
    ).not.toThrow();
    expect(screen.getByTestId("echarts-mock")).toBeInTheDocument();
  });

  it("无内容（无 chartType / data 为空）时不渲染导出按钮", () => {
    const { container } = render(<ChartRenderer />);
    expect(container).toBeEmptyDOMElement();

    render(<ChartRenderer chartType="table" data={null} />);
    expect(screen.queryByRole("button", { name: /导出/ })).toBeNull();
  });

  it("导出 CSV 失败时 message.error 提示", () => {
    const errorSpy = vi.spyOn(message, "error").mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    // createObjectURL 抛错以触发 catch 分支
    createObjectUrl.mockImplementation(() => {
      throw new Error("download failed");
    });
    render(
      <ChartRenderer
        chartType="table"
        data={[{ A: 1 }]}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: /导出 CSV/ }));
    expect(errorSpy).toHaveBeenCalledWith(expect.stringContaining("download failed"));
    errorSpy.mockRestore();
  });

  it("导出 PNG 失败时 message.error 提示（离屏渲染抛错）", async () => {
    const errorSpy = vi.spyOn(message, "error").mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    renderChartPngMock.mockRejectedValue(new Error("offscreen render failed"));

    render(<ChartRenderer chartType="bar" chartOption={{ series: [{ type: "bar" }] }} />);
    fireEvent.click(screen.getByRole("button", { name: /导出 PNG/ }));

    await waitFor(() =>
      expect(errorSpy).toHaveBeenCalledWith(expect.stringContaining("offscreen render failed"))
    );
    errorSpy.mockRestore();
  });

  // ===== 表格负载自取自足（多步每步不铺全量 data）=====

  it("调用方没传 data 时，表格用 chartOption 里的 rows 渲染", () => {
    render(
      <ChartRenderer
        chartType="table"
        chartOption={{
          columns: ["供应商", "数量"],
          rows: [{ 供应商: "甲", 数量: 7 }],
        }}
      />
    );

    expect(screen.getByText("甲")).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
  });

  it("rows 为空但 columns 已声明时仍渲染表头（列取自负载而非首行推断）", () => {
    render(<ChartRenderer chartType="table" chartOption={{ columns: ["供应商"], rows: [] }} />);

    expect(screen.getByText("供应商")).toBeInTheDocument();
  });

  it("调用方传了 data 时以 data 为准（负载 rows 只作降级）", () => {
    render(
      <ChartRenderer
        chartType="table"
        chartOption={{ columns: ["A"], rows: [{ A: "来自负载" }] }}
        data={[{ A: "来自 data" }]}
      />
    );

    expect(screen.getByText("来自 data")).toBeInTheDocument();
    expect(screen.queryByText("来自负载")).toBeNull();
  });

  // ===== 截断披露（0105 落库截行）=====
  // 后端只留前 N 行并打 `truncated: true`（`chat_chart_persist`）。不告知的话，
  // 历史回放里这张表看起来就是完整结果，连「导出 CSV」导出的也是截断份 ——
  // 后端 PDF 已经如实标注，前端这一侧不能假装是全部。

  it("负载带 truncated 标记时，表格下方如实标注只显示了前几行", () => {
    render(
      <ChartRenderer
        chartType="table"
        chartOption={{
          columns: ["A"],
          rows: [{ A: 1 }, { A: 2 }],
          truncated: true,
        }}
      />
    );

    expect(screen.getByText(/表格仅显示前 2 行/)).toBeInTheDocument();
  });

  it("负载没有 truncated 标记时不出截断提示（反向守卫：不能无脑加）", () => {
    render(
      <ChartRenderer
        chartType="table"
        chartOption={{ columns: ["A"], rows: [{ A: 1 }, { A: 2 }] }}
      />
    );

    // 先证明表体真的渲染了行 —— 否则「没有提示」可能只是整块没渲染
    // （getByText("1") 会同时命中分页器的页码，所以读表体容器）
    expect(document.querySelector(".ant-table-tbody")?.textContent).toContain("1");
    expect(screen.queryByText(/表格仅显示前/)).toBeNull();
    expect(screen.queryByText(/原始结果更长/)).toBeNull();
  });

  // ===== KPI 的导出按钮（KPI 不是 ECharts，没有 PNG 可导）=====

  it("KPI 卡出「导出 CSV」按钮，不出 PNG 按钮", () => {
    render(
      <ChartRenderer
        chartType="kpi"
        chartOption={{ kpi: { label: "收货量", value: 9812, unit: null, delta: null } }}
        data={[{ label: "收货量", value: 9812 }]}
      />
    );

    expect(screen.getByRole("button", { name: /导出 CSV/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /导出 PNG/ })).toBeNull();
  });

  it("KPI 点「导出 CSV」导出的是底层数据行", async () => {
    render(
      <ChartRenderer
        chartType="kpi"
        chartOption={{ kpi: { label: "收货量", value: 9812, unit: null, delta: null } }}
        data={[{ 指标: "收货量", 数值: 9812 }]}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /导出 CSV/ }));

    expect(createObjectUrl).toHaveBeenCalledTimes(1);
    const blob = createObjectUrl.mock.calls[0][0] as Blob;
    expect(await readBlobText(blob)).toContain("指标,数值\r\n收货量,9812");
  });

  // ===== 可视化输出策略（Task 8）：折叠数据表 + rationale 说明行 =====

  it("图形类渲染图 + 折叠数据表 + rationale 说明行（默认折叠，展开见明细）", () => {
    render(
      <ChartRenderer
        chartType="bar"
        chartOption={{ series: [{ type: "bar", data: [1, 2] }] }}
        tableOption={{
          columns: ["供应商", "数量"],
          rows: [{ 供应商: "甲", 数量: 7 }],
        }}
        visualRationale={{ code: "R12_CATEGORY_BAR", params: {} }}
      />
    );

    // 图
    expect(screen.getByTestId("echarts-mock")).toBeInTheDocument();
    // 折叠面板标签存在
    expect(screen.getByText("数据表")).toBeInTheDocument();
    // rationale 说明行
    expect(screen.getByText("单维度对比，以柱状图呈现，附数据表")).toBeInTheDocument();
    // 默认折叠：表体内容未挂载
    expect(screen.queryByText("甲")).toBeNull();
    // 展开后可见表格行
    fireEvent.click(screen.getByText("数据表"));
    expect(screen.getByText("甲")).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
  });

  it("TABLE 形态不重复出表（无折叠面板），rationale 行照常渲染", () => {
    render(
      <ChartRenderer
        chartType="table"
        chartOption={{ columns: ["A"], rows: [{ A: "x" }] }}
        visualRationale={{ code: "R13_RAW_DETAIL_TABLE", params: {} }}
      />
    );

    expect(screen.getByText("A")).toBeInTheDocument();
    expect(screen.getByText("x")).toBeInTheDocument();
    // TABLE 的表已在主区，不再出「数据表」折叠面板
    expect(screen.queryByText("数据表")).toBeNull();
    expect(screen.getByText("明细清单（无聚合），以表格呈现，不生成图表")).toBeInTheDocument();
  });

  it("KPI 形态渲染指标卡 + rationale 行（无折叠表）", () => {
    render(
      <ChartRenderer
        chartType="kpi"
        chartOption={{ kpi: { label: "收货量", value: 9812, unit: null, delta: null } }}
        visualRationale={{ code: "R01_SINGLE_VALUE_KPI", params: {} }}
      />
    );

    expect(screen.getByText("收货量")).toBeInTheDocument();
    expect(screen.queryByText("数据表")).toBeNull();
    expect(screen.getByText("单一聚合值，以指标卡呈现")).toBeInTheDocument();
  });

  it("rationale 带 rows 时插值渲染数字", () => {
    render(
      <ChartRenderer
        chartType="donut"
        chartOption={{ series: [{ type: "pie" }] }}
        tableOption={{ columns: ["A"], rows: [{ A: 1 }] }}
        visualRationale={{ code: "R02_SHARE_DONUT", params: { rows: 3 } }}
      />
    );

    expect(screen.getByText("占比数据（3 项），以环形图呈现，附数据表")).toBeInTheDocument();
  });

  it("DEGRADE_SPEC_INVALID 的 kind 本地化为中文图型名（不是裸枚举 bar）", () => {
    render(
      <ChartRenderer
        chartType="table"
        chartOption={{ columns: ["A"], rows: [{ A: 1 }] }}
        visualRationale={{ code: "DEGRADE_SPEC_INVALID", params: { kind: "bar" } }}
      />
    );

    expect(screen.getByText("数据结构不满足柱状图的绘图要求，降级为表格")).toBeInTheDocument();
  });

  it("未知 code 显示 code 原文不炸（i18n 缺 key 回退）", () => {
    render(
      <ChartRenderer
        chartType="table"
        chartOption={{ columns: ["A"], rows: [{ A: 1 }] }}
        visualRationale={{ code: "R99_FUTURE_RULE", params: {} }}
      />
    );

    expect(screen.getByText("R99_FUTURE_RULE")).toBeInTheDocument();
  });

  it("图形类无 tableOption 时不渲染折叠数据表（守卫）", () => {
    render(
      <ChartRenderer
        chartType="bar"
        chartOption={{ series: [{ type: "bar" }] }}
        visualRationale={{ code: "R12_CATEGORY_BAR", params: {} }}
      />
    );

    expect(screen.getByTestId("echarts-mock")).toBeInTheDocument();
    expect(screen.queryByText("数据表")).toBeNull();
  });

  it("无 rationale 时不渲染说明行", () => {
    render(<ChartRenderer chartType="table" chartOption={{ columns: ["A"], rows: [{ A: 1 }] }} />);

    expect(screen.queryByText("明细清单（无聚合），以表格呈现，不生成图表")).toBeNull();
  });

  // ===== Top-N 视图（2026-10-31）：默认前 20 + 「其他」，可切回全量 =====

  function topNChartOption() {
    return {
      yAxis: {
        type: "category",
        inverse: true,
        data: Array.from({ length: 25 }, (_, i) => `S${i}`),
      },
      xAxis: { type: "value" },
      series: [{ type: "bar" }],
      topNOption: {
        yAxis: {
          type: "category",
          inverse: true,
          data: [...Array.from({ length: 20 }, (_, i) => `S${i}`), "其他（5 项）"],
        },
        xAxis: { type: "value" },
        series: [{ type: "bar" }],
      },
      topNMeta: { limit: 20, hidden: 5, total: 25 },
    };
  }

  it("有截断视图时默认画前 20 + 其他，并给出「显示全部」入口", () => {
    render(<ChartRenderer chartType="hbar" chartOption={topNChartOption()} />);

    const option = JSON.parse(screen.getByTestId("echarts-mock").textContent ?? "{}");
    expect(option.yAxis.data).toHaveLength(21);
    expect(option.yAxis.data[20]).toBe("其他（5 项）");
    expect(option.yAxis.data).not.toContain("S24"); // 全量才有的尾类目
    expect(screen.getByRole("button", { name: /显示全部 25 项/ })).toBeInTheDocument();
  });

  it("点「显示全部」切到全量，入口变成「只看前 20 项」", () => {
    render(<ChartRenderer chartType="hbar" chartOption={topNChartOption()} />);

    fireEvent.click(screen.getByRole("button", { name: /显示全部 25 项/ }));

    const option = JSON.parse(screen.getByTestId("echarts-mock").textContent ?? "{}");
    expect(option.yAxis.data).toHaveLength(25);
    expect(option.yAxis.data).toContain("S24");
    expect(option.yAxis.data).not.toContain("其他（5 项）");
    expect(screen.getByRole("button", { name: /只看前 20 项/ })).toBeInTheDocument();
  });

  it("高度跟随当前视图（21 类 684 → 25 类 796）", () => {
    render(<ChartRenderer chartType="hbar" chartOption={topNChartOption()} />);

    expect(screen.getByTestId("echarts-mock").getAttribute("data-height")).toBe("684");

    fireEvent.click(screen.getByRole("button", { name: /显示全部 25 项/ }));

    expect(screen.getByTestId("echarts-mock").getAttribute("data-height")).toBe("796");
  });

  it("无截断视图时不出切换按钮（反向守卫）", () => {
    render(
      <ChartRenderer
        chartType="hbar"
        chartOption={{
          yAxis: { type: "category", data: ["A", "B"] },
          xAxis: { type: "value" },
          series: [{ type: "bar" }],
        }}
      />
    );

    expect(screen.queryByRole("button", { name: /显示全部/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /只看前/ })).toBeNull();
  });

  it("导出 PNG 用当前显示的视图（默认截断，切全量后跟全量）", async () => {
    const option = topNChartOption();
    render(<ChartRenderer chartType="hbar" chartOption={option} />);

    fireEvent.click(screen.getByRole("button", { name: /导出 PNG/ }));
    await waitFor(() => expect(renderChartPngMock).toHaveBeenCalledTimes(1));

    const first = renderChartPngMock.mock.calls[0][0] as { yAxis: { data: string[] } };
    expect(first.yAxis.data).toHaveLength(21);
    expect(first.yAxis.data[20]).toBe("其他（5 项）");

    fireEvent.click(screen.getByRole("button", { name: /显示全部 25 项/ }));
    fireEvent.click(screen.getByRole("button", { name: /导出 PNG/ }));
    await waitFor(() => expect(renderChartPngMock).toHaveBeenCalledTimes(2));

    const second = renderChartPngMock.mock.calls[1][0] as { yAxis: { data: string[] } };
    expect(second.yAxis.data).toHaveLength(25);
    expect(second.yAxis.data).toContain("S24");
  });

  it("TABLE 表头用 columnLabels 的中文名，缺键回落原始列名", () => {
    render(
      <ChartRenderer
        chartType="table"
        chartOption={{
          columns: ["rcv_qty", "supplier_code"],
          rows: [{ rcv_qty: 1, supplier_code: "B130" }],
          columnLabels: { rcv_qty: "收货数量（件）" },
        }}
      />
    );
    expect(screen.getByText("收货数量（件）")).toBeInTheDocument();
    expect(screen.getByText("supplier_code")).toBeInTheDocument();
    expect(screen.queryByText("rcv_qty")).not.toBeInTheDocument();
  });
});
