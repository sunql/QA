import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

const axiosMock = vi.hoisted(() => ({ postForm: vi.fn() }));
vi.mock("axios", () => ({ default: axiosMock }));

import {
  listDocuments,
  getDocument,
  createDocument,
  updateDocument,
  deleteDocument,
  listRelations,
  createRelation,
  deleteRelation,
  uploadDocument,
  searchDocuments,
  searchDocumentsQa,
  fetchDocumentImages,
  fetchImageBlob,
  fetchDocumentPreviewAnchors,
  fetchDocumentPreviewHtml,
  isHighlightableDocument,
} from "../api/document";
import { useAuthStore } from "../stores/authStore";
import { DEFAULT_TENANT_ID } from "../config";

describe("api/document", () => {
  beforeEach(() => { vi.clearAllMocks(); });
  afterEach(() => {
    vi.unstubAllGlobals();
    useAuthStore.setState({ token: null });
  });

  it("listDocuments 无 filters", async () => {
    httpMock.get.mockResolvedValue({ data: [] });
    await listDocuments();
    expect(httpMock.get).toHaveBeenCalledWith("/documents");
  });

  it("listDocuments 携带所有 filters", async () => {
    httpMock.get.mockResolvedValue({ data: [] });
    await listDocuments({
      documentType: "CONTRACT",
      securityLevel: "L1",
      status: "ACTIVE",
      limit: 10,
      offset: 0,
    });
    expect(httpMock.get).toHaveBeenCalledWith(
      "/documents?documentType=CONTRACT&securityLevel=L1&status=ACTIVE&limit=10&offset=0",
    );
  });

  it("getDocument GET /documents/:id", async () => {
    httpMock.get.mockResolvedValue({ data: { id: 5, documentId: "D-5" } });
    const result = await getDocument(5);
    expect(httpMock.get).toHaveBeenCalledWith("/documents/5");
    expect(result.documentId).toBe("D-5");
  });

  it("createDocument POST /documents", async () => {
    httpMock.post.mockResolvedValue({ data: { id: 1 } });
    await createDocument({ documentCode: "D-1" } as never);
    expect(httpMock.post).toHaveBeenCalledWith("/documents", { documentCode: "D-1" });
  });

  it("updateDocument PUT /documents/:id", async () => {
    httpMock.put.mockResolvedValue({ data: { id: 5 } });
    await updateDocument(5, { title: "新" } as never);
    expect(httpMock.put).toHaveBeenCalledWith("/documents/5", { title: "新" });
  });

  it("deleteDocument DELETE /documents/:id", async () => {
    httpMock.delete.mockResolvedValue({});
    await deleteDocument(7);
    expect(httpMock.delete).toHaveBeenCalledWith("/documents/7");
  });

  it("listRelations 无 filters", async () => {
    httpMock.get.mockResolvedValue({ data: [] });
    await listRelations();
    expect(httpMock.get).toHaveBeenCalledWith("/documents/relations");
  });

  it("listRelations 携带 filters", async () => {
    httpMock.get.mockResolvedValue({ data: [] });
    await listRelations({ documentId: "5", entityType: "CONTRACT", entityKey: 100 });
    expect(httpMock.get).toHaveBeenCalledWith(
      "/documents/relations?documentId=5&entityType=CONTRACT&entityKey=100",
    );
  });

  it("createRelation POST /documents/relations", async () => {
    httpMock.post.mockResolvedValue({ data: { id: 1 } });
    await createRelation({ documentId: "5" } as never);
    expect(httpMock.post).toHaveBeenCalledWith("/documents/relations", { documentId: "5" });
  });

  it("deleteRelation DELETE /documents/relations/:id", async () => {
    httpMock.delete.mockResolvedValue({});
    await deleteRelation(99);
    expect(httpMock.delete).toHaveBeenCalledWith("/documents/relations/99");
  });

  it("uploadDocument 走 axios.postForm + 携带 tenant headers", async () => {
    axiosMock.postForm.mockResolvedValue({ data: { documentId: "5", chunks: 3 } });
    const file = new File(["x"], "test.txt");
    const result = await uploadDocument(file, {
      documentType: "CONTRACT",
      version: "v1",
      owner: "alice",
      effectiveDate: "2026-09-01",
      securityLevel: "L1",
    });
    expect(axiosMock.postForm).toHaveBeenCalledTimes(1);
    const call = axiosMock.postForm.mock.calls[0];
    // 元数据必须走 **Query 参数**（后端按 Query 读取；放 FormData 会被静默忽略）
    expect(call[0]).toContain("/documents/upload?");
    expect(call[0]).toContain("documentType=CONTRACT");
    expect(call[0]).toContain("version=v1");
    expect(call[0]).toContain("owner=alice");
    expect(call[0]).toContain("effectiveDate=2026-09-01");
    expect(call[0]).toContain("securityLevel=L1");
    const form = call[1] as FormData;
    expect(form.get("file")).toBeTruthy();
    expect(form.get("documentType")).toBeNull();
    expect(call[2].headers["X-Tenant-Id"]).toBeDefined();
    // feat-user-auth: 不再注入 X-User-Id，由 Authorization: Bearer 替代
    expect(call[2].headers["X-User-Id"]).toBeUndefined();
    // 没有登录态时也不应有 Authorization —— 测试环境裸 axios 直调
    expect(call[2].headers["Authorization"]).toBeUndefined();
    expect(result).toEqual({ documentId: "5", chunks: 3 });
  });

  it("searchDocuments POST /documents/search with q + opts", async () => {
    httpMock.post.mockResolvedValue({ data: [] });
    await searchDocuments("质量协议", { securityLevel: "L2", topK: 5 });
    const call = httpMock.post.mock.calls[0];
    expect(call[0]).toMatch(/^\/documents\/search\?q=/);
    expect(call[0]).toContain("securityLevel=L2");
    expect(call[0]).toContain("topK=5");
    expect(call[1]).toEqual({});
  });

  it("searchDocumentsQa 登录态注入 SSOT auth headers（Authorization + X-Tenant-Id）", async () => {
    useAuthStore.setState({ token: "test-jwt" });
    const stream = new ReadableStream<Uint8Array>({
      start(controller) { controller.close(); },
    });
    const fetchMock = vi.fn().mockResolvedValue(new Response(stream, { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await searchDocumentsQa({ question: "门槛" } as never, () => undefined);

    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers).toMatchObject({
      Authorization: "Bearer test-jwt",
      "X-Tenant-Id": DEFAULT_TENANT_ID,
    });
  });

  it("searchDocumentsQa 解析 SSE 帧：event 字段推断 kind，onEvent 逐帧回调", async () => {
    const frames = [
      'event: qa_meta\ndata: {"total": 3}\n\n',
      'event: token\ndata: {"text": "供货"}\n\n',
      'event: qa_citations\ndata: {"items": [1]}\n\n',
      'event: qa_done\ndata: {"answer": "完成"}\n\n',
    ];
    const encoded = frames.map((f) => new TextEncoder().encode(f));
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        encoded.forEach((chunk) => controller.enqueue(chunk));
        controller.close();
      },
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(stream, { status: 200 })));

    const events: Array<Record<string, unknown>> = [];
    await searchDocumentsQa({ question: "q" } as never, (e) => events.push(e as Record<string, unknown>));

    expect(events).toEqual([
      { total: 3, kind: "meta" },
      { text: "供货", kind: "token" },
      { items: [1], kind: "citations" },
      { answer: "完成", kind: "done" },
    ]);
  });

  it("searchDocumentsQa 跨 chunk 帧（\\n\\n 边界分割）与坏 JSON 帧都能正确处理", async () => {
    const full = 'event: token\ndata: {"text": "A"}\n\nevent: bad\ndata: {broken\n\nevent: error\ndata: {"message": "x"}\n\n';
    const bytes = new TextEncoder().encode(full);
    const mid = 30; // 把第一帧切成两半，其余一整块
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(bytes.slice(0, mid));
        controller.enqueue(bytes.slice(mid));
        controller.close();
      },
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(stream, { status: 200 })));

    const events: Array<Record<string, unknown>> = [];
    await searchDocumentsQa({ question: "q" } as never, (e) => events.push(e as Record<string, unknown>));

    // 坏 JSON 帧被跳过；未知 event 类型（bad）若被解析则归为 error；
    // 这里只有 token 与 error 两帧成功解析
    expect(events).toEqual([
      { text: "A", kind: "token" },
      { message: "x", kind: "error" },
    ]);
  });

  it("searchDocumentsQa 非 2xx ⇒ 抛 HTTP 状态错误", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 500 })));
    await expect(searchDocumentsQa({ question: "q" } as never, () => undefined)).rejects.toThrow("HTTP 500");
  });
});
// ---------------------------------------------------------------------------
// 原文阅览 / 向量化（0163）
// ---------------------------------------------------------------------------

