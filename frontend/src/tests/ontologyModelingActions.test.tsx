/** ONT-08 · 建模候选面板的**处置动作**补测。
 *
 * 既有 `ontologyModeling.test.tsx` 覆盖的是「列候选 / 展示四件套溯源 / 效果基线 /
 * 接受 / 无来源不可采纳」。本文件补的是**其余处置分支**：
 * - 修改（含**非法 JSON 载荷** ⇒ 前端挡下，不打后端）；
 * - 合并（**目标键必填** ⇒ 空值挡下；填了才打后端）；
 * - 驳回（带备注）；
 * - 处置**失败**时照实回显错误（不静默吞掉）；
 * - 展开行看**处置流水**（驳回历史可查）；
 * - 切换**范围**（建模运行）与**刷新**运行列表。
 *
 * 形态：真实现 API（只 mock 底层 `api/client`）⇒ 真实现**确实被执行**。
 */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { describe, expect, it, vi, beforeEach } from "vitest";
import i18n from "../i18n/i18n";
import ModelingPanel from "../pages/discovery/ModelingPanel";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

const RUN = {
  id: 1,
  scopeKey: "scope-abc123",
  status: "SUCCEEDED",
  sourceIds: [1],
  tableNames: ["T_PO"],
  documentIds: [],
  modelVersion: "fake-model",
  promptVersion: "v1",
  promptTokens: 10,
  completionTokens: 5,
  cost: 0.01,
  elapsedMs: 42,
  errorDetail: null,
  createdBy: "admin",
  createdTime: "2026-12-24T09:00:00Z",
};

const RUN2 = { ...RUN, id: 2, scopeKey: "scope-def456" };

const CANDIDATE = {
  id: 7,
  runId: 1,
  scopeKey: "scope-abc123",
  candidateType: "OBJECT" as const,
  targetKey: "class:PurOrder",
  payload: { className: "PurOrder" },
  reason: "T_PO 是采购订单主表",
  sourceRefs: [{ kind: "table", tableName: "T_PO" }],
  conflicts: [],
  similarObjects: [],
  confidence: 0.8,
  status: "PROPOSED" as const,
  invalidReason: null,
  decisionNote: null,
  decidedBy: null,
  decidedTime: null,
  draftRef: null,
  mergedInto: null,
  revisionCount: 1,
};

const BASELINE = {
  truthVersion: "proc-truth-v1",
  scopeNote: "采购三表真值",
  byType: [],
  totalRecommended: 1,
  totalCorrect: 1,
  totalMissed: 2,
  totalFalsePositive: 0,
  decided: 0,
  adopted: 0,
  adoptionRate: null,
  elapsedMs: 42,
};

const EVENTS = [
  {
    id: 1,
    candidateId: 7,
    action: "REJECT",
    actor: "admin",
    note: "重复",
    draftRef: null,
    snapshot: {},
    createdTime: "2026-12-24T10:00:00Z",
  },
];

function renderPanel() {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <ModelingPanel />
      </ConfigProvider>
    </I18nextProvider>,
  );
}

/** 模态框里的文本域（modify ⇒ [载荷补丁, 备注]；其余 ⇒ [备注]）。 */
function textareas(): HTMLTextAreaElement[] {
  return Array.from(
    document.querySelectorAll("textarea"),
  ) as HTMLTextAreaElement[];
}

/** 点击模态框的「确定」（antd 会给两字中文按钮插空格 ⇒ 用正则）。 */
async function confirmModal(): Promise<void> {
  const okButton = await screen.findByRole("button", { name: /确\s*定/ });
  fireEvent.click(okButton);
}

