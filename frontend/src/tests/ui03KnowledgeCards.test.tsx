/** UI-03 · 知识卡版本与状态（V17 文档目录 / 语义检索卡）。
 *
 * 覆盖：
 * - 文档列表状态列显示中文状态标签（有效 / 已失效），不直接显示 ACTIVE/EXPIRED；
 * - 语义检索结果卡片展示版本与中文状态（从已加载目录匹配；未知不伪造）；
 * - formatDocumentStatus 未知值回退原文、空值返回状态未知。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

import DocumentsPage from "../pages/DocumentsPage";
import { useAuthStore } from "../stores/authStore";
import { i18n } from "../i18n";
import { formatDocumentStatus } from "../utils/documentStatus";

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

const DOC_ACTIVE = {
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
  vectorizedAt: "2026-12-01T00:00:00Z",
  aiContextEnabled: true,
  aiContextNote: null,
  createdTime: "2026-11-01T00:00:00Z",
  updatedTime: "2026-12-01T00:00:00Z",
};

const DOC_EXPIRED = {
  ...DOC_ACTIVE,
  id: 8,
  documentId: "DOC-2026-008",
  documentName: "历史旧版协议",
  version: "v2.0",
  status: "EXPIRED",
};

function mockPageLoads() {
  httpMock.get.mockImplementation((url: string) => {
    if (url === "/documents") return Promise.resolve({ data: [DOC_ACTIVE, DOC_EXPIRED] });
    if (url.startsWith("/documents/7/processing") || url.startsWith("/documents/8/processing")) {
      return Promise.reject({ status: 404, detail: "该文档没有处理任务" });
    }
    return Promise.resolve({ data: [] });
  });
}

function renderPage() {
  return render(
    <ConfigProvider locale={zhCN}>
      <DocumentsPage />
    </ConfigProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  useAuthStore.setState({ user: ADMIN_USER });
  mockPageLoads();
  httpMock.post.mockResolvedValue({ data: [] });
});

describe("UI-03 · 知识卡版本与状态", () => {
  it("文档列表状态列使用中文状态标签（有效 / 已失效），版本列保留", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("供应商质量协议")).toBeTruthy());
    const activeRow = screen.getByText("供应商质量协议").closest("tr") as HTMLElement;
    expect(within(activeRow).getByText("有效")).toBeInTheDocument();
    expect(within(activeRow).getByText("v1.0")).toBeInTheDocument();
    expect(within(activeRow).queryByText("ACTIVE")).toBeNull();

    const expiredRow = screen.getByText("历史旧版协议").closest("tr") as HTMLElement;
    expect(within(expiredRow).getByText("已失效")).toBeInTheDocument();
    expect(within(expiredRow).getByText("v2.0")).toBeInTheDocument();
    expect(within(expiredRow).queryByText("EXPIRED")).toBeNull();
  });

  it("语义检索结果卡片展示版本与中文状态；未知文档不伪造版本/状态", async () => {
    httpMock.post.mockResolvedValue({
      data: [
        {
          document_id: "DOC-2026-007",
          document_name: "供应商质量协议",
          chunk_text: "质量条款内容",
          score: 0.92,
        },
        {
          document_id: "DOC-UNKNOWN",
          document_name: "未在目录中的文档",
          chunk_text: "其它片段",
          score: 0.45,
        },
      ],
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("供应商质量协议")).toBeTruthy());

    fireEvent.click(screen.getByRole("tab", { name: "语义检索" }));
    const box = await screen.findByPlaceholderText(
      "输入问题，从已上传文档中检索相关内容...",
    );
    fireEvent.change(box, { target: { value: "质量条款" } });
    fireEvent.click(screen.getByRole("button", { name: /检\s*索/ }));

    const knownCard = await screen.findByTestId("ui03-knowledge-card-DOC-2026-007");
    expect(knownCard).toHaveTextContent("v1.0");
    expect(knownCard).toHaveTextContent("有效");

    const unknownCard = await screen.findByTestId("ui03-knowledge-card-DOC-UNKNOWN");
    expect(unknownCard).toHaveTextContent("版本未知");
    expect(unknownCard).toHaveTextContent("状态未知");
    expect(unknownCard).not.toHaveTextContent("有效");
  });

  it("formatDocumentStatus：已知值中文、未知值回退原文、空值状态未知", () => {
    const t = (key: string) => i18n.t(key);
    expect(formatDocumentStatus("ACTIVE", t)).toBe("有效");
    expect(formatDocumentStatus("EXPIRED", t)).toBe("已失效");
    expect(formatDocumentStatus("CUSTOM", t)).toBe("CUSTOM");
    expect(formatDocumentStatus(null, t)).toBe("状态未知");
  });
});