describe("api/document 原文阅览与向量化", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("fetchDocumentSource 取 blob 并解析中文文件名（RFC 5987）", async () => {
    const revoke = vi.fn();
    const createObjectURL = vi.fn(() => "blob:mock");
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL,
      revokeObjectURL: revoke,
    });
    httpMock.get.mockResolvedValue({
      data: new Blob(["x"]),
      headers: {
        "content-disposition":
          "inline; filename=\"document.pdf\"; filename*=UTF-8''%E9%87%87%E8%B4%AD.pdf",
      },
    });

    const { fetchDocumentSource } = await import("../api/document");
    const result = await fetchDocumentSource(5);

    expect(httpMock.get).toHaveBeenCalledWith("/documents/5/source", {
      params: { disposition: "inline" },
      responseType: "blob",
    });
    expect(result.url).toBe("blob:mock");
    // 中文名从 filename* 解出来（不是 ASCII 回退名）
    expect(result.filename).toBe("采购.pdf");
    result.revoke();
    expect(revoke).toHaveBeenCalled();
  });

  it("documentPreviewUrl 指向预览端点", async () => {
    const { documentPreviewUrl } = await import("../api/document");
    const url = documentPreviewUrl(7);
    expect(url).toContain("/documents/7/preview");
  });

  it("vectorizeDocument 走 POST", async () => {
    httpMock.post.mockResolvedValue({
      data: { documentId: "DOC-1", chunks: 12, replaced: false },
    });

    const { vectorizeDocument } = await import("../api/document");
    const result = await vectorizeDocument(3);

    expect(httpMock.post).toHaveBeenCalledWith("/documents/3/vectorize");
    expect(result.chunks).toBe(12);
  });
});