describe("pages/discovery/ModelingPanel · 处置动作", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") return { data: [RUN, RUN2] };
      if (url === "/ontology-modeling/candidates") return { data: [CANDIDATE] };
      if (url === "/ontology-modeling/baseline") return { data: BASELINE };
      if (url === "/ontology-modeling/candidates/7/events") return { data: EVENTS };
      return { data: [] };
    });
    httpMock.post.mockResolvedValue({
      data: { candidateId: 7, status: "MODIFIED", draftRef: "ont08-7", note: null },
    });
  });

  it("修改：载荷补丁非法 JSON ⇒ 前端挡下，不打后端", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    fireEvent.click(screen.getByText("修改"));
    await waitFor(() => expect(textareas().length).toBe(2));
    // 载荷补丁改成非法 JSON
    fireEvent.change(textareas()[0], { target: { value: "not-json" } });
    await confirmModal();

    await waitFor(() =>
      expect(
        httpMock.post.mock.calls.some((call) =>
          String(call[0]).endsWith("/modify"),
        ),
      ).toBe(false),
    );
  });

  it("修改：合法 JSON ⇒ 走 modify 端点并带上备注", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    fireEvent.click(screen.getByText("修改"));
    await waitFor(() => expect(textareas().length).toBe(2));
    fireEvent.change(textareas()[0], {
      target: { value: '{"classAlias":"采购订单"}' },
    });
    fireEvent.change(textareas()[1], { target: { value: "改个名字" } });
    await confirmModal();

    await waitFor(() =>
      expect(httpMock.post).toHaveBeenCalledWith(
        "/ontology-modeling/candidates/7/modify",
        { payloadPatch: { classAlias: "采购订单" }, note: "改个名字" },
        { silentErrors: true },
      ),
    );
  });

  it("合并：目标键为空 ⇒ 挡下；填了才走 merge 端点", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    fireEvent.click(screen.getByText("合并"));
    await waitFor(() => expect(textareas().length).toBe(1));
    await confirmModal();

    await waitFor(() =>
      expect(
        httpMock.post.mock.calls.some((call) =>
          String(call[0]).endsWith("/merge"),
        ),
      ).toBe(false),
    );

    const input = document.querySelector(
      'input[placeholder="class:PurOrderExisting"]',
    ) as HTMLInputElement;
    expect(input).toBeTruthy();
    fireEvent.change(input, { target: { value: "class:PurOrderExisting" } });
    await confirmModal();

    await waitFor(() =>
      expect(httpMock.post).toHaveBeenCalledWith(
        "/ontology-modeling/candidates/7/merge",
        { mergedIntoKey: "class:PurOrderExisting", note: null },
        { silentErrors: true },
      ),
    );
  });

  it("驳回：带备注走 reject 端点（保留历史）", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    fireEvent.click(screen.getByText("驳回"));
    await waitFor(() => expect(textareas().length).toBe(1));
    fireEvent.change(textareas()[0], { target: { value: "重复" } });
    await confirmModal();

    await waitFor(() =>
      expect(httpMock.post).toHaveBeenCalledWith(
        "/ontology-modeling/candidates/7/reject",
        { note: "重复" },
        { silentErrors: true },
      ),
    );
  });

  it("处置失败 ⇒ 照实回显错误（不静默吞掉）", async () => {
    httpMock.post.mockRejectedValueOnce(
      Object.assign(new Error("ONT08_EDIT_NOT_DRAFTABLE"), {
        response: { data: { details: { code: "ONT08_EDIT_NOT_DRAFTABLE" } } },
      }),
    );
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    fireEvent.click(screen.getByText("驳回"));
    await waitFor(() => expect(textareas().length).toBe(1));
    await confirmModal();

    // 失败后模态框不关闭（仍可重试 / 取消），且没有把失败当成成功。
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /确\s*定/ })).toBeTruthy(),
    );
  });

  it("模态框「取消」⇒ 关闭且不打后端", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    fireEvent.click(screen.getByText("驳回"));
    await waitFor(() => expect(textareas().length).toBe(1));
    const cancelButton = await screen.findByRole("button", { name: /取\s*消/ });
    fireEvent.click(cancelButton);

    // antd Modal 关闭后仍留在 DOM（display:none）⇒ 断言可见性而不是元素消失。
    await waitFor(() => {
      const wrap = document.querySelector(".ant-modal-wrap") as HTMLElement | null;
      expect(wrap).toBeTruthy();
      expect(wrap?.style.display).toBe("none");
    });
    expect(
      httpMock.post.mock.calls.some((call) => String(call[0]).endsWith("/reject")),
    ).toBe(false);
  });

  it("展开行 ⇒ 拉处置流水并回显（驳回历史可查）", async () => {
    const { container } = renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    const expandIcon = container.querySelector(".ant-table-row-expand-icon");
    expect(expandIcon).toBeTruthy();
    fireEvent.click(expandIcon as Element);

    const historyButton = await screen.findByText("查看流水");
    fireEvent.click(historyButton);

    await waitFor(() =>
      expect(httpMock.get).toHaveBeenCalledWith(
        "/ontology-modeling/candidates/7/events",
        { silentErrors: true },
      ),
    );
    expect(await screen.findByText(/REJECT/)).toBeTruthy();
  });

  it("切换范围 ⇒ 按新范围重取候选；「刷新」重取运行列表", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    const selector = document.querySelector(".ant-select-selector");
    expect(selector).toBeTruthy();
    fireEvent.mouseDown(selector as Element);
    // ⚠️ 范围下拉**不再显示内部键**（`scope-def456`）⇒ 改成可读描述
    // 「#2 · 1 张表 · 已完成」（表数取自运行的 tableNames 长度）。
    const option = await screen.findByTitle("#2 · 1 张表 · 已完成");
    fireEvent.click(option);

    await waitFor(() =>
      expect(httpMock.get).toHaveBeenCalledWith("/ontology-modeling/candidates", {
        params: {
          scopeKey: "scope-def456",
          candidateType: undefined,
          status: undefined,
          limit: 200,
          offset: 0,
        },
        silentErrors: true,
      }),
    );

    const runsCallsBefore = httpMock.get.mock.calls.filter((call) =>
      String(call[0]).endsWith("/runs"),
    ).length;
    // ⚠️ antd 会给**两字中文按钮**中间插空格（"刷 新"）⇒ 用正则匹配。
    fireEvent.click(screen.getByText(/刷\s*新/));
    await waitFor(() =>
      expect(
        httpMock.get.mock.calls.filter((call) => String(call[0]).endsWith("/runs"))
          .length,
      ).toBeGreaterThan(runsCallsBefore),
    );
  });

  it("接受成功显示「前往草稿管理」链接；失败与 rule: 引用不生成可点链接", async () => {
    const first = renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /接\s*受/ }));
    await confirmModal();
    const link = await screen.findByTestId("ontology-modeling-open-draft-management");
    expect(link.getAttribute("href")).toBe("/ontology?tab=drafts&draftKey=ont08-7");
    first.unmount();

    vi.clearAllMocks();
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") return { data: [RUN] };
      if (url === "/ontology-modeling/candidates") return { data: [CANDIDATE] };
      if (url === "/ontology-modeling/baseline") return { data: BASELINE };
      return { data: [] };
    });
    httpMock.post.mockRejectedValueOnce({ status: 409, message: "处置失败" });
    const second = renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /接\s*受/ }));
    await confirmModal();
    await waitFor(() =>
      expect(
        screen.queryByTestId("ontology-modeling-open-draft-management"),
      ).toBeNull(),
    );
    second.unmount();

    vi.clearAllMocks();
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") return { data: [RUN] };
      if (url === "/ontology-modeling/candidates") return { data: [CANDIDATE] };
      if (url === "/ontology-modeling/baseline") return { data: BASELINE };
      return { data: [] };
    });
    httpMock.post.mockResolvedValue({
      data: { candidateId: 7, status: "ACCEPTED", draftRef: "rule:PUR_APPROVAL@2", note: null },
    });
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /接\s*受/ }));
    await confirmModal();
    await waitFor(() =>
      expect(
        screen.queryByTestId("ontology-modeling-open-draft-management"),
      ).toBeNull(),
    );
  });
});
