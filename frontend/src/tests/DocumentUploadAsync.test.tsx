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

import DocumentUploadModal, {
  buildUploadSuccessToast,
} from "../components/documents/DocumentUploadModal";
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

function renderModal(
  onUploaded = vi.fn(),
  onClose = vi.fn(),
  onPartiallyUploaded = vi.fn(),
) {
  render(
    <ConfigProvider locale={zhCN}>
      <DocumentUploadModal
        open
        onClose={onClose}
        onUploaded={onUploaded}
        onPartiallyUploaded={onPartiallyUploaded}
      />
    </ConfigProvider>,
  );
  return { onUploaded, onClose };
}

// ---------------------------------------------------------------------------
// 1) 走 upload-async
// ---------------------------------------------------------------------------

describe("文档上传异步化（批 0 前端）", () => {
  beforeEach(() => {
    // 先恢复上一个用例创建的 spy（否则 message.success 二次 spy 会叠加），再清调用记录
    vi.restoreAllMocks();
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

  // F1：ARCHIVE_ONLY 的聚合 toast 不能声称「后台处理中」（根本没排队）
  it("「仅归档」全部成功 ⇒ toast 说明「未建索引」，不得声称「后台处理中」", async () => {
    const successSpy = vi
      .spyOn(message, "success")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.success>);
    renderModal();
    await pickFiles("a.pdf", "b.pdf");
    fireEvent.click(screen.getByText("仅归档"));
    fireEvent.click(screen.getByRole("button", { name: /开始上传/ }));

    await waitFor(() => expect(successSpy).toHaveBeenCalled());
    const toast = successSpy.mock.calls.map((call) => String(call[0])).join(" | ");
    expect(toast).toContain("未建索引");
    expect(toast).not.toContain("后台处理中");
  });

  it("「建知识索引」全部成功 ⇒ toast 仍说明「后台处理中」", async () => {
    const successSpy = vi
      .spyOn(message, "success")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.success>);
    renderModal();
    await pickFiles("a.pdf");
    fireEvent.click(screen.getByRole("button", { name: /开始上传/ }));

    await waitFor(() => expect(successSpy).toHaveBeenCalled());
    const toast = successSpy.mock.calls.map((call) => String(call[0])).join(" | ");
    expect(toast).toContain("后台处理中");
  });

  // F1 的混合口径：pure helper 直测（UI 一次上传只能选一种模式 ⇒ 混合态只能单测）
  it("聚合 toast 对「后台处理中 / 仅归档」混合批次分别给数量", () => {
    expect(
      buildUploadSuccessToast([
        { archived: true, processing: true },
        { archived: true, processing: false },
      ]),
    ).toContain("后台处理中 1 个，仅归档 1 个");
    expect(
      buildUploadSuccessToast([
        { archived: true, processing: false },
        { archived: true, processing: false },
      ]),
    ).toContain("未建索引");
    expect(
      buildUploadSuccessToast([
        { archived: true, processing: true },
        { archived: true, processing: true },
      ]),
    ).toContain("后台处理中");
    expect(
      buildUploadSuccessToast([
        { archived: false, processing: false },
        { archived: false, processing: false },
      ]),
    ).toContain("批量上传完成");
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

  // F2：降级开关 DOCUMENT_ASYNC_ENABLED=false ⇒ 409「暂未启用」⇒ 必须回落旧同步接口。
  // 否则默认 flag=false 的新镜像上线后前端根本无法上传，违背灰发承诺
  //（默认 false 时行为应与旧版一致）。
  it("降级开关 409「暂未启用」⇒ 回落旧同步接口并显示旧接口成功结果", async () => {
    const successSpy = vi
      .spyOn(message, "success")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.success>);
    axiosMock.postForm
      .mockRejectedValueOnce({
        response: {
          status: 409,
          data: { detail: "异步上传暂未启用，请使用 POST /documents/upload" },
        },
      })
      .mockResolvedValueOnce({ data: { documentId: "DOC-LEGACY", chunks: 7 } });

    const { onUploaded } = renderModal();
    await pickFiles("a.pdf");
    fireEvent.click(screen.getByRole("button", { name: /开始上传/ }));

    await waitFor(() => expect(onUploaded).toHaveBeenCalled());
    expect(successSpy).toHaveBeenCalled();
    const toast = successSpy.mock.calls.map((call) => String(call[0])).join(" | ");
    // 旧接口路径 = 同步上传并建索引（archived/processing 均为 false）⇒ 聚合文案兜底
    expect(toast).toContain("批量上传完成");

    // 两次 postForm：先新端点（409），再旧端点回落
    expect(axiosMock.postForm).toHaveBeenCalledTimes(2);
    const [asyncUrl] = axiosMock.postForm.mock.calls[0] as [string];
    const [legacyUrl] = axiosMock.postForm.mock.calls[1] as [string];
    expect(asyncUrl).toContain("/documents/upload-async");
    // 弹窗未填元数据 ⇒ 旧接口 URL 无 query 串；关键是它走的是旧端点而非异步端点
    expect(legacyUrl).toContain("/documents/upload");
    expect(legacyUrl).not.toContain("upload-async");
  });

  // F2 反向：同是 409，但文案不是「暂未启用」= 幂等键冲突（同键不同内容）
  // ⇒ 回落会重复上传，必须原样报错。
  it("幂等键冲突 409（无「暂未启用」）⇒ 报错且**不**回落旧接口", async () => {
    axiosMock.postForm.mockRejectedValueOnce({
      response: { status: 409, data: { detail: "幂等键冲突：同键已用于不同内容" } },
    });

    const { onUploaded } = renderModal();
    await pickFiles("a.pdf");
    fireEvent.click(screen.getByRole("button", { name: /开始上传/ }));

    await waitFor(() => expect(screen.getByText(/幂等键冲突/)).toBeTruthy());

    expect(axiosMock.postForm).toHaveBeenCalledTimes(1);
    const [onlyUrl] = axiosMock.postForm.mock.calls[0] as [string];
    expect(onlyUrl).toContain("/documents/upload-async");
    expect(onUploaded).not.toHaveBeenCalled();
  });

  // F2 组合：仅归档 + 开关关闭 ⇒ 回落旧同步接口（旧接口总是同步上传并建索引，
  // 是该降级路径的已知固有限制 M7）——只要求不崩溃、正常返回旧接口回执。
  it("「仅归档」+ 降级开关关闭 ⇒ 回落旧接口正常返回（已知同步索引限制，不崩溃）", async () => {
    axiosMock.postForm
      .mockRejectedValueOnce({
        response: {
          status: 409,
          data: { detail: "异步上传暂未启用，请使用 POST /documents/upload" },
        },
      })
      .mockResolvedValueOnce({ data: { documentId: "DOC-LEGACY", chunks: 7 } });

    const outcome = await uploadDocumentAsync(
      makeFile("a.pdf"),
      { documentType: "CONTRACT", securityLevel: "L1" },
      "ARCHIVE_ONLY",
      "idem-arch",
    );

    expect(outcome.legacy).toBe(true);
    expect(outcome.receipt).toBeNull();
    expect(outcome.legacyReceipt).toEqual({ documentId: "DOC-LEGACY", chunks: 7 });
    expect(axiosMock.postForm).toHaveBeenCalledTimes(2);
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

  // F2：非 admin 拿到诊断字段为 null 时，不能显示「未知错误」
  it("非 admin 失败行且诊断字段为 null ⇒ 显示「处理失败，请联系管理员」", async () => {
    useAuthStore.setState({ user: NORMAL_USER });
    httpMock.get.mockImplementation((url: string) => {
      if (url === "/documents") return Promise.resolve({ data: [DOC_FIXTURE] });
      if (url === "/documents/7/processing") {
        return Promise.resolve({
          data: {
            ...PROCESSING_QUEUED,
            state: "FAILED",
            errorCode: null,
            errorMessage: null,
          },
        });
      }
      return Promise.resolve({ data: [] });
    });

    render(
      <ConfigProvider locale={zhCN}>
        <DocumentsPage />
      </ConfigProvider>,
    );

    await waitFor(() => expect(screen.getByText(/处理失败，请联系管理员/)).toBeTruthy(), {
      timeout: 5000,
    });
    expect(screen.queryByText("未知错误")).toBeNull();
  });

  // 回归：404 = 该文档没有处理任务（仅归档 / 旧上传）⇒ 终态，停止轮询
  it("处理进度 404 ⇒ 视为无常驻任务并停止轮询（不当作可重试错误）", async () => {
    const processingCalls: string[] = [];
    httpMock.get.mockImplementation((url: string) => {
      if (url === "/documents") return Promise.resolve({ data: [DOC_FIXTURE] });
      if (url === "/documents/7/processing") {
        processingCalls.push(url);
        return Promise.reject({ status: 404, detail: "该文档没有处理任务" });
      }
      return Promise.resolve({ data: [] });
    });

    render(
      <ConfigProvider locale={zhCN}>
        <DocumentsPage />
      </ConfigProvider>,
    );

    await waitFor(() => expect(processingCalls.length).toBe(1), { timeout: 5000 });
    // 1s 起步的下一轮不应发生（404 是终态）
    await new Promise((resolve) => setTimeout(resolve, 1200));
    expect(processingCalls.length).toBe(1);
  });
});

// ---------------------------------------------------------------------------
// 用户报告（2026-11-29）：重复内容上传被当成「失败」，还提示「可只重试失败项」
// ---------------------------------------------------------------------------

describe("重复内容（409 uq_document_catalog_content_hash）按「跳过」计，不算失败", () => {
  /** 后端 upload-async 的真实 409 形状（DomainError ⇒ {error, detail}）。 */
  const DUPLICATE_409 = {
    response: {
      status: 409,
      data: {
        error: "文档内容重复：该文件已作为文档「DOC-203B7FEB25B4」入库（唯一索引 uq_document_catalog_content_hash），请勿重复上传同一文件",
        detail: null,
      },
    },
  };

  beforeEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER });
    httpMock.get.mockResolvedValue({ data: [] });
    httpMock.post.mockResolvedValue({ data: {} });
  });

  it("单个重复文件 ⇒ 标「跳过」、汇总不出现「失败」、按钮不提示重试", async () => {
    axiosMock.postForm.mockRejectedValue(DUPLICATE_409);
    const warnSpy = vi
      .spyOn(message, "warning")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.warning>);
    const successSpy = vi
      .spyOn(message, "success")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.success>);

    renderModal();
    await pickFiles("采购与供应商控制程序.pdf");
    fireEvent.click(screen.getByRole("button", { name: /开始上传/ }));

    // 行内显示「跳过」而不是「失败」
    await waitFor(() => expect(screen.getByText("跳过")).toBeTruthy());
    expect(screen.queryByText("失败")).toBeNull();
    // 后端的可操作文案要透传给用户（告诉他们已存在哪份文档）
    expect(screen.getByText(/DOC-203B7FEB25B4/)).toBeTruthy();
    // 汇总：如实说「跳过 1」，不能出现「失败」
    const warning = warnSpy.mock.calls.map((call) => String(call[0])).join(" | ");
    expect(warning).toContain("跳过 1");
    expect(warning).not.toContain("失败");
    // 也不许把「什么都没入库」说成 success
    expect(successSpy).not.toHaveBeenCalled();
    // 主按钮不能变成「重试失败项」（没有失败项可重试）
    expect(screen.queryByRole("button", { name: /重试失败项/ })).toBeNull();
    expect(screen.getByRole("button", { name: /开始上传/ })).toBeTruthy();
  });

  it("混合：1 个新文件成功 + 1 个重复 ⇒ 汇总如实给出「成功 1 / 跳过 1」，不提示重试", async () => {
    axiosMock.postForm.mockResolvedValueOnce({ data: RECEIPT });
    axiosMock.postForm.mockRejectedValueOnce(DUPLICATE_409);
    const warnSpy = vi
      .spyOn(message, "warning")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.warning>);
    const successSpy = vi
      .spyOn(message, "success")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.success>);
    const partial = vi.fn();
    renderModal(vi.fn(), vi.fn(), partial);

    await pickFiles("新文件.pdf", "采购与供应商控制程序.pdf");
    fireEvent.click(screen.getByRole("button", { name: /开始上传/ }));

    await waitFor(() => expect(screen.getByText("跳过")).toBeTruthy());
    const toast = [...warnSpy.mock.calls, ...successSpy.mock.calls]
      .map((call) => String(call[0]))
      .join(" | ");
    expect(toast).toContain("跳过 1");
    expect(toast).not.toContain("失败");
    // 仍有 1 个真的入库了 ⇒ 列表必须刷新；但弹窗要留着让用户看到「跳过」原因
    await waitFor(() => expect(partial).toHaveBeenCalled());
  });
});