describe("api/document 预览鉴权", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("fetchDocumentPreview 走 httpClient（带 token）而不是裸 URL", async () => {
    // 裸 window.open(URL) 不带 Authorization ⇒ 后端判「请先登录」
    const revoke = vi.fn();
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: vi.fn(() => "blob:preview"),
      revokeObjectURL: revoke,
    });
    httpMock.get.mockResolvedValue({ data: new Blob(["<html>"]) });

    const { fetchDocumentPreview } = await import("../api/document");
    const result = await fetchDocumentPreview("DOC-ABC");

    expect(httpMock.get).toHaveBeenCalledWith("/documents/DOC-ABC/preview", {
      responseType: "blob",
    });
    expect(result.url).toBe("blob:preview");
  });
});

describe("api/document blob 编码（乱码修复）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("fetchDocumentSource 用响应头的完整 Content-Type 重建 Blob（保住 charset）", async () => {
    // 真实浏览器行为：响应头带 charset，但 Blob.type 会**丢掉**它
    // ⇒ window.open(blobUrl) 后中文乱码。必须重建。
    const createObjectURL = vi.fn((_blob: Blob) => "blob:x");
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL,
      revokeObjectURL: vi.fn(),
    });
    httpMock.get.mockResolvedValue({
      data: new Blob(["# 采购制度"], { type: "text/plain" }), // 注意：无 charset
      headers: { "content-type": "text/plain; charset=utf-8" },
    });

    const { fetchDocumentSource } = await import("../api/document");
    await fetchDocumentSource(4);

    const passedBlob = createObjectURL.mock.calls[0]?.[0] as Blob;
    expect(passedBlob.type).toBe("text/plain; charset=utf-8");
  });

  it("fetchDocumentPreview 同样保住 charset", async () => {
    const createObjectURL = vi.fn((_blob: Blob) => "blob:y");
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL,
      revokeObjectURL: vi.fn(),
    });
    httpMock.get.mockResolvedValue({
      data: new Blob(["<html>"], { type: "text/html" }),
      headers: { "content-type": "text/html; charset=utf-8" },
    });

    const { fetchDocumentPreview } = await import("../api/document");
    await fetchDocumentPreview(4);

    const passedBlob = createObjectURL.mock.calls[0]?.[0] as Blob;
    expect(passedBlob.type).toBe("text/html; charset=utf-8");
  });

  it("没有 content-type 头时原样返回（不炸）", async () => {
    const createObjectURL = vi.fn((_blob: Blob) => "blob:z");
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL,
      revokeObjectURL: vi.fn(),
    });
    httpMock.get.mockResolvedValue({
      data: new Blob(["x"]),
      headers: {},
    });

    const { fetchDocumentPreview } = await import("../api/document");
    await fetchDocumentPreview(1);

    expect(createObjectURL).toHaveBeenCalled();
  });
});

