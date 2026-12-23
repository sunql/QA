/** ONT-07 · 画布 API 客户端契约测试。
 *
 * 钉住：**路径**与**参数**（错一个就是 404 / 参数被静默忽略 ⇒ 视图与画布
 * 拿到不同的数据源 ⇒ 「同一把键」的口径失效）。
 */

import { beforeEach, describe, expect, it, vi } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../api/client", () => ({
  httpClient: httpMock,
  showMessageError: vi.fn(),
}));

import {
  getCanvasCards,
  getCanvasClassDetail,
  getCanvasGraph,
  getCanvasList,
  getCanvasTree,
  submitCanvasDraft,
  validateCanvasEdits,
} from "../api/ontologyCanvas";

const BASE = "/ontology/canvas";

describe("ontologyCanvas api", () => {
  beforeEach(() => {
    httpMock.get.mockReset();
    httpMock.post.mockReset();
    httpMock.get.mockResolvedValue({ data: {} });
    httpMock.post.mockResolvedValue({ data: {} });
  });

  it("画布图：路径与筛选参数原样透传", async () => {
    await getCanvasGraph({
      dimension: "department",
      query: "Supplier",
      onlyPending: true,
      includeObjects: false,
    });
    expect(httpMock.get).toHaveBeenCalledWith(BASE, {
      params: {
        dimension: "department",
        query: "Supplier",
        onlyPending: true,
        includeObjects: false,
      },
    });
  });

  it("列表 / 卡片 / 树 / 详情：四个视图各自的路径", async () => {
    await getCanvasList({ query: "A" });
    expect(httpMock.get).toHaveBeenCalledWith(`${BASE}/list`, {
      params: { query: "A" },
    });

    await getCanvasCards("user");
    expect(httpMock.get).toHaveBeenCalledWith(`${BASE}/cards`, {
      params: { dimension: "user" },
    });

    await getCanvasTree();
    expect(httpMock.get).toHaveBeenCalledWith(`${BASE}/tree`);

    await getCanvasClassDetail("Supplier");
    expect(httpMock.get).toHaveBeenCalledWith(`${BASE}/classes/Supplier`);
  });

  it("校验（零写入）与草稿提交（写）走 POST", async () => {
    const edits = [{ kind: "SET_PARENT" as const, sourceCode: "A", targetCode: "B" }];
    await validateCanvasEdits(edits);
    expect(httpMock.post).toHaveBeenCalledWith(`${BASE}/validate`, { edits });

    await submitCanvasDraft("dk-1", edits);
    expect(httpMock.post).toHaveBeenCalledWith(`${BASE}/drafts`, {
      draftKey: "dk-1",
      edits,
    });
  });
});
