/**
 * 作业指导书最小复核页（批 2b-iii-b Task 6）。
 *
 * 覆盖 21 个用例（原 18 + 批量部分/全成功/全失败回归 3）：
 * 1) 复核包渲染：图文关系候选 + 绘图证据 + 问题代码三块都在；
 * 2) 问题代码红/黄高亮（内容级=红，页码/版式提示=黄）；
 * 3) admin 可见「确认 / 拒绝」，非 admin 只读（无判定按钮、无多选列）；
 * 4) 批量决策：后端无批量端点 ⇒ 前端按条循环调用决策端点（N 次）并刷新复核包；
 * 5) 409 CAS 冲突：展示后端文案并刷新复核包；
 * 6) UNKNOWN 版式：显示模板重选下拉（候选来自 templateCandidates）；
 * 7) 加载失败：展示后端错误文案；
 * 8) 空态：没有关系候选 / 无证据 / 无问题代码。
 *
 * 测法：只打桩 transport（`../api/client` 的 httpClient），被测的
 * `api/workbookReview.ts` 与页面均为**真实实现** ⇒ 顺带钉住端点路径与请求体。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider, message } from "antd";
import zhCN from "antd/locale/zh_CN";
import { MemoryRouter, Route, Routes } from "react-router-dom";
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

import WorkInstructionReviewPage from "../pages/WorkInstructionReviewPage";
import WorkInstructionReviewEntry from "../components/documents/WorkInstructionReviewEntry";
import { useAuthStore } from "../stores/authStore";
import { enUS, zhCN as zhDict } from "../i18n";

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

const RELATION = {
  id: 11,
  versionId: 3,
  parseRunId: 5,
  stepBlockId: 42,
  figureNo: "图5",
  evidenceId: 101,
  role: "ILLUSTRATION",
  matchBasis: "图号匹配",
  reviewStatus: "CANDIDATE",
  revision: 1730000000000000,
  updatedAt: null,
};

const RELATION_2 = {
  ...RELATION,
  id: 12,
  figureNo: "图6",
  evidenceId: 102,
  revision: 1730000000000001,
};

const EVIDENCE = {
  id: 101,
  versionId: 3,
  parseRunId: 5,
  sheetName: "OP20",
  cellRange: "D8:E12",
  objectId: "obj-1",
  anchorType: "one_cell",
  pageCoords: null,
  objectRole: "ILLUSTRATION",
  extractedText: "冲压前示意图",
  mediaKey: "media/abc.png",
  previewKey: null,
  sourceType: "native_xlsx",
  confirmationStatus: "AUTO",
  mediaSha256: null,
  mediaSize: null,
};

const EVIDENCE_2 = {
  ...EVIDENCE,
  id: 102,
  sheetName: "OP40",
  cellRange: "B2:C6",
  extractedText: "冲压后示意图",
};

const ISSUE = {
  id: 21,
  versionId: 3,
  parseRunId: 5,
  blockId: 42,
  issueCode: "MISSING_FIELD",
  detail: { field: "capacity", sheet: "OP20" },
  reviewStatus: "OPEN",
  updatedAt: null,
};

const ISSUE_PAGE = {
  ...ISSUE,
  id: 22,
  issueCode: "DUPLICATE_PAGE",
  detail: { page_no: 30, sheets: ["OP30", "OP35"] },
};

const TEMPLATE_CANDIDATES = [
  { templateKey: "stamping", templateName: "冲压", score: 0.62 },
  { templateKey: "injection", templateName: "注塑", score: 0.41 },
];

/** 命中版式的复核包（默认用例）。 */
const BUNDLE = {
  template: {
    templateKey: "stamping",
    templateName: "冲压",
    score: 0.83,
    status: "MATCHED",
    candidates: TEMPLATE_CANDIDATES,
  },
  templateStatus: "MATCHED",
  templateCandidates: TEMPLATE_CANDIDATES,
  issues: [ISSUE, ISSUE_PAGE],
  relations: [RELATION, RELATION_2],
  evidence: [EVIDENCE, EVIDENCE_2],
};

/** 版式未识别的复核包（低置信 ⇒ 人工重选）。 */
const BUNDLE_UNKNOWN = {
  ...BUNDLE,
  template: null,
  templateStatus: "UNKNOWN",
};

