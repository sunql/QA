/**
 * OPS-01 · V1.5.1 D 线 —— AI 运营 / 反馈 API 层单元测试（真实现 + mock httpClient）。
 *
 * 背景：`src/pages/__tests__/v15_ops_01.test.tsx` 用 `vi.mock("../../api/opsMetrics")`
 * 把 API 模块整体 mock 掉了 ⇒ 模块的真实实现从未被执行，覆盖率分母里的函数全部记为
 * 未覆盖。本文件直接 import 真实现，只 mock 底层 `httpClient`，逐个断言：
 * - HTTP method / URL / params 透传；
 * - 返回值取 `res.data`；
 * - 写端点的 payload 原样传递。
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { httpClient } from "../client";
import {
  fetchOpsMetricDictionary,
  fetchOpsMetricExecutions,
  fetchOpsMetricsExport,
  fetchOpsMetricsSummary,
} from "../opsMetrics";
import {
  approveOpsFeedbackCase,
  arbitrateOpsFeedbackCase,
  attributeOpsFeedbackCase,
  closeOpsFeedbackCase,
  fetchOpsFeedbackCase,
  fetchOpsFeedbackCases,
  fetchOpsFeedbackTrace,
  fetchOpsOfficialSamples,
  fetchOpsReplayComparison,
  ingestOpsFeedback,
  replayOpsFeedbackCase,
} from "../opsFeedback";

vi.mock("../client", () => ({
  httpClient: {
    get: vi.fn(),
    post: vi.fn(),
  },
}));

const getMock = httpClient.get as unknown as ReturnType<typeof vi.fn>;
const postMock = httpClient.post as unknown as ReturnType<typeof vi.fn>;

describe("OPS-01 API 层（真实现 + mock httpClient）", () => {
  beforeEach(() => {
    getMock.mockReset();
    postMock.mockReset();
    getMock.mockResolvedValue({ data: { ok: true } });
    postMock.mockResolvedValue({ data: { ok: true } });
  });

  it("汇总请求带上维度与期间参数", async () => {
    const result = await fetchOpsMetricsSummary({
      dimension: "model",
      periodFrom: "2026-12-01T00:00:00Z",
    });
    expect(getMock).toHaveBeenCalledWith("/ops-metrics/summary", {
      params: { dimension: "model", periodFrom: "2026-12-01T00:00:00Z" },
    });
    expect(result).toEqual({ ok: true });
  });

  it("执行明细请求带上分页参数", async () => {
    await fetchOpsMetricExecutions({ offset: 10, limit: 20 });
    expect(getMock).toHaveBeenCalledWith("/ops-metrics/executions", {
      params: { offset: 10, limit: 20 },
    });
  });

  it("指标字典不带查询参数", async () => {
    await fetchOpsMetricDictionary();
    expect(getMock).toHaveBeenCalledWith("/ops-metrics/dictionary");
  });

  it("同权限导出走 blob 响应并透传查询参数", async () => {
    const blob = new Blob(["scope,admin\n"], { type: "text/csv" });
    getMock.mockResolvedValueOnce({ data: blob });
    const result = await fetchOpsMetricsExport({ dimension: "model" });
    expect(getMock).toHaveBeenCalledWith("/ops-metrics/export", {
      params: { dimension: "model" },
      responseType: "blob",
    });
    expect(result).toBe(blob);
  });

  it("反馈追踪标识端点返回真实响应数据", async () => {
    getMock.mockResolvedValueOnce({ data: { protocolVersion: "ops01-feedback-trace/v1" } });
    const result = await fetchOpsFeedbackTrace(11);
    expect(getMock).toHaveBeenCalledWith("/ops-feedback/cases/11/trace");
    expect(result.protocolVersion).toBe("ops01-feedback-trace/v1");
  });

  it("案件列表带上过滤参数", async () => {
    await fetchOpsFeedbackCases({ state: "OPEN", limit: 10 });
    expect(getMock).toHaveBeenCalledWith("/ops-feedback/cases", {
      params: { state: "OPEN", limit: 10 },
    });
  });

  it("案件详情与正式分母走各自端点", async () => {
    await fetchOpsFeedbackCase(7);
    await fetchOpsOfficialSamples();
    expect(getMock).toHaveBeenCalledWith("/ops-feedback/cases/7");
    expect(getMock).toHaveBeenCalledWith("/ops-feedback/official-samples");
  });

  it("版本对比缺省不传对比案件", async () => {
    await fetchOpsReplayComparison(7);
    expect(getMock).toHaveBeenCalledWith("/ops-feedback/cases/7/comparison", {
      params: undefined,
    });
    await fetchOpsReplayComparison(7, 9);
    expect(getMock).toHaveBeenCalledWith("/ops-feedback/cases/7/comparison", {
      params: { againstCaseId: 9 },
    });
  });

  it("写端点的 payload 原样传递", async () => {
    await ingestOpsFeedback();
    expect(postMock).toHaveBeenCalledWith("/ops-feedback/ingest", { limit: undefined });

    await attributeOpsFeedbackCase(3, {
      attribution: "SQL_MAPPING",
      ownerPackage: "B-语义线",
    });
    expect(postMock).toHaveBeenCalledWith("/ops-feedback/cases/3/attribution", {
      attribution: "SQL_MAPPING",
      ownerPackage: "B-语义线",
    });

    await arbitrateOpsFeedbackCase(3, { arbitration: "UPHELD" });
    expect(postMock).toHaveBeenCalledWith("/ops-feedback/cases/3/arbitration", {
      arbitration: "UPHELD",
    });

    await approveOpsFeedbackCase(3, { approved: true });
    expect(postMock).toHaveBeenCalledWith("/ops-feedback/cases/3/approval", {
      approved: true,
    });

    await replayOpsFeedbackCase(3, { executionId: "exec-2" });
    expect(postMock).toHaveBeenCalledWith("/ops-feedback/cases/3/replay", {
      executionId: "exec-2",
    });

    await closeOpsFeedbackCase(3);
    expect(postMock).toHaveBeenCalledWith("/ops-feedback/cases/3/close", {});
  });
});
