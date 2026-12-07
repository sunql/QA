import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const docApi = vi.hoisted(() => ({
  fetchDocumentSource: vi.fn(),
  fetchDocumentPreviewAnchors: vi.fn(),
  fetchDocumentImages: vi.fn().mockResolvedValue([]),
  fetchImageBlob: vi.fn(),
  // 组件点引用时会先判格式；PDF ⇒ false，Office ⇒ true
  isHighlightableDocument: (name: string) => !name.toLowerCase().endsWith(".pdf"),
}));
vi.mock("../api/document", () => docApi);

// 用真实 i18n：aria-label 是插值后的中文（与既有引用用例同形态）
import { DocumentQaCitationList } from "../components/documents/DocumentQaCitationList";
import type { DocQaCitation } from "../types/document";

function citation(overrides: Partial<DocQaCitation> = {}): DocQaCitation {
  return {
    id: 1,
    document_id: "DOC-A",
    document_name: "合同.docx",
    chunk_text: "第五章 违约责任……",
    score: 0.9,
    versionId: 7,
    pageNumber: 3,
    sectionName: "违约责任",
    paragraphNo: 2,
    blockIds: ["b_1_0002"],
    ...overrides,
  };
}

describe("DocumentQaCitationList 引用点击分流", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    docApi.fetchDocumentSource.mockResolvedValue({
      url: "blob:mock-source",
      filename: "doc.pdf",
      revoke: vi.fn(),
    });
    vi.spyOn(window, "open").mockReturnValue({} as Window);
  });

  it("Office 引用有锚点 ⇒ 打开 /preview 并带 #blk-（不走 blob URL）", async () => {
    docApi.fetchDocumentPreviewAnchors.mockResolvedValue([
      {
        blockId: "b_1_0002",
        anchorId: "blk-0002",
        page: 3,
        sectionName: "违约责任",
        paragraphNo: 2,
        textExcerpt: "第五章 违约责任……",
      },
    ]);
    render(<DocumentQaCitationList citations={[citation()]} />);
    fireEvent.click(screen.getByRole("link", { name: "打开原文：合同.docx" }));
    await waitFor(() => expect(docApi.fetchDocumentPreviewAnchors).toHaveBeenCalledTimes(1));
    expect(docApi.fetchDocumentPreviewAnchors).toHaveBeenCalledWith("DOC-A", 7, ["b_1_0002"]);
    expect(window.open).toHaveBeenCalledWith(
      "/preview?documentKey=DOC-A&versionId=7#blk-0002",
      "_blank",
    );
    expect(docApi.fetchDocumentSource).not.toHaveBeenCalled();
  });

  it("Office 引用无锚点 ⇒ 打开整篇 preview（无 hash）", async () => {
    docApi.fetchDocumentPreviewAnchors.mockResolvedValue([]);
    render(<DocumentQaCitationList citations={[citation({ blockIds: [] })]} />);
    fireEvent.click(screen.getByRole("link", { name: "打开原文：合同.docx" }));
    await waitFor(() => expect(docApi.fetchDocumentPreviewAnchors).toHaveBeenCalledTimes(1));
    expect(window.open).toHaveBeenCalledWith(
      "/preview?documentKey=DOC-A&versionId=7",
      "_blank",
    );
    expect(docApi.fetchDocumentSource).not.toHaveBeenCalled();
  });

  it("PDF 引用维持 /source 直出（不查锚点）", async () => {
    render(<DocumentQaCitationList citations={[citation({ document_name: "合同.pdf" })]} />);
    fireEvent.click(screen.getByRole("link", { name: "打开原文：合同.pdf" }));
    await waitFor(() => expect(docApi.fetchDocumentSource).toHaveBeenCalledTimes(1));
    expect(docApi.fetchDocumentSource).toHaveBeenCalledWith("DOC-A", "inline", 7);
    expect(docApi.fetchDocumentPreviewAnchors).not.toHaveBeenCalled();
  });

  it("弹窗被拦截 ⇒ 当前窗口导航到 preview（hash 保留）", async () => {
    docApi.fetchDocumentPreviewAnchors.mockResolvedValue([
      { blockId: "b_1_0002", anchorId: "blk-0002", page: 3, sectionName: null, paragraphNo: null, textExcerpt: "x" },
    ]);
    vi.mocked(window.open).mockReturnValue(null);
    // jsdom 的 location.assign 不可 spy（non-configurable）⇒ 临时替换 location
    const assign = vi.fn();
    const originalLocation = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...originalLocation, assign },
    });
    render(<DocumentQaCitationList citations={[citation()]} />);
    fireEvent.click(screen.getByRole("link", { name: "打开原文：合同.docx" }));
    await waitFor(() => expect(assign).toHaveBeenCalledTimes(1));
    expect(assign).toHaveBeenCalledWith("/preview?documentKey=DOC-A&versionId=7#blk-0002");
    Object.defineProperty(window, "location", { configurable: true, value: originalLocation });
  });

  it("锚点请求失败 ⇒ 静默降级为整篇 preview（不打断用户）", async () => {
    docApi.fetchDocumentPreviewAnchors.mockRejectedValue(new Error("boom"));
    render(<DocumentQaCitationList citations={[citation()]} />);
    fireEvent.click(screen.getByRole("link", { name: "打开原文：合同.docx" }));
    await waitFor(() => expect(docApi.fetchDocumentPreviewAnchors).toHaveBeenCalledTimes(1));
    expect(window.open).toHaveBeenCalledWith(
      "/preview?documentKey=DOC-A&versionId=7",
      "_blank",
    );
    expect(docApi.fetchDocumentSource).not.toHaveBeenCalled();
  });
});
