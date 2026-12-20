import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// ---- 模块 mock（照 chatStoreDocQa.test.ts 的既有模式）----

const docApi = vi.hoisted(() => ({
  fetchDocumentSource: vi.fn(),
  // 批 5d T2：点击分流要先判格式；既有用例都断言 /source 路径 ⇒ 一律 false（不看扩展名）
  fetchDocumentPreviewAnchors: vi.fn().mockResolvedValue([]),
  isHighlightableDocument: () => false,
  // 引用卡片会按 blockIds 查图片对象（批 4b T6）——默认无图，不影响本文件断言
  fetchDocumentImages: vi.fn().mockResolvedValue([]),
  fetchImageBlob: vi.fn(),
  searchDocumentsQa: vi.fn(),
}));
vi.mock("../api/document", () => docApi);

const chatApi = vi.hoisted(() => ({
  sendMessage: vi.fn(),
  sendMessageStream: vi.fn(),
  resumeMultiStepRun: vi.fn(),
}));
vi.mock("../api/chat", () => chatApi);

const historyApi = vi.hoisted(() => ({
  listChatSessions: vi.fn(),
  loadSessionMessages: vi.fn(),
  deleteSessionHistory: vi.fn(),
}));
vi.mock("../api/chatHistory", () => historyApi);

const persist = vi.hoisted(() => ({
  readLastSessionId: vi.fn<(channel: string) => string | null>(() => null),
  writeLastSessionId: vi.fn<(channel: string, sessionId: string | null) => void>(),
  readLastChannel: vi.fn<() => string | null>(() => null),
  writeLastChannel: vi.fn<(channel: string) => void>(),
  readHistoryPanelOpen: vi.fn<() => boolean>(() => false),
  writeHistoryPanelOpen: vi.fn<(open: boolean) => void>(),
}));
vi.mock("../stores/persistChatUiState", () => persist);

import { DocumentQaCitationList } from "../components/documents/DocumentQaCitationList";
import { useChatStore } from "../stores/chatStore";
import type { DocQaCitation } from "../types/document";

// 带 v2 锚点（versionId + 定位字段）的引用
function versionedCitation(overrides: Partial<DocQaCitation> = {}): DocQaCitation {
  return {
    id: 1,
    document_id: "DOC-A",
    document_name: "采购管理办法",
    chunk_text: "第三章 供应商准入……",
    score: 0.85,
    versionId: 7,
    parseRunId: 3,
    pageNumber: 3,
    sectionName: "供应商准入",
    paragraphNo: 2,
    blockIds: ["b-1"],
    ...overrides,
  };
}

describe("DocumentQaCitationList（引用卡片：位置 + 点回当时版本）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    docApi.fetchDocumentSource.mockResolvedValue({
      url: "blob:mock-source",
      filename: "doc-a.pdf",
      revoke: vi.fn(),
    });
    vi.spyOn(window, "open").mockReturnValue({} as Window);
  });

  it("渲染含 pageNumber/sectionName 的引用 ⇒ 显示位置文本（第 3 页 · 供应商准入）", () => {
    render(<DocumentQaCitationList citations={[versionedCitation()]} />);
    const location = screen.getByTestId("doc-qa-citation-location");
    expect(location.textContent).toContain("第 3 页");
    expect(location.textContent).toContain("供应商准入");
    expect(location.textContent).toContain("·");
  });

  it("只有章节没有页码 ⇒ 只显示章节；两者都无 ⇒ 不渲染位置副标题", () => {
    const { rerender } = render(
      <DocumentQaCitationList
        citations={[versionedCitation({ pageNumber: null })]}
      />,
    );
    expect(screen.getByTestId("doc-qa-citation-location").textContent).toBe("供应商准入");

    rerender(
      <DocumentQaCitationList
        citations={[versionedCitation({ pageNumber: null, sectionName: null })]}
      />,
    );
    expect(screen.queryByTestId("doc-qa-citation-location")).toBeNull();
  });

  it("v2 引用（versionId 非 null）⇒ 点击走 /source 并带 versionId；v1 引用 ⇒ 走当前版（不带 versionId）", async () => {
    const { rerender } = render(
      <DocumentQaCitationList citations={[versionedCitation()]} />,
    );
    fireEvent.click(screen.getByRole("link", { name: "打开原文：采购管理办法" }));
    await waitFor(() => {
      expect(docApi.fetchDocumentSource).toHaveBeenCalledTimes(1);
    });
    // ⚠️ Task 2 硬验收：必须直调 /source（不能改走 /preview —— PDF/图片经
    // /preview 会 302 到 /source，后端**已保留 versionId**；真正丢版本的是
    // 「blob URL 的 query 被浏览器丢弃」⇒ 直调 /source 才带得住版本）
    expect(docApi.fetchDocumentSource).toHaveBeenCalledWith("DOC-A", "inline", 7);
    expect(window.open).toHaveBeenCalledWith("blob:mock-source", "_blank");

    rerender(
      <DocumentQaCitationList
        citations={[versionedCitation({ id: 2, versionId: null })]}
      />,
    );
    fireEvent.click(screen.getByRole("link", { name: "打开原文：采购管理办法" }));
    await waitFor(() => {
      expect(docApi.fetchDocumentSource).toHaveBeenCalledTimes(2);
    });
    expect(docApi.fetchDocumentSource).toHaveBeenLastCalledWith("DOC-A", "inline", undefined);
  });

  it("v2 引用渲染版本徽标；v1 引用不渲染", () => {
    const { rerender } = render(
      <DocumentQaCitationList citations={[versionedCitation()]} />,
    );
    expect(screen.getByTestId("doc-qa-citation-version").textContent).toBe("v7");

    rerender(
      <DocumentQaCitationList
        citations={[versionedCitation({ versionId: null })]}
      />,
    );
    expect(screen.queryByTestId("doc-qa-citation-version")).toBeNull();
  });

  it("v1 引用（无版本维度）⇒ 显式标注「版本未知」，不冒充锁定版本", () => {
    // P1-03.V1.3 A03.03：没有版本维度 ⇒ 打开的是当前版，不是引用当时那一份
    // ⇒ 卡片必须**如实标注**，不得让人误以为打开的就是被引用的那一版。
    render(
      <DocumentQaCitationList
        citations={[versionedCitation({ versionId: null })]}
      />,
    );
    expect(screen.queryByTestId("doc-qa-citation-version")).toBeNull();
    const badge = screen.getByTestId("doc-qa-citation-version-unknown");
    expect(badge.textContent).toContain("版本未知");
    expect(badge.getAttribute("title")).toContain("当前版");
  });

  it("旧数据（锚点字段 undefined）⇒ 不报错、不显示位置与版本徽标，仍可点回当前版", () => {
    const legacy: DocQaCitation = {
      id: 1,
      document_id: "DOC-B",
      document_name: "指南",
      chunk_text: "段落……",
      score: 0.62,
    };
    render(<DocumentQaCitationList citations={[legacy]} />);
    expect(screen.queryByTestId("doc-qa-citation-location")).toBeNull();
    expect(screen.queryByTestId("doc-qa-citation-version")).toBeNull();
    fireEvent.click(screen.getByRole("link", { name: "打开原文：指南" }));
    return waitFor(() => {
      expect(docApi.fetchDocumentSource).toHaveBeenCalledWith("DOC-B", "inline", undefined);
    });
  });
});