/** 空复核包。 */
const BUNDLE_EMPTY = {
  ...BUNDLE,
  template: null,
  templateStatus: "UNKNOWN",
  issues: [],
  relations: [],
  evidence: [],
};

const REVIEW_URL = "/documents/7/workbook/review";

/** 让 httpClient.get 按 URL 分派（复核包 vs 其它）。 */
function mockBundle(bundle: unknown) {
  httpMock.get.mockImplementation((url: string) => {
    if (url === REVIEW_URL) return Promise.resolve({ data: bundle });
    return Promise.resolve({ data: [] });
  });
}

function renderPage() {
  return render(
    <ConfigProvider locale={zhCN}>
      <MemoryRouter initialEntries={["/documents/workbook-review/7"]}>
        <Routes>
          <Route
            path="/documents/workbook-review/:catalogId"
            element={<WorkInstructionReviewPage />}
          />
        </Routes>
      </MemoryRouter>
    </ConfigProvider>,
  );
}

describe("作业指导书复核页（批 2b-iii-b Task 6）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER });
    mockBundle(BUNDLE);
  });

  // -------------------------------------------------------------------------
  // 1) 复核包三块都渲染
  // -------------------------------------------------------------------------

  it("渲染图文关系候选 + 绘图证据 + 问题代码", async () => {
    renderPage();

    await waitFor(() => expect(screen.getByText("图5")).toBeTruthy());
    expect(screen.getByText("图6")).toBeTruthy();
    // 右栏：图文关系候选（匹配依据 + 证据位置）
    expect(screen.getAllByText("图号匹配").length).toBe(2);
    // 左栏：绘图证据（工作表!单元格区间 + 提取文本）
    expect(screen.getAllByText("OP20!D8:E12").length).toBeGreaterThan(0);
    expect(screen.getByText(/冲压前示意图/)).toBeTruthy();
    // 问题代码两块
    expect(screen.getByText("MISSING_FIELD")).toBeTruthy();
    expect(screen.getByText("DUPLICATE_PAGE")).toBeTruthy();
  });

  // -------------------------------------------------------------------------
  // 2) 问题代码红/黄高亮
  // -------------------------------------------------------------------------

  it("问题代码按严重度着色：内容级=红，页码提示=黄", async () => {
    renderPage();

    await waitFor(() => expect(screen.getByText("MISSING_FIELD")).toBeTruthy());
    expect(screen.getByText("MISSING_FIELD").className).toContain("ant-tag-red");
    expect(screen.getByText("DUPLICATE_PAGE").className).toContain("ant-tag-gold");
  });

  // -------------------------------------------------------------------------
  // 3) admin gating
  // -------------------------------------------------------------------------

  it("admin 可见确认/拒绝按钮", async () => {
    renderPage();

    await waitFor(() => expect(screen.getByText("图5")).toBeTruthy());
    expect(screen.getByRole("button", { name: "确认 图5" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "拒绝 图5" })).toBeTruthy();
  });

  it("非 admin 只读：无判定按钮、无批量按钮、无多选列", async () => {
    useAuthStore.setState({ user: NORMAL_USER });
    renderPage();

    await waitFor(() => expect(screen.getByText("图5")).toBeTruthy());
    expect(screen.queryByRole("button", { name: "确认 图5" })).toBeNull();
    expect(screen.queryByRole("button", { name: "拒绝 图5" })).toBeNull();
    expect(screen.queryByRole("button", { name: "批量确认" })).toBeNull();
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
    // 只读视图有明确说明
    expect(screen.getByText(/仅管理员可执行/)).toBeTruthy();
  });

  // -------------------------------------------------------------------------
  // 4) 批量决策：前端按条循环调用决策端点
  // -------------------------------------------------------------------------

  it("批量确认按条循环调用决策端点（2 次）并刷新复核包", async () => {
    httpMock.post.mockResolvedValue({ data: { ...RELATION, reviewStatus: "CONFIRMED" } });
    renderPage();

    await waitFor(() => expect(screen.getByText("图5")).toBeTruthy());
    // 多选：表头全选 ⇒ 选中 2 条关系
    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[0]);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /批量确认/ })).toBeEnabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: /批量确认/ }));

    await waitFor(() => expect(httpMock.post).toHaveBeenCalledTimes(2));
    expect(httpMock.post).toHaveBeenCalledWith(
      "/documents/7/workbook/review/relations/11/decision",
      { action: "CONFIRM", expectedRevision: RELATION.revision },
      expect.anything(),
    );
    expect(httpMock.post).toHaveBeenCalledWith(
      "/documents/7/workbook/review/relations/12/decision",
      { action: "CONFIRM", expectedRevision: RELATION_2.revision },
      expect.anything(),
    );
    // 决策后刷新复核包
    await waitFor(() => expect(httpMock.get).toHaveBeenCalledTimes(2));
  });

  it("批量部分失败：一条 409 不中断后续，结果按 1 成功 / 1 失败呈现", async () => {
    const successSpy = vi
      .spyOn(message, "success")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.success>);
    const warningSpy = vi
      .spyOn(message, "warning")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.warning>);
    const errorSpy = vi
      .spyOn(message, "error")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    // 第一条关系 409（他人已复核），第二条仍应被提交并成功。
    httpMock.post.mockImplementation((url: string) => {
      if (url === "/documents/7/workbook/review/relations/11/decision") {
        return Promise.reject({
          status: 409,
          detail: "图文关系已被他人复核，请刷新后重试",
        });
      }
      return Promise.resolve({ data: { ...RELATION_2, reviewStatus: "CONFIRMED" } });
    });
    renderPage();

    await waitFor(() => expect(screen.getByText("图5")).toBeTruthy());
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /批量确认/ })).toBeEnabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: /批量确认/ }));

    // 两条都发了 POST，且各带自己的 CAS 令牌（顺序失败不短路）。
    await waitFor(() => expect(httpMock.post).toHaveBeenCalledTimes(2));
    expect(httpMock.post).toHaveBeenCalledWith(
      "/documents/7/workbook/review/relations/11/decision",
      { action: "CONFIRM", expectedRevision: RELATION.revision },
      expect.anything(),
    );
    expect(httpMock.post).toHaveBeenCalledWith(
      "/documents/7/workbook/review/relations/12/decision",
      { action: "CONFIRM", expectedRevision: RELATION_2.revision },
      expect.anything(),
    );
    // 1 成功 / 1 失败 ⇒ warning（不是 success / error），文案带真实计数。
    await waitFor(() =>
      expect(warningSpy).toHaveBeenCalledWith("批量复核完成：成功 1 条，失败 1 条"),
    );
    expect(successSpy).not.toHaveBeenCalled();
    expect(errorSpy).not.toHaveBeenCalled();
    warningSpy.mockRestore();
    successSpy.mockRestore();
    errorSpy.mockRestore();
  });

  it("批量全成功：success 提示（失败 0 条）", async () => {
    const successSpy = vi
      .spyOn(message, "success")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.success>);
    const warningSpy = vi
      .spyOn(message, "warning")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.warning>);
    const errorSpy = vi
      .spyOn(message, "error")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    httpMock.post.mockResolvedValue({
      data: { ...RELATION, reviewStatus: "CONFIRMED" },
    });
    renderPage();

    await waitFor(() => expect(screen.getByText("图5")).toBeTruthy());
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /批量确认/ })).toBeEnabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: /批量确认/ }));

    await waitFor(() =>
      expect(successSpy).toHaveBeenCalledWith("批量复核完成：成功 2 条，失败 0 条"),
    );
    expect(warningSpy).not.toHaveBeenCalled();
    expect(errorSpy).not.toHaveBeenCalled();
    successSpy.mockRestore();
    warningSpy.mockRestore();
    errorSpy.mockRestore();
  });

  it("批量全失败：error 提示（成功 0 条）", async () => {
    const successSpy = vi
      .spyOn(message, "success")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.success>);
    const warningSpy = vi
      .spyOn(message, "warning")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.warning>);
    const errorSpy = vi
      .spyOn(message, "error")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    httpMock.post.mockRejectedValue({
      status: 409,
      detail: "图文关系已被他人复核，请刷新后重试",
    });
    renderPage();

    await waitFor(() => expect(screen.getByText("图5")).toBeTruthy());
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /批量确认/ })).toBeEnabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: /批量确认/ }));

    await waitFor(() =>
      expect(errorSpy).toHaveBeenCalledWith("批量复核完成：成功 0 条，失败 2 条"),
    );
    expect(successSpy).not.toHaveBeenCalled();
    expect(warningSpy).not.toHaveBeenCalled();
    successSpy.mockRestore();
    warningSpy.mockRestore();
    errorSpy.mockRestore();
  });

  it("单条拒绝：POST 决策端点带 expectedRevision（CAS 令牌）", async () => {
    httpMock.post.mockResolvedValue({ data: { ...RELATION, reviewStatus: "REJECTED" } });
    renderPage();

    await waitFor(() => expect(screen.getByText("图5")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "拒绝 图5" }));

    await waitFor(() =>
      expect(httpMock.post).toHaveBeenCalledWith(
        "/documents/7/workbook/review/relations/11/decision",
        { action: "REJECT", expectedRevision: RELATION.revision },
        expect.anything(),
      ),
    );
  });

  it("确认后刷新复核包（证据确认状态随之同步）", async () => {
    httpMock.post.mockResolvedValue({ data: { ...RELATION, reviewStatus: "CONFIRMED" } });
    // 第二次拉取返回已确认的复核包（后端确认链同事务同步证据状态）
    let calls = 0;
    httpMock.get.mockImplementation((url: string) => {
      if (url !== REVIEW_URL) return Promise.resolve({ data: [] });
      calls += 1;
      if (calls === 1) return Promise.resolve({ data: BUNDLE });
      return Promise.resolve({
        data: {
          ...BUNDLE,
          relations: [{ ...RELATION, reviewStatus: "CONFIRMED" }, RELATION_2],
          evidence: [{ ...EVIDENCE, confirmationStatus: "CONFIRMED" }, EVIDENCE_2],
        },
      });
    });
    renderPage();

    await waitFor(() => expect(screen.getByText("图5")).toBeTruthy());
    expect(screen.getAllByText("AUTO").length).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "确认 图5" }));

    await waitFor(() => expect(httpMock.get).toHaveBeenCalledTimes(2));
    // 关系状态 + 证据确认状态都变成 CONFIRMED（后端确认链同事务同步）
    await waitFor(() =>
      expect(screen.getAllByText("CONFIRMED").length).toBeGreaterThanOrEqual(2),
    );
  });

  it("admin 可关闭问题代码（POST resolve 端点）", async () => {
    httpMock.post.mockResolvedValue({ data: { ...ISSUE, reviewStatus: "RESOLVED" } });
    renderPage();

    await waitFor(() => expect(screen.getByText("MISSING_FIELD")).toBeTruthy());
    fireEvent.click(
      screen.getByRole("button", { name: "标记已解决 MISSING_FIELD" }),
    );

    await waitFor(() =>
      expect(httpMock.post).toHaveBeenCalledWith(
        "/documents/7/workbook/review/issues/21/resolve",
        {},
        expect.anything(),
      ),
    );
  });

  // -------------------------------------------------------------------------
  // 5) 409 CAS 冲突
  // -------------------------------------------------------------------------

  it("409 冲突：展示后端文案并刷新复核包", async () => {
    httpMock.post.mockRejectedValue({
      status: 409,
      detail: "图文关系已被他人复核，请刷新后重试",
    });
    renderPage();

    await waitFor(() => expect(screen.getByText("图5")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "确认 图5" }));

    await waitFor(() =>
      expect(screen.getByText("图文关系已被他人复核，请刷新后重试")).toBeTruthy(),
    );
    // 冲突后刷新（拿到最新 revision）
    await waitFor(() => expect(httpMock.get).toHaveBeenCalledTimes(2));
  });

  // -------------------------------------------------------------------------
  // 6) UNKNOWN 版式 ⇒ 模板重选下拉
  // -------------------------------------------------------------------------

  it("版式未识别：提示并提供模板重选下拉", async () => {
    mockBundle(BUNDLE_UNKNOWN);
    renderPage();

    await waitFor(() =>
      expect(screen.getByText(/版式未识别或置信度不足/)).toBeTruthy(),
    );
    expect(document.querySelector(".ant-select-selector")).toBeTruthy();
    expect(screen.getByRole("button", { name: /重跑关联/ })).toBeTruthy();
  });

  it("选定版式后 POST reassign-template 并刷新复核包", async () => {
    mockBundle(BUNDLE_UNKNOWN);
    httpMock.post.mockResolvedValue({
      data: { status: "REASSIGNED", templateKey: "stamping", steps: 3 },
    });
    renderPage();

    await waitFor(() =>
      expect(screen.getByText(/版式未识别或置信度不足/)).toBeTruthy(),
    );
    const select = document.querySelector(".ant-select-selector") as HTMLElement;
    fireEvent.mouseDown(select);
    const option = await screen.findByText(/冲压/, {
      selector: ".ant-select-item-option-content",
    });
    fireEvent.click(option);
    fireEvent.click(screen.getByRole("button", { name: /重跑关联/ }));

    await waitFor(() =>
      expect(httpMock.post).toHaveBeenCalledWith(
        "/documents/7/workbook/reassign-template",
        { templateKey: "stamping" },
        expect.anything(),
      ),
    );
  });

  // -------------------------------------------------------------------------
  // 7) 加载失败
  // -------------------------------------------------------------------------

  it("加载失败：展示后端错误文案", async () => {
    httpMock.get.mockRejectedValue({
      status: 404,
      detail: "作业指导书尚未解析完成",
    });
    renderPage();

    await waitFor(() =>
      expect(screen.getByText("作业指导书尚未解析完成")).toBeTruthy(),
    );
    expect(screen.getByText("加载复核包失败")).toBeTruthy();
  });

  // -------------------------------------------------------------------------
  // 8) 空态
  // -------------------------------------------------------------------------

  it("空态：没有关系候选 / 无绘图证据 / 无问题代码", async () => {
    mockBundle(BUNDLE_EMPTY);
    renderPage();

    await waitFor(() => expect(screen.getByText("暂无图文关系候选")).toBeTruthy());
    expect(screen.getByText("暂无绘图证据")).toBeTruthy();
    expect(screen.getByText("暂无问题代码")).toBeTruthy();
  });
});

