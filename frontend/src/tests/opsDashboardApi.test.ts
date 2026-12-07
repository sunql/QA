/** 批 5c T6：看板 API client。 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import { fetchOpsDashboardSummary } from "../api/opsDashboard";

describe("opsDashboard api", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("passes windowHours and recallEngine", async () => {
    httpMock.get.mockResolvedValue({ data: { generatedAt: "x" } });
    await fetchOpsDashboardSummary({ windowHours: 48, recallEngine: "baseline" });
    expect(httpMock.get).toHaveBeenCalledWith("/ops-dashboard/summary", {
      params: { windowHours: 48, recallEngine: "baseline" },
    });
  });

  it("sends no query params when called without arguments", async () => {
    httpMock.get.mockResolvedValue({ data: { generatedAt: "x" } });
    await fetchOpsDashboardSummary();
    expect(httpMock.get).toHaveBeenCalledWith("/ops-dashboard/summary", {
      params: { windowHours: undefined, recallEngine: undefined },
    });
  });

  it("returns the response body unchanged", async () => {
    const summary = { generatedAt: "2026-12-05T10:00:00Z", recall: null };
    httpMock.get.mockResolvedValue({ data: summary });
    const result = await fetchOpsDashboardSummary();
    expect(result).toBe(summary);
  });
});
