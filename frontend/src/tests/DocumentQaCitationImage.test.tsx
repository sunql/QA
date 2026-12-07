import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// ---- 模块 mock：图片只读 API（不真发 HTTP）----
const docApi = vi.hoisted(() => ({
  fetchDocumentSource: vi.fn(),
  // 批 5d T2：含图用例不关心点击分流 ⇒ 恒走 /source 现状
  fetchDocumentPreviewAnchors: vi.fn().mockResolvedValue([]),
  isHighlightableDocument: () => false,
  fetchDocumentImages: vi.fn(),
  fetchImageBlob: vi.fn(),
}));
vi.mock("../api/document", () => docApi);

import { DocumentQaCitationList } from "../components/documents/DocumentQaCitationList";
import type { DocQaCitation } from "../types/document";

function imageCitation(overrides: Partial<DocQaCitation> = {}): DocQaCitation {
  return {
    id: 1,
    document_id: "D1",
    document_name: "扫描件.pdf",
    chunk_text: "图中文字……",
    score: 0.9,
    versionId: 7,
    blockIds: ["b_1_0003"],
    ...overrides,
  };
}

describe("引用卡片「含图」", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, "open").mockReturnValue({} as Window);
  });

  it("blockIds 命中图片块时显示含图并打开原图", async () => {
    docApi.fetchDocumentImages.mockResolvedValue([
      {
        id: 1,
        pageNumber: 2,
        sourceKind: "pdf_page",
        bbox: null,
        ocrText: "图",
        mediaUrl: "/api/v1/documents/D1/images/1/file",
      },
    ]);
    docApi.fetchImageBlob.mockResolvedValue("blob:mock-image");

    render(<DocumentQaCitationList citations={[imageCitation()]} />);

    expect(await screen.findByText(/含图/)).toBeInTheDocument();
    expect(docApi.fetchDocumentImages).toHaveBeenCalledWith(
      "D1",
      7,
      ["b_1_0003"],
    );

    fireEvent.click(screen.getByText("打开原图"));
    await waitFor(() => {
      expect(docApi.fetchImageBlob).toHaveBeenCalledWith(
        "/api/v1/documents/D1/images/1/file",
      );
    });
    expect(window.open).toHaveBeenCalledWith("blob:mock-image", "_blank", "noopener");
  });

  it("blockIds 未命中图片块 ⇒ 不显示含图", async () => {
    docApi.fetchDocumentImages.mockResolvedValue([]);

    render(<DocumentQaCitationList citations={[imageCitation()]} />);

    await waitFor(() => {
      expect(docApi.fetchDocumentImages).toHaveBeenCalledTimes(1);
    });
    expect(screen.queryByText(/含图/)).toBeNull();
  });
});