describe("api/document 关联目标（可搜索下拉）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("listRelationTargets 带 entityType + 关键词", async () => {
    httpMock.get.mockResolvedValue({
      data: [{ key: "DIM_SUPPLIER", label: "供应商主数据", hint: "DIM_SUPPLIER" }],
    });

    const { listRelationTargets } = await import("../api/document");
    const rows = await listRelationTargets({ entityType: "ONTOLOGY_CLASS", q: "供应" });

    expect(httpMock.get).toHaveBeenCalledWith("/documents/relations/targets", {
      params: { entityType: "ONTOLOGY_CLASS", q: "供应", limit: 20 },
    });
    expect(rows[0].key).toBe("DIM_SUPPLIER");
  });

  it("q 缺省时传空串（后端据此返回可浏览的前 N 项）", async () => {
    httpMock.get.mockResolvedValue({ data: [] });

    const { listRelationTargets } = await import("../api/document");
    await listRelationTargets({ entityType: "ONTOLOGY_METRIC" });

    expect(httpMock.get.mock.calls[0][1].params.q).toBe("");
  });
});

describe("api/document 关联修改", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("updateRelation 走 PUT /documents/relations/{id}", async () => {
    httpMock.put.mockResolvedValue({
      data: {
        id: 7,
        documentId: "DOC-1",
        entityType: "ONTOLOGY_METRIC",
        entityKey: "到货及时率",
        relationType: "SPEC",
      },
    });

    const { updateRelation } = await import("../api/document");
    const row = await updateRelation(7, {
      entityType: "ONTOLOGY_METRIC",
      entityKey: "到货及时率",
      relationType: "SPEC",
    });

    expect(httpMock.put).toHaveBeenCalledWith("/documents/relations/7", {
      entityType: "ONTOLOGY_METRIC",
      entityKey: "到货及时率",
      relationType: "SPEC",
    });
    expect(row.entityKey).toBe("到货及时率");
  });
});