describe("历史回放还原引用卡片", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({
      messages: [],
      sessionId: "docqa-test",
      loading: false,
      datasourceId: null,
      error: null,
      sessions: [],
      sessionsLoading: false,
      sessionsError: null,
      historyPanelOpen: false,
      channel: "doc_qa",
    });
  });

  it("历史端点带 citations 的 assistant 行 ⇒ 回放后消息上还原引用（含锚点字段）", async () => {
    historyApi.loadSessionMessages.mockResolvedValue({
      sessionId: "docqa-test",
      messages: [
        {
          id: 101,
          role: "assistant",
          content: "依据 [1] ……",
          question: null,
          sql: null,
          createdTime: "2026-12-04T10:00:00+08:00",
          interrupted: false,
          citations: [versionedCitation()],
        },
        // chat 行形状：citations 恒 null
        {
          id: 102,
          role: "assistant",
          content: "普通回答",
          question: null,
          sql: null,
          createdTime: "2026-12-04T10:01:00+08:00",
          interrupted: false,
          citations: null,
        },
      ],
    });

    const outcome = await useChatStore.getState().loadSessionMessages("docqa-test");
    expect(outcome).toBe("loaded");

    const messages = useChatStore.getState().messages;
    expect(messages[0].citations).not.toBeNull();
    expect(messages[0].citations?.[0]?.versionId).toBe(7);
    expect(messages[0].citations?.[0]?.pageNumber).toBe(3);
    // citations 为 null 的行按「无引用」还原
    expect(messages[1].citations).toBeNull();

    // 还原后的引用能正常渲染成卡片（含位置文本）
    const citations = messages[0].citations;
    expect(citations).not.toBeNull();
    render(<DocumentQaCitationList citations={citations as DocQaCitation[]} />);
    expect(screen.getByTestId("doc-qa-citation-location").textContent).toContain("第 3 页");
  });

  it("脏数据（引用条目缺必填字段）⇒ 收窄丢弃，按「无引用」处理，不炸", async () => {
    historyApi.loadSessionMessages.mockResolvedValue({
      sessionId: "docqa-test",
      messages: [
        {
          id: 201,
          role: "assistant",
          content: "脏数据行",
          question: null,
          sql: null,
          createdTime: "2026-12-04T10:00:00+08:00",
          interrupted: false,
          // wiki 形状（无 document_id）+ 非数组：都被收窄成 null
          citations: [{ id: 1, pageId: "p-1", title: "wiki 页" }, "garbage"],
        },
      ],
    });
    await useChatStore.getState().loadSessionMessages("docqa-test");
    expect(useChatStore.getState().messages[0].citations).toBeNull();
  });
});
