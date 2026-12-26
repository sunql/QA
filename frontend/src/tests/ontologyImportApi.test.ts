/** ONT-09 导入 API 客户端契约测试（直接 import 真实现，只 mock 底层 httpClient / axios）。 */

import { beforeEach, describe, expect, it, vi } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, httpClient: httpMock };
});
const axiosMock = vi.hoisted(() => ({ postForm: vi.fn() }));
vi.mock("axios", async (importOriginal) => {
  const actual = await importOriginal<typeof import("axios")>();
  return { ...actual, default: { ...actual.default, postForm: axiosMock.postForm } };
});

import { API_BASE_URL } from "../config";
import {
  applyImportJson,
  applyImportXlsx,
  downloadImportTemplate,
  exportCurrentOntology,
  importErrorMessage,
  listImportTemplates,
  previewImportJson,
  previewImportXlsx,
} from "../components/ontology/ontologyImportApi";

const DIGEST = "a".repeat(64);

describe("ontologyImportApi", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    httpMock.get.mockResolvedValue({ data: {} });
    httpMock.post.mockResolvedValue({ data: {} });
    axiosMock.postForm.mockResolvedValue({ data: {} });
  });

  it("列表 / 模板下载 / 导出：路径与参数", async () => {
    await listImportTemplates();
    expect(httpMock.get).toHaveBeenCalledWith("/ontology/templates");
    await downloadImportTemplate("procurement", "xlsx");
    expect(httpMock.get).toHaveBeenCalledWith("/ontology/templates/procurement", {
      params: { format: "xlsx" },
      responseType: "blob",
    });
    await exportCurrentOntology("json");
    expect(httpMock.get).toHaveBeenCalledWith("/ontology/export", {
      params: { format: "json" },
      responseType: "blob",
    });
  });

  it("JSON 预检 / 确认：POST 且静默错误（调用方自行展示）", async () => {
    const template = { schemaVersion: "ont-template/v1" };
    await previewImportJson(template);
    expect(httpMock.post).toHaveBeenCalledWith(
      "/ontology/import/preview",
      template,
      { silentErrors: true },
    );
    await applyImportJson({
      template,
      inputDigest: DIGEST,
      previewDigest: DIGEST,
      baseReleaseId: 3,
    });
    expect(httpMock.post).toHaveBeenCalledWith(
      "/ontology/import/apply",
      { template, inputDigest: DIGEST, previewDigest: DIGEST, baseReleaseId: 3 },
      { silentErrors: true },
    );
  });

  it("xlsx 预检 / 确认走 axios.postForm（multipart 保留 boundary）", async () => {
    const file = new File(["x"], "t.xlsx");
    await previewImportXlsx(file);
    const [previewUrl, previewForm, previewCfg] = axiosMock.postForm.mock.calls[0];
    expect(previewUrl).toBe(`${API_BASE_URL}/ontology/import/preview-xlsx`);
    expect(previewForm.get("file")).toBe(file);
    expect(previewCfg.headers).toHaveProperty("X-Tenant-Id");

    await applyImportXlsx(file, {
      inputDigest: DIGEST,
      previewDigest: DIGEST,
      baseReleaseId: 5,
      draftKey: "dk-1",
    });
    const [applyUrl, applyForm] = axiosMock.postForm.mock.calls[1];
    expect(applyUrl).toBe(`${API_BASE_URL}/ontology/import/apply-xlsx`);
    expect(applyForm.get("inputDigest")).toBe(DIGEST);
    expect(applyForm.get("previewDigest")).toBe(DIGEST);
    expect(applyForm.get("baseReleaseId")).toBe("5");
    expect(applyForm.get("draftKey")).toBe("dk-1");
  });

  it("xlsx 确认：基线为空时不发送 baseReleaseId 字段", async () => {
    const file = new File(["x"], "t.xlsx");
    await applyImportXlsx(file, {
      inputDigest: DIGEST,
      previewDigest: DIGEST,
      baseReleaseId: null,
    });
    const [, form] = axiosMock.postForm.mock.calls[0];
    expect(form.get("baseReleaseId")).toBeNull();
  });

  it("xlsx 上传失败：normalizeError 归一化后端文案", async () => {
    axiosMock.postForm.mockRejectedValueOnce({
      message: "Request failed",
      response: { status: 422, data: { error: "模板 Excel 超过大小限制（5MB）" } },
    });
    const file = new File(["x"], "big.xlsx");
    await expect(previewImportXlsx(file)).rejects.toThrow(
      "模板 Excel 超过大小限制（5MB）",
    );
  });

  it("importErrorMessage 兜底", () => {
    expect(importErrorMessage(new Error("boom"), "fallback")).toBe("boom");
    expect(importErrorMessage("raw", "fallback")).toBe("raw");
    expect(importErrorMessage(null, "fallback")).toBe("fallback");
  });
});
