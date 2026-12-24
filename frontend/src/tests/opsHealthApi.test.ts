/** 服务健康 API 客户端（**真实现** + 只 mock 底层 httpClient）。
 *
 * ⚠️ **为什么要单独一个文件**：页面级测试把整个 `api/opsHealth` 模块 mock 掉
 * ⇒ 本模块的**真实现从未执行** ⇒ 覆盖率恒 0（这批已踩过两次）。
 * ⇒ 这里直接 import 真实现，只 mock 底层 `api/client`。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const httpMock = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import { fetchOpsHealthAlerts, fetchOpsHealthReport } from "../api/opsHealth";

describe("api/opsHealth", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    httpMock.get.mockResolvedValue({ data: [] });
  });

  it("报告默认按 live 模式拉取", async () => {
    await fetchOpsHealthReport();
    expect(httpMock.get).toHaveBeenCalledWith("/ops-health/report", {
      params: { mode: "live" },
    });
  });

  it("报告模式可显式覆盖", async () => {
    await fetchOpsHealthReport("snapshot");
    expect(httpMock.get).toHaveBeenCalledWith("/ops-health/report", {
      params: { mode: "snapshot" },
    });
  });

  it("告警列表走 GET /ops-health/alerts（不带参数）", async () => {
    await fetchOpsHealthAlerts();
    expect(httpMock.get).toHaveBeenCalledWith("/ops-health/alerts");
  });

  it("返回体原样透出（不是重新包装）", async () => {
    httpMock.get.mockResolvedValueOnce({ data: { generatedAt: "x" } });
    await expect(fetchOpsHealthReport()).resolves.toEqual({ generatedAt: "x" });
  });
});
