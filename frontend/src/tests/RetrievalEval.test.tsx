/**
 * A5 检索评估只读页（列表 / 详情抽屉 / 两次运行对比）。
 *
 * 覆盖 5 个用例：
 * 1) 列表渲染 git_sha + 五项指标百分比 + 通过/未达标标签（null 指标显示「—」）
 * 2) 详情抽屉标题走 i18n（不是裸 key）、未达标指标实际值用失败色、列出失败用例 id
 * 3) 勾选两行 → 按 runAt 归一 a=旧 / b=新，「对比运行」显示五项 delta 及真实颜色
 * 4) 空态
 * 5) 加载失败提示
 *
 * 另含 i18n 契约：zh-CN / en-US 的 retrievalEval 键集合一致 + drawer 标题键存在
 *（防止缺失 key 时用户看到裸 `retrievalEval.detailTitle`）。
 *
 * 与 `ResearchHistoryPage.test.tsx` 同款：整模块 mock API 层，
 * 断言页面调用参数与渲染结果（不发真实 HTTP）。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import antdZhCN from "antd/locale/zh_CN";
import { MemoryRouter } from "react-router-dom";

const apiMock = vi.hoisted(() => ({
  listRetrievalEvals: vi.fn(),
  getRetrievalEval: vi.fn(),
  compareRetrievalEvals: vi.fn(),
}));

vi.mock("../api/retrievalEval", () => apiMock);

import RetrievalEvalPage from "../pages/RetrievalEvalPage";
import { enUS as enDict, zhCN as zhDict } from "../i18n";

// ---------------------------------------------------------------------------
// fixtures
// ---------------------------------------------------------------------------

/** 失败色 / delta 色的 jsdom 归一化 RGB（实现里用十六进制）。 */
const RED_RGB = "rgb(207, 19, 34)"; // #cf1322
const GREEN_RGB = "rgb(56, 158, 13)"; // #389e0d
const GRAY_RGB = "rgb(140, 140, 140)"; // #8c8c8c

const METRICS_PASS = {
  hitAt3: 0.9,
  hitAt5: 0.95,
  mrr: 0.8,
  pageHitRate: 0.75,
  negativeRejectRate: null,
  sampleCount: 40,
};

const METRICS_FAIL = {
  hitAt3: 0.5,
  hitAt5: 0.6,
  mrr: 0.4,
  pageHitRate: null,
  negativeRejectRate: 0.5,
  sampleCount: 40,
};

const RUN_PASS = {
  id: 2,
  runAt: "2026-11-29T10:00:00+00:00",
  goldenVersion: 7,
  gitSha: "abc2222",
  caseCount: 50,
  corpusDocCount: 12,
  metrics: METRICS_PASS,
  passed: true,
  durationMs: 12345,
};

const RUN_FAIL = {
  id: 1,
  runAt: "2026-11-28T10:00:00+00:00",
  goldenVersion: 6,
  gitSha: "abc1111",
  caseCount: 50,
  corpusDocCount: 12,
  metrics: METRICS_FAIL,
  passed: false,
  durationMs: 13500,
};

const FAIL_DETAIL = {
  ...RUN_FAIL,
  failures: {
    metrics: { hitAt3: { value: 0.5, threshold: 0.8 } },
    cases: [
      {
        id: "CASE-01",
        type: "single",
        question: "供应商 A 的资质如何",
        negative: false,
        expectedDocuments: ["DOC-EVAL-001"],
        returnedDocuments: ["DOC-EVAL-009"],
      },
    ],
  },
};

function renderPage() {
  render(
    <ConfigProvider locale={antdZhCN}>
      <MemoryRouter initialEntries={["/retrieval-evals"]}>
        <RetrievalEvalPage />
      </MemoryRouter>
    </ConfigProvider>,
  );
}

/** 收集对象的叶子键路径（用于 zh/en 键集合对齐断言）。 */
function leafKeys(value: object, prefix = ""): string[] {
  return Object.entries(value as Record<string, unknown>).flatMap(([key, child]) => {
    const path = prefix ? `${prefix}.${key}` : key;
    return typeof child === "object" && child !== null
      ? leafKeys(child, path)
      : [path];
  });
}

beforeEach(() => {
  apiMock.listRetrievalEvals.mockReset();
  apiMock.getRetrievalEval.mockReset();
  apiMock.compareRetrievalEvals.mockReset();
});

// ---------------------------------------------------------------------------
// 1) 列表
// ---------------------------------------------------------------------------

