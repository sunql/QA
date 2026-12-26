/** CHAT-02 · 明细下钻 / 收藏 / 分析报告 —— 组件测试（V1.5.1 A 线）。
 *
 * 逐条对应 CHAT-02 验收矩阵（可由前端证明的部分）：
 *
 * | 用例 | 场景 | 必须断言 |
 * |---|---|---|
 * | C01 | 点击 60 件 → 明细两行 | 行、合计、单位**逐字来自服务端**；筛选保留 |
 * | C02 | 收藏 A+B 后撤 B | 前端**不缓存结果**：重开由服务端返回新值 |
 * | C03 | 导出 | 只提交**定义**；字节由服务端生成，前端不造数据 |
 * | C04 | 口径不可用 | 显示「不可用」，**不**显示行或零值 |
 * | C05 | 失权（403） | 显示「权限不足」，**不**显示任何明细 |
 * | C08 | 没有下钻目标 | 面板**整块不渲染**（不做空壳按钮） |
 *
 * ⚠️ 断言只覆盖前端职责：**数值不做算术**（不由行数推总量）、
 *   **状态分离**（空 / 不可用 / 失权 / 加载中各有各的呈现）。
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { i18n } from "../../i18n";
import AnswerDrilldownPanel from "../../components/chat/answer/AnswerDrilldownPanel";
import AnswerCard from "../../components/chat/answer/AnswerCard";
import { EMPTY_ANSWER_CARD } from "../../types/answerCard";
import {
  analysisTargetFromChatMessage,
  normalizeChatFilters,
} from "../../utils/analysisTarget";
import { messagePatchFromRunRead } from "../../utils/runReadMessage";
import { V152_RUN_CARDS } from "../../tests/fixtures/v152Chat01RunCards";

const analysisApi = vi.hoisted(() => ({
  drilldownChat: vi.fn(),
  createChatFavorite: vi.fn(),
  listChatFavorites: vi.fn(),
  openChatFavorite: vi.fn(),
  deleteChatFavorite: vi.fn(),
  createChatExport: vi.fn(),
  listChatExports: vi.fn(),
  downloadChatExport: vi.fn(),
  shareChatExport: vi.fn(),
}));
vi.mock("../../api/chatAnalysis", () => analysisApi);

const DRILLDOWN_TARGET = {
  objectCode: "PUR_ORDER_DETAIL",
  metricCode: "OVERDUE_LINES",
  question: "逾期未交多少件",
  executionId: "exec-1",
  filters: {
    orgCodes: ["A"],
    supplierKeys: [],
    materialKeys: [],
    dateFrom: null,
    dateTo: null,
    monthsBack: 12,
    minOverdueDays: null,
    overdueOnly: true,
  },
};

/** 服务端下钻响应（A=2 行 60 件的形状）。 */
function drilldownResponse(overrides: Record<string, unknown> = {}) {
  return {
    state: "READY",
    reason: null,
    detail: null,
    objectCode: "PUR_ORDER_DETAIL",
    metricCode: "OVERDUE_LINES",
    executionId: "exec-1",
    total: 2,
    offset: 0,
    limit: 20,
    nextOffset: null,
    rows: [
      {
        rowKey: "A:PO01:10",
        orgCode: "A",
        poNo: "PO01",
        poLine: "10",
        unit: "件",
        openQty: 30,
        expectedDate: "2026-12-13",
        overdueDays: 1,
      },
      {
        rowKey: "A:PO04:10",
        orgCode: "A",
        poNo: "PO04",
        poLine: "10",
        unit: "件",
        openQty: 30,
        expectedDate: "2026-12-11",
        overdueDays: 3,
      },
    ],
    summary: { overdueLines: 2, overdueQty: 60, unit: "件", mixedUnits: false },
    excludedRows: [],
    filters: DRILLDOWN_TARGET.filters,
    unit: "件",
    mixedUnits: false,
    semanticVersion: null,
    semanticReleaseId: null,
    queryHash: "abc123",
    warnings: [],
    ...overrides,
  };
}