describe("api/document 图片对象（批 4b T6）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("fetchDocumentImages 带 versionId/blockIds 请求 /documents/:key/images", async () => {
    httpMock.get.mockResolvedValue({ data: { images: [] } });

    const rows = await fetchDocumentImages("D1", 7, ["b_1", "b_2"]);

    expect(httpMock.get).toHaveBeenCalledWith("/documents/D1/images", {
      params: { versionId: 7, blockIds: "b_1,b_2" },
    });
    expect(rows).toEqual([]);
  });

  it("fetchDocumentPreviewAnchors 带 versionId + blockIds", async () => {
    httpMock.get.mockResolvedValue({ data: [] });
    await fetchDocumentPreviewAnchors("DOC-A", 7, ["b_1_0002", "b_1_0003"]);
    expect(httpMock.get).toHaveBeenCalledWith("/documents/DOC-A/preview/anchor", {
      params: { versionId: 7, blockIds: "b_1_0002,b_1_0003" },
      // 失败不弹全局 toast：组件负责静默降级为整篇预览
      silentErrors: true,
    });
  });

  it("fetchDocumentPreviewAnchors versionId 缺省时不传该参数", async () => {
    httpMock.get.mockResolvedValue({ data: [] });
    await fetchDocumentPreviewAnchors("DOC-A", undefined, ["b_1"]);
    expect(httpMock.get).toHaveBeenCalledWith("/documents/DOC-A/preview/anchor", {
      params: { blockIds: "b_1" },
      silentErrors: true,
    });
  });

  it("fetchDocumentPreviewAnchors 空 blockIds ⇒ 不发请求直接返回空数组", async () => {
    const rows = await fetchDocumentPreviewAnchors("DOC-A", 7, []);
    expect(rows).toEqual([]);
    expect(httpMock.get).not.toHaveBeenCalled();
  });

  it("fetchDocumentPreviewHtml 请求 html=1 并返回字符串", async () => {
    httpMock.get.mockResolvedValue({
      data: '<html><body><p id="blk-0001">x</p></body></html>',
      headers: { "content-type": "text/html; charset=utf-8" },
    });
    const html = await fetchDocumentPreviewHtml("DOC-A", 7);
    expect(httpMock.get).toHaveBeenCalledWith("/documents/DOC-A/preview", {
      params: { html: 1, versionId: 7 },
      responseType: "text",
      silentErrors: true,
    });
    expect(html).toContain('id="blk-0001"');
  });

  it("fetchImageBlob 归一掉 /api/v1 前缀（httpClient 已带 baseURL，避免双前缀）", async () => {
    const blob = new Blob(["x"], { type: "image/png" });
    httpMock.get.mockResolvedValue({ data: blob });
    Object.defineProperty(URL, "createObjectURL", {
      value: vi.fn(() => "blob:mock-image"),
      configurable: true,
      writable: true,
    });

    const url = await fetchImageBlob("/api/v1/documents/D1/images/1/file");

    expect(httpMock.get).toHaveBeenCalledWith("/documents/D1/images/1/file", {
      responseType: "blob",
    });
    expect(url).toBe("blob:mock-image");

    Reflect.deleteProperty(URL, "createObjectURL");
  });

  // 格式分档对齐后端 document_preview_kinds.py：OFFICE/TEXT/MARKDOWN/HTML 可高亮。
  // `.doc`/`.ppt`（旧二进制）刻意排除：renderOffice 对它们返回 unsupported
  // 提示页（不注入 blk-* 锚点），查锚点只会白跑一次。
  it("isHighlightableDocument 按真实扩展集判定（大小写不敏感）", () => {
    for (const name of [
      "a.docx", "a.xlsx", "a.xls", "a.pptx",
      "a.txt", "a.text", "a.csv", "a.md", "a.markdown",
      "a.html", "a.htm", "a.svg",
    ]) {
      expect(isHighlightableDocument(name)).toBe(true);
    }
    expect(isHighlightableDocument("A.DOCX")).toBe(true);
  });

  it("isHighlightableDocument 对 PDF/图片/旧 Office/无扩展名 ⇒ false", () => {
    for (const name of [
      "a.pdf", "a.png", "a.jpg", "a.jpeg", "a.gif", "a.webp",
      // T1 renderOffice 不渲染旧二进制格式 ⇒ 无锚点
      "a.doc", "a.ppt",
      "noext", "",
    ]) {
      expect(isHighlightableDocument(name)).toBe(false);
    }
  });
});
