/**
 * 批 1 文档版本（前端）：
 * 1) admin 可见「换版」并提交到 POST /versions（multipart + Idempotency-Key）
 * 2) 非 admin 不渲染「换版」按钮
 * 3) 同字节 409 ⇒ 显示后端 message（含当前版本号文案），不静默
 * 4) 版本抽屉渲染状态标签：现行/处理中/已被替换
 * 5) 处理中行显示「vN 处理中」（processing.versionNo）
 *
 * 与 `DocumentUploadAsync.test.tsx` 同款做法：只打桩真实 transport（axios /
 * httpClient），被测的 api/document.ts、DocumentUploadModal、DocumentsPage、
 * DocumentVersionDrawer 均为真实实现。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider, message } from "antd";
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
import DocumentVersionDrawer from "../components/documents/DocumentVersionDrawer";
import DocumentsPage from "../pages/DocumentsPage";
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
  // 必须是**刚创建**的时间：处理进度轮询只问最近 30 分钟内的文档
  //（老文档没有在跑的任务，问它们只会打出一排 404）。
  createdTime: new Date().toISOString(),
  updatedTime: new Date().toISOString(),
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

const PROCESSING_QUEUED_V2 = { ...PROCESSING_QUEUED, versionNo: 2, versionLabel: "v2.0" };

const VERSION_RECEIPT = {
  catalogId: 7,
  versionId: 3,
  versionNo: 2,
  versionLabel: "v2.0",
  jobId: 43,
  sourceStatus: "STORED",
  processingStatus: "QUEUED",
  publishedStatus: "PENDING",
};

const VERSION_ROWS = [
  {
    id: 3,
    versionNo: 3,
    versionLabel: "v3.0",
    status: "PENDING",
    sha256: "bbb",
    mimeType: "application/pdf",
    fileSize: 2048,
    effectiveAt: "2026-12-01",
    createdBy: "1",
    createdAt: "2026-11-29T03:00:00Z",
  },
  {
    id: 2,
    versionNo: 2,
    versionLabel: "v2.0",
    status: "PUBLISHED",
    sha256: "aaa",
    mimeType: "application/pdf",
    fileSize: 1024,
    effectiveAt: null,
    createdBy: "1",
    createdAt: "2026-11-28T03:00:00Z",
  },
  {
    id: 1,
    versionNo: 1,
    versionLabel: "v1.0",
    status: "SUPERSEDED",
    sha256: "000",
    mimeType: "application/pdf",
    fileSize: 512,
    effectiveAt: null,
    createdBy: "1",
    createdAt: "2026-11-27T03:00:00Z",
  },
];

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

/** DocumentsPage 首屏：文档列表 + 处理进度（404 = 无常驻任务）及其它列表接口。 */
function mockPageLoads(overrides: {
  docs?: unknown[];
  processing?: unknown;
} = {}) {
  httpMock.get.mockImplementation((url: string) => {
    if (url === "/documents") return Promise.resolve({ data: overrides.docs ?? [DOC_FIXTURE] });
    if (url === "/documents/7/processing") {
      if ("processing" in overrides) return Promise.resolve({ data: overrides.processing });
      return Promise.reject({ status: 404, detail: "该文档没有处理任务" });
    }
    return Promise.resolve({ data: [] });
  });
}

function renderPage() {
  render(
    <ConfigProvider locale={zhCN}>
      <DocumentsPage />
    </ConfigProvider>,
  );
}

// ---------------------------------------------------------------------------
// 1) admin 换版入口 + multipart 提交
// ---------------------------------------------------------------------------

