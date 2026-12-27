/** G1 语义发布管理页：只读降级 + 校验详情 + 写操作入口。
 *
 * 判据：
 * 1. 非 admin **看不到**写操作（校验/激活/归档/回滚）——与后端 admin-only 同口径；
 * 2. 详情抽屉展示 **severity × result**（两者正交，不能只看一个）；
 * 3. 激活走二次确认（不可逆操作）。
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { describe, expect, it, vi, beforeEach } from "vitest";
import i18n from "../i18n/i18n";
import SemanticReleasePage from "../pages/SemanticReleasePage";
import { useAuthStore } from "../stores/authStore";

const api = vi.hoisted(() => ({
  listSemanticReleases: vi.fn(),
  getSemanticRelease: vi.fn(),
  listSemanticReleaseChecks: vi.fn(),
  createSemanticReleaseDraft: vi.fn(),
  validateSemanticRelease: vi.fn(),
  activateSemanticRelease: vi.fn(),
  archiveSemanticRelease: vi.fn(),
  rollbackSemanticRelease: vi.fn(),
  listKnowledgeDrafts: vi.fn(),
}));
vi.mock("../api/semanticRelease", () => ({
  listSemanticReleases: api.listSemanticReleases,
  getSemanticRelease: api.getSemanticRelease,
  listSemanticReleaseChecks: api.listSemanticReleaseChecks,
  createSemanticReleaseDraft: api.createSemanticReleaseDraft,
  validateSemanticRelease: api.validateSemanticRelease,
  activateSemanticRelease: api.activateSemanticRelease,
  archiveSemanticRelease: api.archiveSemanticRelease,
  rollbackSemanticRelease: api.rollbackSemanticRelease,
}));
vi.mock("../api/knowledgeDrafts", () => ({
  listKnowledgeDrafts: api.listKnowledgeDrafts,
}));

const ROW = {
  id: 7,
  version: "v-2026.11.22-1",
  domainCode: "PROCUREMENT",
  status: "DRAFT",
  schemaVersion: "2",
  manifestHash: "abcdef1234567890",
  createdBy: "admin",
  createdTime: "2026-11-22T10:00:00Z",
  activatedTime: null,
};

function renderPage(entry: string = "/semantic-release") {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <MemoryRouter initialEntries={[entry]}>
          <SemanticReleasePage />
        </MemoryRouter>
      </ConfigProvider>
    </I18nextProvider>,
  );
}

describe("SemanticReleasePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listSemanticReleases.mockResolvedValue({ rows: [ROW], total: 1 });
    api.listKnowledgeDrafts.mockResolvedValue([]);
  });

  it("非 admin：可看列表，但没有写操作", async () => {
    useAuthStore.setState({ user: { username: "u", roles: ["analyst"] } as never });

    renderPage();

    await waitFor(() => expect(screen.getByText("v-2026.11.22-1")).toBeTruthy());
    expect(screen.getByText(/仅管理员可执行发布写操作/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /激\s*活/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /校\s*验/ })).toBeNull();
  });

  it("admin：详情抽屉展示 severity 与 result 两列", async () => {
    useAuthStore.setState({ user: { username: "admin", roles: ["admin"] } as never });
    api.getSemanticRelease.mockResolvedValue({
      ...ROW,
      manifest: { classes: [1, 2], joins: [1] },
    });
    api.listSemanticReleaseChecks.mockResolvedValue({
      rows: [
        {
          id: 1,
          releaseId: 7,
          checkCode: "METRIC_SOURCE_PRESENT",
          severity: "WARNING",
          result: "FAIL",
          detail: { metric: "交付及时率" },
        },
      ],
      total: 1,
    });

    renderPage();
    await waitFor(() => expect(screen.getByText("v-2026.11.22-1")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /详\s*情/ }));

    await waitFor(() => expect(screen.getByText("METRIC_SOURCE_PRESENT")).toBeTruthy());
    expect(screen.getByText("WARNING")).toBeTruthy();
    expect(screen.getByText("FAIL")).toBeTruthy();
  });

  it("admin：激活需二次确认", async () => {
    useAuthStore.setState({ user: { username: "admin", roles: ["admin"] } as never });
    api.activateSemanticRelease.mockResolvedValue({ release: ROW, blockers: [], warnings: [] });

    renderPage();
    await waitFor(() => expect(screen.getByText("v-2026.11.22-1")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /激\s*活/ }));

    await waitFor(() => expect(screen.getByText(/激活后该域内其余版本将被归档/)).toBeTruthy());
    expect(api.activateSemanticRelease).not.toHaveBeenCalled();
  });
  it("?releaseId= 深链：不在当前列表页也独立打开详情抽屉", async () => {
    useAuthStore.setState({ user: { username: "admin", roles: ["admin"] } as never });
    api.listSemanticReleases.mockResolvedValue({ rows: [], total: 0 });
    api.getSemanticRelease.mockResolvedValue({
      ...ROW,
      id: 7,
      manifest: { classes: [1] },
    });
    api.listSemanticReleaseChecks.mockResolvedValue({ rows: [], total: 0 });

    renderPage("/semantic-release?releaseId=7");

    await waitFor(() => expect(api.getSemanticRelease).toHaveBeenCalledWith(7));
    expect(await screen.findByTestId("semantic-release-source-draft")).toBeTruthy();
    expect(api.listKnowledgeDrafts).toHaveBeenCalledWith(
      expect.objectContaining({ releaseId: 7, limit: 200, silentErrors: true }),
    );
    // 定位详情不得调用任何语义发布写接口
    for (const write of [
      api.createSemanticReleaseDraft,
      api.validateSemanticRelease,
      api.activateSemanticRelease,
      api.archiveSemanticRelease,
      api.rollbackSemanticRelease,
    ]) {
      expect(write).not.toHaveBeenCalled();
    }
  });

  it("来源草稿反查：命中显示草稿链接；空态说明准确", async () => {
    useAuthStore.setState({ user: { username: "admin", roles: ["admin"] } as never });
    api.getSemanticRelease.mockResolvedValue({ ...ROW, id: 7, manifest: {} });
    api.listSemanticReleaseChecks.mockResolvedValue({ rows: [], total: 0 });
    api.listKnowledgeDrafts.mockResolvedValue([
      {
        draftKey: "ont08-7",
        status: "PUBLISHED",
        baseReleaseId: 3,
        createdBy: "admin",
        items: [],
        releaseId: 7,
      },
    ]);

    renderPage();
    await waitFor(() => expect(screen.getByText("v-2026.11.22-1")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /详\s*情/ }));

    const link = await screen.findByTestId("semantic-release-open-draft-ont08-7");
    expect(link.getAttribute("href")).toBe(
      "/ontology?tab=drafts&draftKey=ont08-7",
    );
  });

  it("来源草稿为空时显示准确空态（不伪造来源）", async () => {
    useAuthStore.setState({ user: { username: "admin", roles: ["admin"] } as never });
    api.getSemanticRelease.mockResolvedValue({ ...ROW, id: 7, manifest: {} });
    api.listSemanticReleaseChecks.mockResolvedValue({ rows: [], total: 0 });

    renderPage();
    await waitFor(() => expect(screen.getByText("v-2026.11.22-1")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /详\s*情/ }));

    expect(
      await screen.findByText(/该版本无来源草稿/),
    ).toBeTruthy();
  });

  it("多条来源草稿 ⇒ 告警且不自动挑选", async () => {
    useAuthStore.setState({ user: { username: "admin", roles: ["admin"] } as never });
    api.getSemanticRelease.mockResolvedValue({ ...ROW, id: 7, manifest: {} });
    api.listSemanticReleaseChecks.mockResolvedValue({ rows: [], total: 0 });
    api.listKnowledgeDrafts.mockResolvedValue([
      { draftKey: "a-1", status: "PUBLISHED", baseReleaseId: null, createdBy: "x", items: [] },
      { draftKey: "a-2", status: "PUBLISHED", baseReleaseId: null, createdBy: "y", items: [] },
    ]);

    renderPage();
    await waitFor(() => expect(screen.getByText("v-2026.11.22-1")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /详\s*情/ }));

    expect(await screen.findByText(/对应多条草稿记录/)).toBeTruthy();
    expect(screen.getByTestId("semantic-release-open-draft-a-1")).toBeTruthy();
    expect(screen.getByTestId("semantic-release-open-draft-a-2")).toBeTruthy();
  });

  it("列表 403 / 404（开关关闭）分别显示明确说明", async () => {
    useAuthStore.setState({ user: { username: "u", roles: ["analyst"] } as never });
    api.listSemanticReleases.mockRejectedValueOnce({ status: 403, message: "not allowed" });
    renderPage();
    expect(await screen.findByText(/无权查看语义发布管理/)).toBeTruthy();

    api.listSemanticReleases.mockRejectedValueOnce({ status: 404, message: "not found" });
    renderPage();
    expect(await screen.findByText(/语义发布管理未启用/)).toBeTruthy();
  });
});
