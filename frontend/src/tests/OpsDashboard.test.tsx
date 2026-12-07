/** 批 5c T7：运行看板页渲染与交互。
 *
 * 覆盖：
 * 1) 队列 active 数 + 耗时表（五段）；
 * 2) severity Tag（ok/warn/...）；
 * 3) dataNotes 为空不渲染、非空渲染提示；
 * 4) windowHours Select 切换 ⇒ 以新参数重新 fetch；
 * 5) 403 ⇒ 行内可行动错误（需要管理员权限）；
 * 6) 比例/分位为 null ⇒ 「—」，recall=null ⇒ 空态。
 *
 * 形态照 `ContractClauseReview.test.tsx`：mock api 模块 + I18nextProvider +
 * ConfigProvider（antd Table/Select 依赖 locale 上下文）。
 */
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n/i18n";
import { enUS as enUSResources, zhCN as zhCNResources } from "../i18n";
import OpsDashboardPage from "../pages/OpsDashboardPage";
import {
  OPS_POLL_INTERVAL_MS,
  useOpsDashboardPolling,
} from "../components/ops/useOpsDashboardPolling";
import type { OpsDashboardSummary } from "../types/opsDashboard";

const api = vi.hoisted(() => ({
  fetchOpsDashboardSummary: vi.fn(),
}));
vi.mock("../api/opsDashboard", () => api);

/** 与 T6 契约一致的最小汇总响应；需要覆盖的字段在用例里改。 */
function makeSummary(
  overrides: Partial<OpsDashboardSummary> = {},
): OpsDashboardSummary {
  return {
    generatedAt: "2026-12-05T00:00:00Z",
    window: { hours: 24, since: "2026-12-04T00:00:00Z", until: "2026-12-05T00:00:00Z" },
    severity: { queue: "ok", failure: "warn", recall: "ok" },
    queue: {
      active: 2,
      byState: { QUEUED: 2, LEASED: 0, RUNNING: 0 },
      oldestQueuedSeconds: 30,
      byStage: [
        {
          stage: "parse",
          kind: "document",
          queued: 2,
          leased: 0,
          running: 0,
          active: 2,
          oldestQueuedSeconds: 30,
        },
      ],
      waitByStageKind: [],
    },
    timing: {
      queueWait: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
      parse: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
      index: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
      jobTotal: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
      endToEnd: { sampleCount: 0, avgMs: null, p50Ms: null, p95Ms: null, maxMs: null },
    },
    failures: { byStage: [], byErrorCode: [], runLevel: { parse: [], index: [] } },
    review: {
      blocks: { reviewed: 0, total: 0, rate: null, byStatus: {} },
      clauseCandidates: {
        reviewed: 0,
        total: 0,
        rate: null,
        accepted: 0,
        acceptanceRate: null,
        byStatus: {},
      },
      workInstruction: {
        graphicRelations: { reviewed: 0, total: 0, rate: null },
        graphicEvidence: { reviewed: 0, total: 0, rate: null },
        workbookIssues: { reviewed: 0, total: 0, rate: null },
      },
    },
    evidence: {
      documents: { applicable: 0, withAccepted: 0, aiReady: 0, rate: null },
      clauses: { accepted: 0, reviewed: 0, rate: null },
    },
    recall: null,
    dataNotes: [],
    ...overrides,
  };
}

function renderPage() {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <OpsDashboardPage />
      </ConfigProvider>
    </I18nextProvider>,
  );
}

/** 打开 antd Select 下拉并点中某个选项（项目既定模式：mouseDown .ant-select-selector）。 */
async function pickSelectOption(currentLabel: string, optionText: string) {
  const anchor = screen.getByText(currentLabel).closest(".ant-select") as HTMLElement;
  fireEvent.mouseDown(anchor.querySelector(".ant-select-selector") as HTMLElement);
  const option = await screen.findByText(optionText, {
    selector: ".ant-select-item-option-content",
  });
  fireEvent.click(option);
}

/** 摊平嵌套字典为点分键集合，用于中英键集一致性断言。 */
function collectKeys(value: object, prefix = ""): string[] {
  return Object.entries(value).flatMap(([key, child]) => {
    const path = prefix === "" ? key : `${prefix}.${key}`;
    return typeof child === "object" && child !== null ? collectKeys(child, path) : [path];
  });
}

describe("opsDashboard i18n", () => {
  it("中英键集一致，且菜单键存在", () => {
    expect(collectKeys(enUSResources.opsDashboard).sort()).toEqual(
      collectKeys(zhCNResources.opsDashboard).sort(),
    );
    expect(zhCNResources.menu.item.opsDashboard).toBeTruthy();
    expect(enUSResources.menu.item.opsDashboard).toBeTruthy();
  });
});

