/** 合同条款候选复核页（批 4a Task 7）。
 *
 * 覆盖：
 * 1) 渲染候选行（条款号 / 页码 / 状态）；
 * 2) 非 admin 无确认 / 拒绝按钮；
 * 3) 锚点跳原文：以 evidenceRefs.documentId + versionId 调 fetchDocumentSource；
 * 4) 确认：调 review API（{decision:"ACCEPT"}）成功后刷新列表。
 *
 * 形态照 `DiscoveryReviewPage.test.tsx`：mock api 模块 + I18nextProvider +
 * MemoryRouter + ConfigProvider。
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n/i18n";
import ContractClauseReviewPage from "../pages/ContractClauseReviewPage";
import { useAuthStore } from "../stores/authStore";

const api = vi.hoisted(() => ({
  listContractClauses: vi.fn(),
  reviewContractClause: vi.fn(),
}));
vi.mock("../api/contractClauses", () => api);

const docApi = vi.hoisted(() => ({
  fetchDocumentSource: vi.fn(),
  statusOf: vi.fn(),
}));
vi.mock("../api/document", () => docApi);

const CANDIDATE = {
  id: 101,
  catalogId: 7,
  versionId: 42,
  status: "CANDIDATE",
  clauseNo: "5.2",
  clauseType: "payment",
  title: "付款条款",
  content: "甲方应于验收后三十日内付款。",
  amount: "100000",
  effectiveDate: null,
  counterparty: "供应商A",
  pageNumber: 1,
  blockIds: ["b_1_0001"],
  confidence: 0.93,
  llmModel: "deepseek-flash",
  evidenceRefs: [
    {
      documentId: "DOC-CONTRACT-1",
      versionId: 42,
      parseRunId: 9,
      pageNumber: 1,
      blockIds: ["b_1_0001"],
    },
  ],
  extractedBy: "extractor",
  reviewedBy: null,
  reviewedTime: null,
  contentHash: "abc",
  createdTime: "2026-12-05T10:00:00Z",
  updatedTime: "2026-12-05T10:00:00Z",
};

function setRoles(roles: string[]): void {
  useAuthStore.setState({ user: { username: "u", roles } as never });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <I18nextProvider i18n={i18n}>
        <ConfigProvider locale={zhCN}>
          <ContractClauseReviewPage />
        </ConfigProvider>
      </I18nextProvider>
    </MemoryRouter>,
  );
}

describe("ContractClauseReviewPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listContractClauses.mockResolvedValue({ rows: [CANDIDATE], total: 1 });
    docApi.statusOf.mockImplementation(() => 0);
    docApi.fetchDocumentSource.mockResolvedValue({
      url: "blob:mock",
      filename: "contract.pdf",
      revoke: vi.fn(),
    });
    vi.spyOn(window, "open").mockReturnValue({} as Window);
  });

  it("渲染候选行：条款号 / 页码 / 状态可见", async () => {
    setRoles(["admin"]);

    renderPage();

    await waitFor(() => expect(screen.getByText("5.2")).toBeTruthy());
    expect(screen.getByText("第 1 页")).toBeTruthy();
    expect(screen.getByText("CANDIDATE")).toBeTruthy();
  });

  it("非 admin：无确认 / 拒绝按钮", async () => {
    setRoles(["analyst"]);

    renderPage();

    await waitFor(() => expect(screen.getByText("5.2")).toBeTruthy());
    expect(screen.queryByRole("button", { name: /确\s*认/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /拒\s*绝/ })).toBeNull();
  });

  it("锚点跳原文：以 evidenceRefs.documentId + versionId 调用 /source", async () => {
    setRoles(["admin"]);

    renderPage();

    await waitFor(() => expect(screen.getByText("5.2")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /原\s*文/ }));

    await waitFor(() =>
      expect(docApi.fetchDocumentSource).toHaveBeenCalledWith(
        "DOC-CONTRACT-1",
        "inline",
        42,
      ),
    );
  });

  it("确认：调用 review API 带 ACCEPT，成功后刷新列表", async () => {
    setRoles(["admin"]);
    api.reviewContractClause.mockResolvedValue({ ...CANDIDATE, status: "ACCEPTED" });

    renderPage();
    await waitFor(() => expect(screen.getByText("5.2")).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: /确\s*认/ }));
    await waitFor(() => expect(screen.getByPlaceholderText(/复核备注/)).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /确\s*认\s*条\s*款/ }));

    await waitFor(() =>
      expect(api.reviewContractClause).toHaveBeenCalledWith(101, {
        decision: "ACCEPT",
        note: null,
      }),
    );
    await waitFor(() => expect(api.listContractClauses).toHaveBeenCalledTimes(2));
  });
});
