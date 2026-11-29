import { describe, it, expect, vi, beforeEach } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import {
  listKpis,
  getKpi,
  createKpi,
  updateKpi,
  deleteKpi,
  getDatasourceSuggestions,
  syncMissingKpi,
  resyncKpiEmbedding,
} from "../api/kpiCatalog";

describe("api/kpiCatalog", () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it("listKpis GET /kpi-catalog", async () => {
    httpMock.get.mockResolvedValue({ data: [] });
    await listKpis();
    // 2026-10-18 起 listKpis 支持 unbound 查询参数，普通调用第二个参数为 undefined
    expect(httpMock.get).toHaveBeenCalledWith("/kpi-catalog", undefined);
  });

  it("listKpis(unbound=true) GET /kpi-catalog?unbound=true", async () => {
    httpMock.get.mockResolvedValue({ data: [] });
    await listKpis(true);
    expect(httpMock.get).toHaveBeenCalledWith("/kpi-catalog", {
      params: { unbound: true },
    });
  });

  it("getKpi GET /kpi-catalog/:id", async () => {
    httpMock.get.mockResolvedValue({ data: { id: 3 } });
    await getKpi(3);
    expect(httpMock.get).toHaveBeenCalledWith("/kpi-catalog/3");
  });

  it("createKpi POST /kpi-catalog", async () => {
    httpMock.post.mockResolvedValue({ data: { id: 1 } });
    await createKpi({ name: "K1" } as never);
    expect(httpMock.post).toHaveBeenCalledWith("/kpi-catalog", { name: "K1" });
  });

  it("updateKpi PUT /kpi-catalog/:id", async () => {
    httpMock.put.mockResolvedValue({ data: { id: 3 } });
    await updateKpi(3, { name: "新" } as never);
    expect(httpMock.put).toHaveBeenCalledWith("/kpi-catalog/3", { name: "新" });
  });

  it("deleteKpi DELETE /kpi-catalog/:id", async () => {
    httpMock.delete.mockResolvedValue({});
    await deleteKpi(3);
    expect(httpMock.delete).toHaveBeenCalledWith("/kpi-catalog/3");
  });

  it("getDatasourceSuggestions GET /kpi-catalog/:id/datasource-suggestions", async () => {
    httpMock.get.mockResolvedValue({ data: [{ datasourceId: 1 }] });
    const out = await getDatasourceSuggestions(8);
    expect(httpMock.get).toHaveBeenCalledWith("/kpi-catalog/8/datasource-suggestions");
    expect(out).toEqual([{ datasourceId: 1 }]);
  });

  it("syncMissingKpi POST embeddings/sync-missing", async () => {
    httpMock.post.mockResolvedValue({ data: { created: 2, removed: 1 } });
    const out = await syncMissingKpi();
    expect(httpMock.post).toHaveBeenCalledWith("/kpi-catalog/embeddings/sync-missing");
    expect(out).toEqual({ created: 2, removed: 1 });
  });

  it("resyncKpiEmbedding POST /kpi-catalog/:id/embedding", async () => {
    httpMock.post.mockResolvedValue({});
    await resyncKpiEmbedding(8);
    expect(httpMock.post).toHaveBeenCalledWith("/kpi-catalog/8/embedding");
  });
});