function renderPanel() {
  return render(
    <ConfigProvider locale={zhCN}>
      <I18nextProvider i18n={i18n}>
        <AnswerDrilldownPanel target={DRILLDOWN_TARGET} />
      </I18nextProvider>
    </ConfigProvider>,
  );
}

describe("CHAT-02 明细下钻 / 收藏 / 分析报告", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    analysisApi.createChatFavorite.mockResolvedValue({
      id: 7,
      title: "逾期未交多少件",
      question: "逾期未交多少件",
      objectCode: "PUR_ORDER_DETAIL",
      metricCode: "OVERDUE_LINES",
      filters: DRILLDOWN_TARGET.filters,
      createdAt: null,
      updatedAt: null,
    });
    analysisApi.createChatExport.mockResolvedValue({
      id: 9,
      title: "逾期未交多少件",
      question: "逾期未交多少件",
      format: "excel",
      downloadPath: "/api/v1/chat-analysis/exports/9/download",
      sharePath: null,
      revoked: false,
      snapshot: {
        generatedAt: "2026-12-24T10:00:00+08:00",
        objectCode: "PUR_ORDER_DETAIL",
        metricCode: "OVERDUE_LINES",
        caliber: "组织 A；仅逾期",
        source: "UNIFIED_SEMANTIC_QUERY",
        semanticVersion: null,
        semanticReleaseId: null,
        queryHash: "abc123",
        unit: "件",
        mixedUnits: false,
        totalRows: 2,
        exportedRows: 2,
        truncated: false,
        gaps: [],
      },
      createdAt: null,
    });
    analysisApi.downloadChatExport.mockResolvedValue(new Blob(["x"]));
  });

  it("C01 下钻呈现服务端给的行、合计、单位与筛选（前端不重算）", async () => {
    analysisApi.drilldownChat.mockResolvedValue(drilldownResponse());
    renderPanel();

    fireEvent.click(screen.getByText("查看明细"));

    await waitFor(() => expect(screen.getByTestId("chat-analysis-result")).toBeTruthy());
    // 合计逐字来自服务端（不由两行推算）
    expect(screen.getByTestId("chat-analysis-total").textContent).toContain("2");
    expect(screen.getByTestId("chat-analysis-total").textContent).toContain("件");
    // 筛选保留
    expect(screen.getByTestId("chat-analysis-filters").textContent).toContain("A");
    // 版本未知就显示 unknown（不编造）
    expect(screen.getByTestId("chat-analysis-version").textContent).toContain("unknown");
    // 请求带了执行号与筛选定义
    expect(analysisApi.drilldownChat).toHaveBeenCalledWith(
      expect.objectContaining({
        objectCode: "PUR_ORDER_DETAIL",
        metricCode: "OVERDUE_LINES",
        executionId: "exec-1",
        filters: DRILLDOWN_TARGET.filters,
      }),
    );
  });

  it("C03 收藏只提交查询定义（不带任何结果值）", async () => {
    renderPanel();
    fireEvent.click(screen.getByText("收藏本次筛选"));

    await waitFor(() => expect(analysisApi.createChatFavorite).toHaveBeenCalled());
    const payload = analysisApi.createChatFavorite.mock.calls[0][0];
    expect(payload.filters).toEqual(DRILLDOWN_TARGET.filters);
    expect(payload.question).toBe("逾期未交多少件");
    expect(payload).not.toHaveProperty("rows");
    expect(payload).not.toHaveProperty("total");
    await waitFor(() =>
      expect(screen.getByTestId("chat-analysis-favorites")).toBeTruthy(),
    );
  });

  it("C03 导出只提交定义；字节由服务端生成", async () => {
    renderPanel();
    fireEvent.click(screen.getByText("导出明细（Excel）"));

    await waitFor(() => expect(analysisApi.createChatExport).toHaveBeenCalled());
    expect(analysisApi.createChatExport.mock.calls[0][0]).toMatchObject({
      format: "excel",
      filters: DRILLDOWN_TARGET.filters,
    });
    await waitFor(() => expect(analysisApi.downloadChatExport).toHaveBeenCalledWith(9));
  });

  it("C04 口径不可用 ⇒ 显示不可用，不显示行", async () => {
    analysisApi.drilldownChat.mockResolvedValue(
      drilldownResponse({
        state: "UNAVAILABLE",
        reason: "BINDING_MISSING_STATUS",
        total: null,
        rows: [],
        summary: null,
      }),
    );
    renderPanel();
    fireEvent.click(screen.getByText("查看明细"));

    await waitFor(() =>
      expect(screen.getByTestId("chat-analysis-unavailable")).toBeTruthy(),
    );
    expect(screen.queryByTestId("chat-analysis-total")).toBeNull();
  });

  it("C05 失权（403）⇒ 显示权限不足，不显示任何明细", async () => {
    analysisApi.drilldownChat.mockRejectedValue({ response: { status: 403 } });
    renderPanel();
    fireEvent.click(screen.getByText("查看明细"));

    await waitFor(() => expect(screen.getByTestId("chat-analysis-error")).toBeTruthy());
    expect(screen.getByTestId("chat-analysis-error").textContent).toContain("权限不足");
    expect(screen.queryByTestId("chat-analysis-result")).toBeNull();
  });

  it("C08 没有下钻目标 ⇒ 回答卡片整块不渲染下钻入口", () => {
    render(
      <ConfigProvider locale={zhCN}>
        <I18nextProvider i18n={i18n}>
          <AnswerCard card={EMPTY_ANSWER_CARD} />
        </I18nextProvider>
      </ConfigProvider>,
    );
    expect(screen.queryByTestId("chat-analysis-panel")).toBeNull();
  });

  it("C08 给了下钻目标 ⇒ 回答卡片出现下钻面板", () => {
    render(
      <ConfigProvider locale={zhCN}>
        <I18nextProvider i18n={i18n}>
          <AnswerCard card={EMPTY_ANSWER_CARD} drilldownTarget={DRILLDOWN_TARGET} />
        </I18nextProvider>
      </ConfigProvider>,
    );
    expect(screen.getByTestId("chat-analysis-panel")).toBeTruthy();
  });

  it("C08 缺目标给出可诊断原因（不渲染空壳面板）", () => {
    render(
      <ConfigProvider locale={zhCN}>
        <I18nextProvider i18n={i18n}>
          <AnswerCard
            card={EMPTY_ANSWER_CARD}
            drilldownTarget={null}
            drilldownUnavailableReason="NO_METRIC_EVIDENCE"
          />
        </I18nextProvider>
      </ConfigProvider>,
    );
    expect(screen.queryByTestId("chat-analysis-panel")).toBeNull();
    expect(
      screen.getByTestId("chat-analysis-target-unavailable").textContent,
    ).toContain("NO_METRIC_EVIDENCE");
  });

  it("V1.5.2 下钻请求带 runId（服务端据运行号重建目标与筛选）", async () => {
    analysisApi.drilldownChat.mockResolvedValue(drilldownResponse());
    render(
      <ConfigProvider locale={zhCN}>
        <I18nextProvider i18n={i18n}>
          <AnswerDrilldownPanel
            target={{ ...DRILLDOWN_TARGET, runId: "run-proc-a-001" }}
          />
        </I18nextProvider>
      </ConfigProvider>,
    );
    fireEvent.click(screen.getByText("查看明细"));
    await waitFor(() =>
      expect(analysisApi.drilldownChat).toHaveBeenCalledWith(
        expect.objectContaining({ runId: "run-proc-a-001" }),
      ),
    );
  });
});

