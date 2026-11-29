/**
 * 批 0 文档上传异步化（前端）：
 * 1) 上传走 upload-async 并显示「已归档，后台处理中」
 * 2) 新端点 404 ⇒ 回落旧接口（后端未部署兼容）
 * 3) 处理中列表轮询 GET /processing 且终态停止
 *
 * 只把真实 transport 层（axios / httpClient）打桩 ⇒ 被测的
 * `api/document.ts`、`DocumentUploadModal`、`DocumentsPage` 都是**真实实现**，
 * 只有网络出口是假的（避免 mock 掉实现后测不到「有没有走 upload-async」）。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import type { AuthMeRead } from "../types/auth";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));

vi.mock("../api/client", () => ({
  httpClient: httpMock,
  apiClient: httpMock,
  normalizeError: (err: unknown) => err,
  showMessageError: vi.fn(),
  createHttpClient: () => httpMock,
  setMessageApi: vi.fn(),
}));

const axiosMock = vi.hoisted(() => ({ postForm: vi.fn(), post: vi.fn() }));
vi.mock("axios", () => ({ default: axiosMock }));

import DocumentUploadModal from "../components/documents/DocumentUploadModal";
import DocumentsPage from "../pages/DocumentsPage";
import { uploadDocumentAsync } from "../api/document";
import { useAuthStore } from "../stores/authStore";

// ---------------------------------------------------------------------------
// fixtures
// ---------------------------------------------------------------------------

const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "admin",
  displayName: "管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

const NORMAL_USER: AuthMeRead = { ...ADMIN_USER, username: "alice", roles: ["user"] };

const DOC_FIXTURE = {
  id: 7,
  documentId: "DOC-2026-007",
  documentName: "供应商质量协议",
  documentType: "CONTRACT",
  version: "v1.0",
  status: "ACTIVE",
  owner: "采购部",
  effectiveDate: null,
  securityLevel: "L1",
  storageUrl: null,
  contentHash: null,
  mimeType: "application/pdf",
  fileSize: 1024,
  previewKind: "PDF",
  vectorizedAt: null,
  aiContextEnabled: true,
  aiContextNote: null,
  createdTime: "2026-11-28T00:00:00Z",
  updatedTime: "2026-11-28T00:00:00Z",
};

const PROCESSING_QUEUED = {
  catalogId: 7,
  jobId: 42,
  stage: "PARSE",
  state: "QUEUED",
  attempt: 1,
  pageCount: null,
  durationMs: null,
  errorCode: null,
  errorMessage: null,
};

const PROCESSING_SUCCEEDED = {
  catalogId: 7,
  jobId: 42,
  stage: "INDEX",
  state: "SUCCEEDED",
  attempt: 1,
  pageCount: 12,
  durationMs: 900,
  errorCode: null,
  errorMessage: null,
};

const RECEIPT = {
  id: 7,
  documentId: "DOC-2026-007",
  jobId: 42,
  sourceStatus: "STORED",
  processingStatus: "QUEUED",
  searchStatus: "NOT_PUBLISHED",
};

function makeFile(name: string): File {
  return new File(["dummy"], name, { type: "application/pdf" });
}

async function pickFiles(...names: string[]) {
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  fireEvent.change(input, { target: { files: names.map(makeFile) } });
  for (const name of names) {
    await waitFor(() => expect(screen.getByText(name)).toBeTruthy());
  }
}

function renderModal(onUploaded = vi.fn(), onClose = vi.fn()) {
  render(
    <ConfigProvider locale={zhCN}>
      <DocumentUploadModal open onClose={onClose} onUploaded={onUploaded} />
    </ConfigProvider>,
  );
  return { onUploaded, onClose };
}

// ---------------------------------------------------------------------------
// 1) 走 upload-async
// ---------------------------------------------------------------------------

describe("文档上传异步化（批 0 前端）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER });
    httpMock.get.mockResolvedValue({ data: [] });
    httpMock.post.mockResolvedValue({ data: {} });
    axiosMock.postForm.mockResolvedValue({ data: RECEIPT });
  });

  it("上传走 upload-async 并显示「已归档，后台处理中」", async () => {
    const { onUploaded } = renderModal();

    await pickFiles("a.pdf");
    fireEvent.click(screen.getByRole("button", { name: /开始上传/ }));

    await waitFor(() => expect(screen.getByText(/已归档，后台处理中/)).toBeTruthy());

    // 走的是新端点，且带上 Idempotency-Key
    expect(axiosMock.postForm).toHaveBeenCalledTimes(1);
    const [url, form, config] = axiosMock.postForm.mock.calls[0] as [
      string,
      FormData,
      { headers: Record<string, string> },
    ];
    expect(url).toContain("/documents/upload-async");
    expect(config.headers["Idempotency-Key"]).toBeTruthy();
    // 元数据走 multipart Form 字段（不是 query 参数）
    expect(form.get("processingMode")).toBe("INDEX");
    expect(form.get("file")).toBeInstanceOf(File);

    await waitFor(() => expect(onUploaded).toHaveBeenCalled());
  });

  it("可选「仅归档」：processingMode=ARCHIVE_ONLY 且不建处理任务", async () => {
    renderModal();
    await pickFiles("a.pdf");
    fireEvent.click(screen.getByText("仅归档"));
    fireEvent.click(screen.getByRole("button", { name: /开始上传/ }));

    await waitFor(() => expect(axiosMock.postForm).toHaveBeenCalledTimes(1));
    const [, form] = axiosMock.postForm.mock.calls[0] as [string, FormData];
    expect(form.get("processingMode")).toBe("ARCHIVE_ONLY");
  });

  it("新端点 404 ⇒ 回落旧接口（后端未部署兼容）", async () => {
    axiosMock.postForm
      .mockRejectedValueOnce({ response: { status: 404, data: { detail: "Not Found" } } })
      .mockResolvedValueOnce({ data: { documentId: "DOC-LEGACY", chunks: 7 } });

    const outcome = await uploadDocumentAsync(
      makeFile("a.pdf"),
      { documentType: "CONTRACT", securityLevel: "L1" },
      "INDEX",
      "idem-1",
    );

    expect(outcome.legacy).toBe(true);
    expect(outcome.receipt).toBeNull();
    expect(outcome.legacyReceipt).toEqual({ documentId: "DOC-LEGACY", chunks: 7 });

    expect(axiosMock.postForm).toHaveBeenCalledTimes(2);
    const [asyncUrl, , asyncConfig] = axiosMock.postForm.mock.calls[0] as [
      string,
      FormData,
      { headers: Record<string, string> },
    ];
    expect(asyncUrl).toContain("/documents/upload-async");
    expect(asyncConfig.headers["Idempotency-Key"]).toBe("idem-1");

    // 回落调用保持旧接口的 query 参数约定
    const [legacyUrl] = axiosMock.postForm.mock.calls[1] as [string];
    expect(legacyUrl).toContain("/documents/upload?");
    expect(legacyUrl).toContain("documentType=CONTRACT");
  });

  it("处理中列表轮询 GET /processing 且终态停止", async () => {
    const processingCalls: string[] = [];
    httpMock.get.mockImplementation((url: string) => {
      if (url === "/documents") return Promise.resolve({ data: [DOC_FIXTURE] });
      if (url === "/documents/7/processing") {
        processingCalls.push(url);
        const first = processingCalls.length === 1;
        return Promise.resolve({ data: first ? PROCESSING_QUEUED : PROCESSING_SUCCEEDED });
      }
      return Promise.resolve({ data: [] });
    });

    render(
      <ConfigProvider locale={zhCN}>
        <DocumentsPage />
      </ConfigProvider>,
    );

    // 处理中
    await waitFor(() => expect(screen.getByText(/处理中/)).toBeTruthy(), { timeout: 5000 });
    expect(processingCalls.length).toBeGreaterThanOrEqual(1);

    // 终态（SUCCEEDED）⇒ 停止轮询
    await waitFor(() => expect(screen.getByText(/已完成/)).toBeTruthy(), { timeout: 5000 });
    const callsAtTerminal = processingCalls.length;

    await new Promise((resolve) => setTimeout(resolve, 1500));
    expect(processingCalls.length).toBe(callsAtTerminal);
  });

  it("处理失败行显示错误摘要与「重试」按钮（admin），点击调 RETRY 任务", async () => {
    httpMock.get.mockImplementation((url: string) => {
      if (url === "/documents") return Promise.resolve({ data: [DOC_FIXTURE] });
      if (url === "/documents/7/processing") {
        return Promise.resolve({
          data: {
            ...PROCESSING_QUEUED,
            state: "FAILED",
            errorCode: "PARSE_FAILED",
            errorMessage: "解析失败：文件损坏",
          },
        });
      }
      return Promise.resolve({ data: [] });
    });
    httpMock.post.mockResolvedValue({ data: { jobId: 43, deduplicated: false, state: "QUEUED" } });

    render(
      <ConfigProvider locale={zhCN}>
        <DocumentsPage />
      </ConfigProvider>,
    );

    await waitFor(() => expect(screen.getByText(/解析失败：文件损坏/)).toBeTruthy(), {
      timeout: 5000,
    });
    // ⚠️ antd 会在两个汉字按钮之间插空格（"重 试"）⇒ 用正则匹配，别用字面量。
    const retryButton = screen.getByRole("button", { name: /重\s*试/ });
    fireEvent.click(retryButton);

    await waitFor(() => {
      const call = httpMock.post.mock.calls.find(
        (args) => args[0] === "/documents/7/jobs",
      );
      expect(call).toBeTruthy();
      expect(call?.[1]).toEqual({ kind: "RETRY" });
    });
  });

  it("非 admin 不渲染「重试」按钮", async () => {
    useAuthStore.setState({ user: NORMAL_USER });
    httpMock.get.mockImplementation((url: string) => {
      if (url === "/documents") return Promise.resolve({ data: [DOC_FIXTURE] });
      if (url === "/documents/7/processing") {
        return Promise.resolve({
          data: { ...PROCESSING_QUEUED, state: "FAILED", errorMessage: "解析失败：文件损坏" },
        });
      }
      return Promise.resolve({ data: [] });
    });

    render(
      <ConfigProvider locale={zhCN}>
        <DocumentsPage />
      </ConfigProvider>,
    );

    await waitFor(() => expect(screen.getByText(/解析失败：文件损坏/)).toBeTruthy(), {
      timeout: 5000,
    });
    expect(screen.queryByRole("button", { name: /重\s*试/ })).toBeNull();
  });
});