describe("useOpsDashboardPolling（setTimeout 链）", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("响应 pending 时不再发起第二次请求，完成后才排下一次", async () => {
    let resolveFirst!: () => void;
    const load = vi.fn(
      () => new Promise<void>((resolve) => {
        resolveFirst = resolve;
      }),
    );

    renderHook(() => useOpsDashboardPolling(load));

    // 首个 tick 在挂载时立即发起（load 同步被调用）。
    expect(load).toHaveBeenCalledTimes(1);

    // 请求未完成时推进两个轮询间隔：setTimeout 链尚未排下一次 ⇒ 仍只有 1 次。
    await act(async () => {
      await vi.advanceTimersByTimeAsync(OPS_POLL_INTERVAL_MS * 2);
    });
    expect(load).toHaveBeenCalledTimes(1);

    // 首个请求完成后才排下一次；再推进一个间隔 ⇒ 第 2 次。
    await act(async () => {
      resolveFirst();
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(OPS_POLL_INTERVAL_MS);
    });
    expect(load).toHaveBeenCalledTimes(2);
  });
});

describe("OpsDashboardPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.fetchOpsDashboardSummary.mockResolvedValue(makeSummary());
  });

  it("渲染队列 active 数与耗时表，并以默认 24h 请求", async () => {
    renderPage();

    await waitFor(() => expect(screen.getByTestId("ops-queue-active")).toBeTruthy());
    expect(screen.getByTestId("ops-queue-active").textContent).toContain("2");
    // 耗时表固定五行（样本为 0 也保留行标签）
    expect(screen.getByText("队列等待")).toBeTruthy();
    expect(screen.getByText("端到端")).toBeTruthy();
    expect(api.fetchOpsDashboardSummary).toHaveBeenCalledWith({ windowHours: 24 });
  });

  it("severity Tag 渲染后端等级文案", async () => {
    renderPage();

    await waitFor(() => expect(screen.getByTestId("ops-severity-failure")).toBeTruthy());
    expect(screen.getByTestId("ops-severity-queue").textContent).toContain("正常");
    expect(screen.getByTestId("ops-severity-failure").textContent).toContain("警告");
    expect(screen.getByTestId("ops-severity-recall").textContent).toContain("正常");
  });

  it("dataNotes 为空不渲染提示区", async () => {
    renderPage();

    await waitFor(() => expect(screen.getByTestId("ops-queue-active")).toBeTruthy());
    expect(screen.queryByTestId("ops-data-notes")).toBeNull();
  });

  it("dataNotes 非空渲染词表文案与计数", async () => {
    api.fetchOpsDashboardSummary.mockResolvedValue(
      makeSummary({
        dataNotes: [{ code: "LEGACY_QUEUE_WAIT_MISSING", count: 3 }],
      }),
    );

    renderPage();

    await waitFor(() => expect(screen.getByTestId("ops-data-notes")).toBeTruthy());
    expect(screen.getByTestId("ops-data-notes").textContent).toContain("3");
    expect(screen.getByTestId("ops-data-notes").textContent).toContain(
      "历史任务缺少领取时间",
    );
  });

  it("windowHours Select 切换后以新窗口重新 fetch", async () => {
    renderPage();

    await waitFor(() => expect(screen.getByTestId("ops-queue-active")).toBeTruthy());
    await pickSelectOption("24 小时", "7 天");

    await waitFor(() =>
      expect(api.fetchOpsDashboardSummary).toHaveBeenLastCalledWith({
        windowHours: 168,
      }),
    );
  });

  it("403 ⇒ 显示可行动的管理员权限错误", async () => {
    api.fetchOpsDashboardSummary.mockRejectedValue({ status: 403 });

    renderPage();

    await waitFor(() => expect(screen.getByText("需要管理员权限")).toBeTruthy());
  });

  it("全零汇总 ⇒ 页面级真空态（不再渲染概览卡）", async () => {
    api.fetchOpsDashboardSummary.mockResolvedValue(
      makeSummary({
        severity: { queue: "unknown", failure: "unknown", recall: "unknown" },
        queue: {
          active: 0,
          byState: {},
          oldestQueuedSeconds: null,
          byStage: [],
          waitByStageKind: [],
        },
      }),
    );

    renderPage();

    await waitFor(() => expect(screen.getByTestId("ops-empty")).toBeTruthy());
    expect(screen.queryByTestId("ops-queue-active")).toBeNull();
  });

  it("比例/分位为 null 显示「—」，recall=null 显示空态", async () => {
    renderPage();

    await waitFor(() => expect(screen.getByTestId("ops-queue-active")).toBeTruthy());
    expect(screen.getAllByText("—").length).toBeGreaterThan(0);
    expect(screen.getByText("暂无检索评测快照")).toBeTruthy();
  });
});
