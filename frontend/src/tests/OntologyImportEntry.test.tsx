/** 本体页「导入模板」入口（菜单 / 直接链接 / 刷新后关闭 / 打开弹窗）。 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";

const ontologyApi = vi.hoisted(() => ({
  listClasses: vi.fn(),
  searchOntology: vi.fn(),
}));
vi.mock("../api/ontology", () => ontologyApi);

const importApi = vi.hoisted(() => ({
  listImportTemplates: vi.fn(),
  downloadImportTemplate: vi.fn(),
  exportCurrentOntology: vi.fn(),
  previewImportJson: vi.fn(),
  previewImportXlsx: vi.fn(),
  applyImportJson: vi.fn(),
  applyImportXlsx: vi.fn(),
  importErrorMessage: vi.fn((_e: unknown, fallback: string) => fallback),
}));
vi.mock("../components/ontology/ontologyImportApi", () => importApi);

vi.mock("../components/ontology/ClassTab", () => ({ default: () => <div>classes-tab</div> }));
vi.mock("../components/ontology/PropertyTab", () => ({ default: () => <div>properties-tab</div> }));
vi.mock("../components/ontology/MetricTab", () => ({ default: () => <div>metrics-tab</div> }));
vi.mock("../components/ontology/JoinTab", () => ({ default: () => <div>joins-tab</div> }));
vi.mock("../components/ontology/SemanticRelationTab", () => ({
  default: () => <div>relations-tab</div>,
}));
vi.mock("../components/ontology/CanvasTab", () => ({ default: () => <div>canvas-tab</div> }));
vi.mock("../components/ontology/BatchRelationModal", () => ({
  default: ({ open }: { open: boolean }) => (open ? <div>batch-relation-modal</div> : null),
}));

import OntologyPage from "../pages/OntologyPage";

const ADMIN: AuthMeRead = {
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

function renderPage(entry = "/ontology") {
  return render(
    <ConfigProvider locale={zhCN}>
      <MemoryRouter initialEntries={[entry]}>
        <Routes>
          <Route path="/ontology" element={<OntologyPage />} />
        </Routes>
      </MemoryRouter>
    </ConfigProvider>,
  );
}

describe("OntologyPage import entry", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN });
    ontologyApi.listClasses.mockResolvedValue([]);
    importApi.listImportTemplates.mockResolvedValue([]);
  });

  it("直接链接 /ontology 可见「导入模板」入口，点击打开弹窗并加载模板目录", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(ontologyApi.listClasses).toHaveBeenCalled());
    const entry = screen.getByRole("button", { name: /导入模板/ });
    await user.click(entry);
    await waitFor(() =>
      expect(screen.getByText("模板导入与确认")).toBeInTheDocument(),
    );
    expect(importApi.listImportTemplates).toHaveBeenCalled();
    expect(screen.getByText("模板下载")).toBeInTheDocument();
  });

  it("刷新（重新挂载）后弹窗保持关闭；关闭弹窗回到页面", async () => {
    const user = userEvent.setup();
    const first = renderPage();
    await waitFor(() => expect(ontologyApi.listClasses).toHaveBeenCalled());
    await user.click(screen.getByRole("button", { name: /导入模板/ }));
    await waitFor(() =>
      expect(screen.getByText("模板导入与确认")).toBeInTheDocument(),
    );
    await user.click(screen.getByRole("button", { name: /关\s*闭/ }));
    await waitFor(() =>
      expect(screen.queryByText("模板导入与确认")).not.toBeInTheDocument(),
    );
    first.unmount();

    renderPage("/ontology");
    await waitFor(() => expect(ontologyApi.listClasses).toHaveBeenCalled());
    expect(screen.queryByText("模板导入与确认")).not.toBeInTheDocument();
  });

  it("键盘 Esc 可关闭弹窗（不依赖鼠标）", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(ontologyApi.listClasses).toHaveBeenCalled());
    await user.click(screen.getByRole("button", { name: /导入模板/ }));
    await waitFor(() =>
      expect(screen.getByText("模板导入与确认")).toBeInTheDocument(),
    );
    const dialog = document.querySelector(".ant-modal-wrap") ?? document.body;
    fireEvent.keyDown(dialog, { key: "Escape", code: "Escape", keyCode: 27 });
    fireEvent.keyUp(dialog, { key: "Escape", code: "Escape", keyCode: 27 });
    await waitFor(() =>
      expect(screen.queryByText("模板导入与确认")).not.toBeInTheDocument(),
    );
  });
});