describe("CHAT-02 V1.5.2 分析目标（analysisTarget）归一化", () => {
  it("服务端 chat02-target/v1 目标（含筛选 / 运行号 / 执行号）", () => {
    const resolved = analysisTargetFromChatMessage({
      analysisTarget: {
        protocolVersion: "chat02-target/v1",
        source: "APPLICATION_RUN",
        objectCode: "PUR_ORDER_DETAIL",
        metricCode: "OVERDUE_LINES",
        runId: "run-proc-a-001",
        executionId: "exec-proc-a-001",
        filters: {
          orgCodes: ["A"],
          supplierKeys: [],
          materialKeys: [],
          dateFrom: null,
          dateTo: null,
          monthsBack: 12,
          minOverdueDays: null,
          overdueOnly: true,
        },
        provider: "ignored",
      },
    });
    expect(resolved.unavailableReason).toBeNull();
    expect(resolved.target).not.toBeNull();
    expect(resolved.target?.objectCode).toBe("PUR_ORDER_DETAIL");
    expect(resolved.target?.metricCode).toBe("OVERDUE_LINES");
    expect(resolved.target?.runId).toBe("run-proc-a-001");
    expect(resolved.target?.executionId).toBe("exec-proc-a-001");
    expect(resolved.target?.filters?.overdueOnly).toBe(true);
  });

  it("缺目标原因原样透传（不猜默认对象）", () => {
    const resolved = analysisTargetFromChatMessage({
      analysisTarget: {
        protocolVersion: "chat02-target/v1",
        objectCode: null,
        metricCode: "OVERDUE_LINES",
        unavailableReason: "METRIC_NOT_MOUNTED",
      },
    });
    expect(resolved.target).toBeNull();
    expect(resolved.unavailableReason).toBe("METRIC_NOT_MOUNTED");
  });

  it("无任何目标字段的旧消息 ⇒ null（不渲染空壳）", () => {
    const resolved = analysisTargetFromChatMessage({});
    expect(resolved.target).toBeNull();
    expect(resolved.unavailableReason).toBeNull();
  });

  it("消费 A1 applicationRun 运行契约派生目标（含 overdueOnly 与范围校验）", () => {
    const resolved = analysisTargetFromChatMessage({
      applicationRun: {
        runId: "run-proc-a-001",
        executionId: "exec-proc-a-001",
        status: "SUCCEEDED",
        result: {
          kind: "OVERDUE_OPEN_LINES",
          status: "OK",
          organizationCodes: ["A"],
          filters: { organizationCodes: ["A"], supplierKeys: ["甲"] },
          runContract: {
            objectCode: "PUR_ORDER_DETAIL",
            metricKey: "OVERDUE_LINES",
            semanticReleaseVersion: "2026.12.1",
          },
        },
      },
    });
    expect(resolved.source).toBe("APPLICATION_RUN_DERIVED");
    expect(resolved.target?.objectCode).toBe("PUR_ORDER_DETAIL");
    expect(resolved.target?.metricCode).toBe("OVERDUE_LINES");
    expect(resolved.target?.runId).toBe("run-proc-a-001");
    expect(resolved.target?.filters?.orgCodes).toEqual(["A"]);
    expect(resolved.target?.filters?.overdueOnly).toBe(true);

    const violated = analysisTargetFromChatMessage({
      applicationRun: {
        runId: "run-bad",
        status: "SUCCEEDED",
        result: {
          kind: "OVERDUE_OPEN_LINES",
          organizationCodes: ["A"],
          filters: { organizationCodes: ["A", "B"] },
          runContract: { objectCode: "PUR_ORDER_DETAIL", metricKey: "OVERDUE_LINES" },
        },
      },
    });
    expect(violated.target).toBeNull();
    expect(violated.unavailableReason).toBe("SCOPE_VIOLATION");
  });

  it("筛选归一化：缺省回落空筛选，不编造范围", () => {
    const filters = normalizeChatFilters({});
    expect(filters?.orgCodes).toEqual([]);
    expect(filters?.overdueOnly).toBe(false);
    expect(filters?.monthsBack).toBe(12);
    expect(normalizeChatFilters(null)).toBeNull();
  });
});

