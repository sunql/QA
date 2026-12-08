/** 文档↔本体自动关联待复核页（批 1 Task 1.3 前端面）。
 *
 * 覆盖：
 * 1) 渲染待复核列表（文档号 / 对象类型 / 对象 key）；
 * 2) 点「接受」调 review API（accept=true）且该行消失；
 * 3) confidence 高亮：≥0.85 绿 / <0.85 橙。
 *
 * 形态照 `ContractClauseReview.test.tsx`：mock api 模块 + I18nextProvider +
 * MemoryRouter + ConfigProvider。
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n/i18n";
import DocumentRelationReviewPage from "../pages/DocumentRelationReviewPage";
import { useAuthStore } from "../stores/authStore";

const api = vi.hoisted(() => ({
  listDocumentRelationCandidates: vi.fn(),
  reviewDocumentRelationCandidate: vi.fn(),
}));
vi.mock("../api/documentRelationsReview", () => api);

const HIGH_ROW = {
  id: 201,
  documentId: "DOC-1",
  entityType: "ONTOLOGY_CLASS",
  entityKey: "DIM_SUPPLIER",
  relationType: "CONTRACT",
  confidence: 0.95,
  reason: "围绕供应商",
  status: "PENDING",
  extractedBy: "extractor",
  reviewedBy: null,
  reviewedTime: null,
};

const LOW_ROW = {
  id: 202,
  documentId: "DOC-2",
  entityType: "ONTOLOGY_METRIC",
  entityKey: "到货及时率",
  relationType: "SOP",
  confidence: 0.6,
  reason: "提到口径",
  status: "PENDING",
  extractedBy: "extractor",
  reviewedBy: null,
  reviewedTime: null,
};

function setRoles(roles: string[]): void {
  useAuthStore.setState({ user: { username: "u", roles } as never });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <I18nextProvider i18n={i18n}>
        <ConfigProvider locale={zhCN}>
          <DocumentRelationReviewPage />
        </ConfigProvider>
      </I18nextProvider>
    </MemoryRouter>,
  );
}

describe("DocumentRelationReviewPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listDocumentRelationCandidates.mockResolvedValue([HIGH_ROW, LOW_ROW]);
    api.reviewDocumentRelationCandidate.mockResolvedValue({
      ...HIGH_ROW,
      status: "ACCEPTED",
    });
    setRoles(["admin"]);
  });

  it("渲染待复核列表：文档号 / 对象类型 / 对象 key", async () => {
    renderPage();

    await waitFor(() => expect(screen.getByText("DOC-1")).toBeTruthy());
    expect(screen.getByText("ONTOLOGY_CLASS")).toBeTruthy();
    expect(screen.getByText("DIM_SUPPLIER")).toBeTruthy();
    expect(screen.getByText("到货及时率")).toBeTruthy();
  });

  it("点接受：调 review API（accept=true）且该行消失", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("DIM_SUPPLIER")).toBeTruthy());

    // 接受后刷新列表：只返回剩下的低置信行（模拟后端已把它移出 PENDING）。
    api.listDocumentRelationCandidates.mockResolvedValue([LOW_ROW]);

    const acceptButtons = screen.getAllByRole("button", { name: /接\s*受/ });
    fireEvent.click(acceptButtons[0]);

    await waitFor(() =>
      expect(api.reviewDocumentRelationCandidate).toHaveBeenCalledWith(201, true),
    );
    await waitFor(() => expect(screen.queryByText("DIM_SUPPLIER")).toBeNull());
    expect(screen.getByText("到货及时率")).toBeTruthy();
  });

  it("置信度高亮：≥0.85 绿 / <0.85 橙", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("0.95")).toBeTruthy());

    expect(screen.getByText("0.95").closest(".ant-tag")).toHaveClass(
      "ant-tag-green",
    );
    expect(screen.getByText("0.60").closest(".ant-tag")).toHaveClass(
      "ant-tag-orange",
    );
  });
});
