/** GOV-01 · 质量联查 API 客户端（**真实现** + 只 mock 底层 httpClient）。
 *
 * ⚠️ **为什么要单独一个文件**：页面级测试 `GovernanceQualityPanel.test.tsx` 用
 * `vi.mock("../api/governanceQuality")` 把**整个 API 模块**替掉 ⇒ 本模块的**真实现
 * 从未执行** ⇒ 覆盖率恒 0（这批已踩过两次）。
 * ⇒ 这里直接 import 真实现，只 mock 底层 `api/client`。
 *
 * 覆盖：七类规则的读端点 + admin 写端点的**路径 / 参数 / 方法**。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import {
  acknowledgeIssue,
  getIssue,
  getSummary,
  getTrend,
  listIssueEvents,
  listIssues,
  listRules,
  listScanBatches,
  recheckIssue,
  resolveIssue,
  runScan,
} from "../api/governanceQuality";

describe("api/governanceQuality", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    httpMock.get.mockResolvedValue({ data: [] });
    httpMock.post.mockResolvedValue({ data: {} });
  });

  it("规则清单走 GET /governance/quality/rules（不带参数）", async () => {
    await listRules();
    expect(httpMock.get).toHaveBeenCalledWith("/governance/quality/rules");
  });

  it("问题台账不带参数时 params 为空对象", async () => {
    await listIssues();
    expect(httpMock.get).toHaveBeenCalledWith("/governance/quality/issues", {
      params: {},
    });
  });

  it("问题台账带过滤条件时原样透传", async () => {
    await listIssues({ status: "OPEN", limit: 50, offset: 10 });
    expect(httpMock.get).toHaveBeenCalledWith("/governance/quality/issues", {
      params: { status: "OPEN", limit: 50, offset: 10 },
    });
  });

  it("单条问题走 GET /issues/{id}", async () => {
    await getIssue(7);
    expect(httpMock.get).toHaveBeenCalledWith("/governance/quality/issues/7");
  });

  it("处置流水走 GET /issues/{id}/events", async () => {
    await listIssueEvents(7);
    expect(httpMock.get).toHaveBeenCalledWith(
      "/governance/quality/issues/7/events",
    );
  });

  it("回链定位参数 objectKey / versionKey 原样透传", async () => {
    await listIssues({
      objectKey: "answer:exec-1",
      versionKey: "exec:exec-1",
      limit: 200,
    });
    expect(httpMock.get).toHaveBeenCalledWith("/governance/quality/issues", {
      params: {
        objectKey: "answer:exec-1",
        versionKey: "exec:exec-1",
        limit: 200,
      },
    });
  });

  it("汇总走 GET /summary（不带参数）", async () => {
    await getSummary();
    expect(httpMock.get).toHaveBeenCalledWith("/governance/quality/summary");
  });

  it("趋势默认 14 天，可覆盖", async () => {
    await getTrend();
    expect(httpMock.get).toHaveBeenCalledWith("/governance/quality/trend", {
      params: { days: 14 },
    });
    await getTrend(30);
    expect(httpMock.get).toHaveBeenLastCalledWith("/governance/quality/trend", {
      params: { days: 30 },
    });
  });

  it("批次列表默认 limit=20，可覆盖", async () => {
    await listScanBatches();
    expect(httpMock.get).toHaveBeenCalledWith("/governance/quality/batches", {
      params: { limit: 20 },
    });
    await listScanBatches(5);
    expect(httpMock.get).toHaveBeenLastCalledWith("/governance/quality/batches", {
      params: { limit: 5 },
    });
  });

  it("发起扫描走 POST /scan 且标记 silentErrors（404 是业务信号，不弹全局 toast）", async () => {
    await runScan();
    expect(httpMock.post).toHaveBeenCalledWith(
      "/governance/quality/scan",
      undefined,
      { silentErrors: true },
    );
  });

  it("认领走 POST /issues/{id}/acknowledge（params 缺省为空对象）", async () => {
    await acknowledgeIssue(7);
    expect(httpMock.post).toHaveBeenCalledWith(
      "/governance/quality/issues/7/acknowledge",
      undefined,
      { params: {} },
    );
    await acknowledgeIssue(7, { owner: "alice" });
    expect(httpMock.post).toHaveBeenLastCalledWith(
      "/governance/quality/issues/7/acknowledge",
      undefined,
      { params: { owner: "alice" } },
    );
  });

  it("整改走 POST /issues/{id}/resolve（note 缺省为空串）", async () => {
    await resolveIssue(7);
    expect(httpMock.post).toHaveBeenCalledWith(
      "/governance/quality/issues/7/resolve",
      undefined,
      { params: { note: "" } },
    );
    await resolveIssue(7, "已修");
    expect(httpMock.post).toHaveBeenLastCalledWith(
      "/governance/quality/issues/7/resolve",
      undefined,
      { params: { note: "已修" } },
    );
  });

  it("复检走 POST /issues/{id}/recheck（不带 params）", async () => {
    await recheckIssue(7);
    expect(httpMock.post).toHaveBeenCalledWith(
      "/governance/quality/issues/7/recheck",
    );
  });
});