describe("R2 · RunRead ⇒ 消息字段纯映射（messagePatchFromRunRead）", () => {
  const contract = {
    objectCode: "PUR_ORDER_DETAIL",
    metricKey: "OVERDUE_LINES",
    semanticReleaseVersion: "2026.12.1",
  };

  function runWithContract(base: Record<string, unknown>, resultOverrides: Record<string, unknown> = {}) {
    const result = base.result as Record<string, unknown>;
    return {
      ...base,
      result: {
        ...result,
        runContract: contract,
        ...resultOverrides,
      },
    };
  }

  it("成功运行：映射 runId / executionId / analysisTarget（含筛选）并保留 applicationRun", () => {
    const run = runWithContract(V152_RUN_CARDS.procurementA as unknown as Record<string, unknown>);
    const patch = messagePatchFromRunRead(run);
    expect(patch).not.toBeNull();
    expect(patch?.applicationRun).toBe(run);
    expect(patch?.executionId).toBe("exec-proc-a-001");
    expect(patch?.unavailableReason).toBeNull();
    expect(patch?.analysisTarget?.protocolVersion).toBe("chat02-target/v1");
    expect(patch?.analysisTarget?.objectCode).toBe("PUR_ORDER_DETAIL");
    expect(patch?.analysisTarget?.metricCode).toBe("OVERDUE_LINES");
    expect(patch?.analysisTarget?.runId).toBe("run-proc-a-001");
    expect(patch?.analysisTarget?.executionId).toBe("exec-proc-a-001");
    expect((patch?.analysisTarget?.filters as { overdueOnly?: boolean }).overdueOnly).toBe(true);
    // 获准引用由 RunRead 结果透传给 A2 卡片映射（不丢证据）
    const result = patch?.applicationRun.result as { citations?: unknown[] };
    expect(Array.isArray(result.citations) && result.citations.length > 0).toBe(true);
  });

  it("缺目标（缺契约 / 历史 unknown 契约）⇒ 保持可读并给显式原因", () => {
    const run = V152_RUN_CARDS.procurementA as unknown as Record<string, unknown>;
    const missing = messagePatchFromRunRead(run);
    expect(missing?.unavailableReason).toBe("LEGACY_RUN_MISSING_CONTRACT");
    expect(missing?.analysisTarget?.objectCode).toBeNull();
    expect(missing?.analysisTarget?.unavailableReason).toBe("LEGACY_RUN_MISSING_CONTRACT");

    const unknownContract = runWithContract(run, {
      runContract: { ...contract, unknown: true, objectCode: null, metricKey: null },
    });
    const legacy = messagePatchFromRunRead(unknownContract);
    expect(legacy?.unavailableReason).toBe("LEGACY_RUN_MISSING_CONTRACT");
  });

  it("运行失败 ⇒ 不建立目标（RUN_<status>）", () => {
    const failed = messagePatchFromRunRead(
      runWithContract(V152_RUN_CARDS.runFailed as unknown as Record<string, unknown>),
    );
    expect(failed?.analysisTarget?.objectCode).toBeNull();
    expect(failed?.unavailableReason).toBe("RUN_FAILED");
  });

  it("范围越界 ⇒ 不建立目标（SCOPE_VIOLATION，不泄露 B 范围）", () => {
    const violation = messagePatchFromRunRead(
      runWithContract(
        V152_RUN_CARDS.procurementScopeViolation as unknown as Record<string, unknown>,
      ),
    );
    expect(violation?.unavailableReason).toBe("SCOPE_VIOLATION");
    expect(violation?.analysisTarget?.objectCode).toBeNull();
  });

  it("非 RunRead（无 runId / executionId）⇒ null（不猜目标）", () => {
    expect(messagePatchFromRunRead({ content: "普通消息" })).toBeNull();
    expect(messagePatchFromRunRead(null)).toBeNull();
  });
});