// ---------------------------------------------------------------------------
// 文档目录入口可见性（Excel 家族 / MIME 未知才显示）
// ---------------------------------------------------------------------------

describe("作业指导书复核入口", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("PDF 等非 Excel 文档不显示入口", () => {
    render(
      <ConfigProvider locale={zhCN}>
        <MemoryRouter>
          <WorkInstructionReviewEntry catalogId={7} mimeType="application/pdf" />
        </MemoryRouter>
      </ConfigProvider>,
    );
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("xlsx 文档显示入口", () => {
    render(
      <ConfigProvider locale={zhCN}>
        <MemoryRouter>
          <WorkInstructionReviewEntry
            catalogId={7}
            mimeType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          />
        </MemoryRouter>
      </ConfigProvider>,
    );
    expect(screen.getByRole("button", { name: /作业指导书复核/ })).toBeTruthy();
  });

  it("MIME 未知时显示入口（API 侧上传的 xlsx）", () => {
    render(
      <ConfigProvider locale={zhCN}>
        <MemoryRouter>
          <WorkInstructionReviewEntry catalogId={7} mimeType={null} />
        </MemoryRouter>
      </ConfigProvider>,
    );
    expect(screen.getByRole("button", { name: /作业指导书复核/ })).toBeTruthy();
  });
});

// ---------------------------------------------------------------------------
// i18n 契约：zh-CN / en-US 的 workbookReview 键集一致（缺一边 ⇒ 英文用户看裸 key）
// ---------------------------------------------------------------------------

describe("复核页 i18n 双语键集", () => {
  it("zh-CN 与 en-US 的 workbookReview 键集完全一致", () => {
    expect(Object.keys(zhDict.workbookReview).sort()).toEqual(
      Object.keys(enUS.workbookReview).sort(),
    );
  });

  it("document.workbookReview 入口文案双语都有", () => {
    expect(zhDict.document.workbookReview).toBe("作业指导书复核");
    expect(enUS.document.workbookReview).toBe("Work Instruction Review");
  });
});