// ---------------------------------------------------------------------------
// 用户报告（2026-11-29）：上传成功但「文档名称重复」，没有任何提示
// ---------------------------------------------------------------------------

describe("同名文档提示（后端 nameConflict，非阻断）", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER });
    httpMock.get.mockResolvedValue({ data: [] });
    httpMock.post.mockResolvedValue({ data: {} });
  });

  it("回执带 nameConflict ⇒ 行内提示同名文档 id，弹窗保持打开展示", async () => {
    axiosMock.postForm.mockResolvedValue({
      data: {
        ...RECEIPT,
        nameConflict: {
          documentId: "DOC-203B7FEB25B4",
          documentName: "采购与供应商控制程序.pdf",
        },
      },
    });
    vi.spyOn(message, "warning").mockReturnValue(
      1 as unknown as ReturnType<typeof message.warning>,
    );
    const partial = vi.fn();
    renderModal(vi.fn(), vi.fn(), partial);

    await pickFiles("采购与供应商控制程序.pdf");
    fireEvent.click(screen.getByRole("button", { name: /开始上传/ }));

    await waitFor(() => expect(screen.getByText(/已有同名文档/)).toBeTruthy());
    expect(screen.getByText(/DOC-203B7FEB25B4/)).toBeTruthy();
    expect(screen.getByText(/换版/)).toBeTruthy();
    // 弹窗不能被关掉（关了用户就看不到提示）；列表仍要刷新
    await waitFor(() => expect(partial).toHaveBeenCalled());
  });

  it("无 nameConflict ⇒ 不出现同名提示（不加噪音）", async () => {
    axiosMock.postForm.mockResolvedValue({ data: { ...RECEIPT, nameConflict: null } });
    vi.spyOn(message, "success").mockReturnValue(
      1 as unknown as ReturnType<typeof message.success>,
    );
    renderModal();
    await pickFiles("全新文档.pdf");
    fireEvent.click(screen.getByRole("button", { name: /开始上传/ }));

    await waitFor(() => expect(axiosMock.postForm).toHaveBeenCalledTimes(1));
    expect(screen.queryByText(/已有同名文档/)).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// 用户报告（2026-11-29）：进页面控制台一排 /processing 404
// ---------------------------------------------------------------------------

describe("处理进度轮询：已向量化的行不再白问（404 噪音来源）", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER });
    httpMock.post.mockResolvedValue({ data: {} });
  });

  it("已向量化（vectorizedAt 非空）⇒ 一次 /processing 都不发", async () => {
    // 用户 2026-11-29 看到的那排 404：13 份文档全是已建好索引的老文档
    const indexedDoc = {
      ...DOC_FIXTURE,
      id: 99,
      documentId: "DOC-OLD",
      vectorizedAt: "2026-11-21T13:13:16Z",
    };
    const requested: string[] = [];
    httpMock.get.mockImplementation((url: string) => {
      requested.push(url);
      if (url === "/documents") return Promise.resolve({ data: [indexedDoc] });
      return Promise.resolve({ data: [] });
    });

    render(
      <ConfigProvider locale={zhCN}>
        <DocumentsPage />
      </ConfigProvider>,
    );

    await waitFor(() => expect(requested).toContain("/documents"));
    await new Promise((resolve) => setTimeout(resolve, 1200));
    expect(requested.filter((url) => url.includes("/processing"))).toEqual([]);
  });

  it("未向量化 ⇒ 仍会问（功能不回退；404 为终态只问一次）", async () => {
    const requested: string[] = [];
    httpMock.get.mockImplementation((url: string) => {
      requested.push(url);
      if (url === "/documents") return Promise.resolve({ data: [DOC_FIXTURE] });
      if (url === "/documents/7/processing") {
        return Promise.reject({ status: 404, detail: "该文档没有处理任务" });
      }
      return Promise.resolve({ data: [] });
    });

    render(
      <ConfigProvider locale={zhCN}>
        <DocumentsPage />
      </ConfigProvider>,
    );

    await waitFor(() =>
      expect(requested.filter((url) => url.includes("/processing")).length).toBeGreaterThan(0),
    );
  });

  it("未向量化的**老**文档也会问（保住老失败任务的「重试」入口，不用时间窗）", async () => {
    const oldUnvectorized = {
      ...DOC_FIXTURE,
      id: 98,
      documentId: "DOC-OLD-FAILED",
      createdTime: "2026-11-01T00:00:00Z",
      updatedTime: "2026-11-01T00:00:00Z",
      vectorizedAt: null,
    };
    const requested: string[] = [];
    httpMock.get.mockImplementation((url: string) => {
      requested.push(url);
      if (url === "/documents") return Promise.resolve({ data: [oldUnvectorized] });
      return Promise.resolve({ data: [] });
    });

    render(
      <ConfigProvider locale={zhCN}>
        <DocumentsPage />
      </ConfigProvider>,
    );

    await waitFor(() =>
      expect(requested).toContain("/documents/98/processing"),
    );
  });
});