describe("检索评估页", () => {
  it("列表渲染 git_sha、指标百分比与通过/未达标标签（null 指标显示「—」）", async () => {
    apiMock.listRetrievalEvals.mockResolvedValue([RUN_PASS, RUN_FAIL]);
    renderPage();

    await waitFor(() => expect(screen.getByText("90.00%")).toBeTruthy());
    // F2：git_sha 独立列（不是 goldenVersion 替代）
    expect(screen.getByText("abc2222")).toBeTruthy();
    expect(screen.getByText("abc1111")).toBeTruthy();
    expect(screen.getByText("通过")).toBeTruthy();
    expect(screen.getByText("未达标")).toBeTruthy();
    // negativeRejectRate = null ⇒ 「—」；pageHitRate = null 同理
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(2);
    expect(apiMock.listRetrievalEvals).toHaveBeenCalledTimes(1);
  });

  // -------------------------------------------------------------------------
  // 2) 详情抽屉
  // -------------------------------------------------------------------------

  it("详情抽屉标题走 i18n、未达标指标实际值用失败色并列出失败用例", async () => {
    apiMock.listRetrievalEvals.mockResolvedValue([RUN_FAIL]);
    apiMock.getRetrievalEval.mockResolvedValue(FAIL_DETAIL);
    renderPage();

    await waitFor(() => expect(screen.getAllByText("50.00%").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByRole("button", { name: "查看详情" }));

    const dialog = await screen.findByRole("dialog");
    await waitFor(() => expect(within(dialog).getByText("CASE-01")).toBeTruthy());
    expect(apiMock.getRetrievalEval).toHaveBeenCalledWith(1);

    // F1：标题是翻译文案，不是裸 key
    expect(screen.getByText("运行详情 #1")).toBeTruthy();
    expect(screen.queryByText(/retrievalEval\.detailTitle/)).toBeNull();

    // 未达标指标：门槛 80.00%；实际 50.00% 用失败色（红）
    expect(within(dialog).getByText("80.00%")).toBeTruthy();
    const hitRow = within(dialog).getByText("Hit@3").closest("tr");
    expect(hitRow).toBeTruthy();
    const failedValue = within(hitRow as HTMLElement).getByText("50.00%");
    expect(failedValue.style.color).toBe(RED_RGB);
    expect(within(dialog).getAllByText("未达标").length).toBeGreaterThan(0);
  });

  // -------------------------------------------------------------------------
  // 3) 两次运行对比
  // -------------------------------------------------------------------------

  it("勾选两行后按 runAt 归一 a=旧/b=新，显示五项 delta 及真实颜色", async () => {
    // 列表是 run_at 降序：先勾最新（id=2），再勾更旧（id=1）
    apiMock.listRetrievalEvals.mockResolvedValue([RUN_PASS, RUN_FAIL]);
    apiMock.compareRetrievalEvals.mockResolvedValue({
      a: RUN_FAIL,
      b: RUN_PASS,
      deltas: [
        { metric: "hitAt3", a: 0.5, b: 0.6, delta: 0.1 },
        { metric: "hitAt5", a: 0.6, b: 0.6, delta: 0 },
        { metric: "mrr", a: 0.7, b: 0.6, delta: -0.1 },
        { metric: "pageHitRate", a: null, b: null, delta: null },
        { metric: "negativeRejectRate", a: 0.5, b: 0.55, delta: 0.05 },
      ],
    });
    renderPage();

    await waitFor(() => expect(screen.getByText("通过")).toBeTruthy());

    // F4：未满两行时对比按钮禁用
    const compareButton = screen.getByRole("button", { name: "对比运行" });
    expect(compareButton).toBeDisabled();

    // rowSelection 复选框：第 0 个是表头全选，1/2 为数据行（新→旧）
    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[1]);
    fireEvent.click(checkboxes[2]);
    expect(compareButton).toBeEnabled();
    fireEvent.click(compareButton);

    await waitFor(() => expect(screen.getByText("+10.00%")).toBeTruthy());

    // F3：无论勾选顺序，a 必须是更旧的一次（id=1），b 是更新的（id=2）
    expect(apiMock.compareRetrievalEvals).toHaveBeenCalledWith(1, 2);

    const dialog = await screen.findByRole("dialog");
    // F4：五项指标行齐全
    for (const label of ["Hit@3", "Hit@5", "MRR", "页命中率", "负例拒绝率"]) {
      expect(within(dialog).getByText(label)).toBeTruthy();
    }
    // F4：真实颜色（内联 style），不只是 data-sign
    const up = screen.getByText("+10.00%");
    expect(up.getAttribute("data-sign")).toBe("up");
    expect(up.style.color).toBe(GREEN_RGB);
    const up2 = screen.getByText("+5.00%");
    expect(up2.style.color).toBe(GREEN_RGB);
    const down = screen.getByText("-10.00%");
    expect(down.getAttribute("data-sign")).toBe("down");
    expect(down.style.color).toBe(RED_RGB);
    const flat = screen.getByText("0.00%");
    expect(flat.getAttribute("data-sign")).toBe("flat");
    expect(flat.style.color).toBe(GRAY_RGB);
    // pageHitRate 两侧为 null ⇒ delta 显示「—」（a/b/delta 三处）
    expect(within(dialog).getAllByText("—").length).toBeGreaterThanOrEqual(3);
  });

  // -------------------------------------------------------------------------
  // 4) 空态
  // -------------------------------------------------------------------------

  it("无运行时显示空态", async () => {
    apiMock.listRetrievalEvals.mockResolvedValue([]);
    renderPage();

    await waitFor(() => expect(screen.getByText("暂无评估运行")).toBeTruthy());
  });

  // -------------------------------------------------------------------------
  // 5) 加载失败
  // -------------------------------------------------------------------------

  it("加载失败时展示后端错误文案", async () => {
    apiMock.listRetrievalEvals.mockRejectedValueOnce(new Error("后端不可用"));
    renderPage();

    await waitFor(() => expect(screen.getByText(/后端不可用/)).toBeTruthy());
  });
});

// ---------------------------------------------------------------------------
// i18n 契约（F1 回归：缺失 key 会渲染裸 key，tsc/vitest 默认都抓不到）
// ---------------------------------------------------------------------------

describe("retrievalEval i18n 契约", () => {
  it("zh-CN / en-US 命名空间键集合一致", () => {
    expect(leafKeys(zhDict.retrievalEval).sort()).toEqual(
      leafKeys(enDict.retrievalEval).sort(),
    );
  });

  it("详情抽屉标题键在两个语言文件里都有非空译文", () => {
    expect(zhDict.retrievalEval.detailTitle).toBe("运行详情");
    expect(enDict.retrievalEval.detailTitle).toBe("Run Detail");
  });
});
