/** 首页 API client 契约（批 6 T7）。
 *
 * 端点路径 SSOT：后端 `app/api/v1/home.py`（T4/T6 实现）
 * —— `GET /home/overview` / `GET /home/copilot-cards`
 *    / `GET|PUT /home/favorites`（挂载于 `/api/v1`）。
 *
 * 响应为裸 DTO（无信封），故 client 直接取 `res.data`。
 */

import { describe, it, expect, vi, beforeEach } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import {
  fetchHomeOverview,
  fetchHomeCopilotCards,
  fetchHomeFavorites,
  saveHomeFavorites,
} from "../api/home";

describe("api/home", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("fetchHomeOverview 调 GET /home/overview", async () => {
    httpMock.get.mockResolvedValue({ data: { greeting: {}, metrics: {} } });
    await fetchHomeOverview();
    expect(httpMock.get).toHaveBeenCalledWith("/home/overview");
  });

  it("fetchHomeCopilotCards 调 GET /home/copilot-cards", async () => {
    httpMock.get.mockResolvedValue({ data: { cards: [] } });
    await fetchHomeCopilotCards();
    expect(httpMock.get).toHaveBeenCalledWith("/home/copilot-cards");
  });

  it("fetchHomeFavorites 取 codes 数组", async () => {
    httpMock.get.mockResolvedValue({ data: { codes: ["item.chat"] } });
    await expect(fetchHomeFavorites()).resolves.toEqual(["item.chat"]);
    expect(httpMock.get).toHaveBeenCalledWith("/home/favorites");
  });

  it("saveHomeFavorites 发 PUT 并回读 codes", async () => {
    httpMock.put.mockResolvedValue({ data: { codes: ["item.chat"] } });
    await expect(saveHomeFavorites(["item.chat"])).resolves.toEqual([
      "item.chat",
    ]);
    expect(httpMock.put).toHaveBeenCalledWith("/home/favorites", {
      codes: ["item.chat"],
    });
  });
});
