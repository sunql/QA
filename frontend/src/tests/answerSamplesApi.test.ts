/** 标准响应样本客户端（api/answerSamples）契约测试。
 *
 * 直接 import 真实实现、只 mock 底层 httpClient（避免整模块 mock 导致覆盖率归零）。
 * 钉住：路径、多值参数逗号序列化、空 orgs 不传参、silentErrors 透传
 * （样本 403/失败由面板自己的横幅呈现，不弹全局错误 toast）。
 */

import { beforeEach, describe, expect, it, vi } from "vitest";

const httpMock = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import {
  getAnswerSampleCapabilities,
  getProcurementAnswerSample,
  getProductionAnswerSample,
} from "../api/answerSamples";

describe("api/answerSamples", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    httpMock.get.mockResolvedValue({ data: null });
  });

  it("能力探测：GET /answer-samples/capabilities", async () => {
    httpMock.get.mockResolvedValue({
      data: { enabled: true, datasets: ["procurement", "production"] },
    });
    const caps = await getAnswerSampleCapabilities();
    expect(httpMock.get).toHaveBeenCalledWith("/answer-samples/capabilities");
    expect(caps).toEqual({ enabled: true, datasets: ["procurement", "production"] });
  });

  it("采购样本：多值逗号序列化、空 orgs 不传参、silentErrors 透传", async () => {
    await getProcurementAnswerSample({
      orgs: ["A", "B"],
      suppliers: ["甲"],
      groupBy: "supplier",
      offset: 0,
      limit: 20,
    });
    expect(httpMock.get).toHaveBeenLastCalledWith("/answer-samples/procurement", {
      params: { orgs: "A,B", suppliers: "甲", groupBy: "supplier", offset: 0, limit: 20 },
      silentErrors: true,
    });

    await getProcurementAnswerSample({ orgs: [] });
    expect(httpMock.get).toHaveBeenLastCalledWith("/answer-samples/procurement", {
      params: {},
      silentErrors: true,
    });
  });

  it("生产样本：scenario 透传与 silentErrors 透传", async () => {
    await getProductionAnswerSample({ scenario: "zero" });
    expect(httpMock.get).toHaveBeenLastCalledWith("/answer-samples/production", {
      params: { scenario: "zero" },
      silentErrors: true,
    });
  });
});