describe("文档版本（批 1 前端）", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER });
    axiosMock.postForm.mockResolvedValue({ data: VERSION_RECEIPT });
    mockPageLoads();
  });

  it("UI-01：使用 PageHeader 输出唯一 h1 主标题与操作区，不重复输出面包屑", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByTestId("page-header")).toBeInTheDocument());
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("文档中心");
    expect(screen.getByRole("button", { name: /新建文档/ })).toBeInTheDocument();
    expect(screen.queryByTestId("center-breadcrumb")).toBeNull();
  });

  it("admin 可见「换版」并提交到 POST /versions（multipart + Idempotency-Key）", async () => {
    const successSpy = vi
      .spyOn(message, "success")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.success>);
    renderPage();

    await waitFor(() => expect(screen.getByText("供应商质量协议")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /换\s*版/ }));

    await waitFor(() =>
      expect(screen.getByText(/换版：供应商质量协议（当前 v1\.0）/)).toBeTruthy(),
    );

    await pickFiles("new.pdf");
    fireEvent.click(screen.getByRole("button", { name: /确认换版/ }));

    await waitFor(() => expect(axiosMock.postForm).toHaveBeenCalledTimes(1));
    const [url, form, config] = axiosMock.postForm.mock.calls[0] as [
      string,
      FormData,
      { headers: Record<string, string> },
    ];
    expect(url).toContain("/documents/7/versions");
    expect(config.headers["Idempotency-Key"]).toBeTruthy();
    expect(form.get("file")).toBeInstanceOf(File);

    await waitFor(() => expect(successSpy).toHaveBeenCalled());
    const toast = successSpy.mock.calls.map((call) => String(call[0]).trim()).join(" | ");
    expect(toast).toContain("v2 已登记，后台处理中");
  });

  // 2) 非 admin 无换版入口
  it("非 admin 不渲染「换版」按钮", async () => {
    useAuthStore.setState({ user: NORMAL_USER });
    renderPage();

    await waitFor(() => expect(screen.getByText("供应商质量协议")).toBeTruthy());
    expect(screen.queryByRole("button", { name: /换\s*版/ })).toBeNull();
    // 版本历史对所有人开放
    expect(screen.getByRole("button", { name: /版本历史/ })).toBeTruthy();
  });

  // 3) 同字节 409 不静默
  it("同字节 409 ⇒ 显示后端 message（含当前版本号文案），不静默", async () => {
    const errorSpy = vi
      .spyOn(message, "error")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    axiosMock.postForm.mockRejectedValueOnce({
      response: {
        status: 409,
        data: {
          detail: "与当前发布版本内容相同：v1.0，请上传不同内容的文件",
        },
      },
    });

    render(
      <ConfigProvider locale={zhCN}>
        <DocumentUploadModal
          open
          versionMode={{
            catalogId: 7,
            documentName: "供应商质量协议",
            currentVersion: "v1.0",
          }}
          onClose={vi.fn()}
          onUploaded={vi.fn()}
        />
      </ConfigProvider>,
    );

    await pickFiles("same.pdf");
    fireEvent.click(screen.getByRole("button", { name: /确认换版/ }));

    await waitFor(() =>
      expect(screen.getByText(/与当前发布版本内容相同：v1\.0/)).toBeTruthy(),
    );
    expect(errorSpy).toHaveBeenCalled();
    // 失败时不得触发成功回调（弹窗保持打开展示错误）
    expect(screen.getByRole("button", { name: /重试失败项/ })).toBeTruthy();
  });

  // 4) 版本抽屉三态
  it("版本抽屉渲染状态标签：现行/处理中/已被替换", async () => {
    httpMock.get.mockResolvedValue({ data: VERSION_ROWS });

    render(
      <ConfigProvider locale={zhCN}>
        <DocumentVersionDrawer
          open
          catalogId={7}
          documentName="供应商质量协议"
          onClose={vi.fn()}
        />
      </ConfigProvider>,
    );

    await waitFor(() => expect(screen.getByText("v2.0")).toBeTruthy());
    expect(screen.getByText("现行")).toBeTruthy();
    expect(screen.getByText("处理中")).toBeTruthy();
    expect(screen.getByText("已被替换")).toBeTruthy();
  });

  // 5) 处理中行显示版本号
  it("处理中行显示「vN 处理中」（processing.versionNo）", async () => {
    useAuthStore.setState({ user: NORMAL_USER });
    mockPageLoads({ processing: PROCESSING_QUEUED_V2 });
    renderPage();

    await waitFor(() => expect(screen.getByText(/v2 处理中/)).toBeTruthy(), {
      timeout: 5000,
    });
  });
});
