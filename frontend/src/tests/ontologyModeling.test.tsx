/** ONT-08 · AI 辅助本体建模（前端）：API 契约 + 候选溯源 + 逐条处置。 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

import {
  acceptModelingCandidate,
  createModelingRun,
  listModelingCandidates,
  listModelingRuns,
  mergeModelingCandidate,
  modifyModelingCandidate,
  rejectModelingCandidate,
} from "../api/ontologyModeling";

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

const CANDIDATE = {
  id: 7,
  runId: 1,
  scopeKey: "scope-abc123",
  candidateType: "OBJECT" as const,
  targetKey: "class:PurOrder",
  payload: { className: "PurOrder" },
  reason: "T_PO 是采购订单主表",
  sourceRefs: [{ kind: "table", tableName: "T_PO" }],
  conflicts: [{ code: "SIMILAR_EXISTS", message: "同名类可能已存在" }],
  similarObjects: [{ objectKey: "class:PurOrderOld", name: "旧订单" }],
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
  byType: [
    {
      candidateType: "OBJECT",
      recommended: 1,
      correct: 1,
      missed: 2,
      falsePositive: 0,
    },
  ],
  totalRecommended: 1,
  totalCorrect: 1,
  totalMissed: 2,
  totalFalsePositive: 0,
  decided: 0,
  adopted: 0,
  adoptionRate: null,
  elapsedMs: 42,
};

function renderPanel() {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <ModelingPanel />
      </ConfigProvider>
    </I18nextProvider>,
  );
}

describe("api/ontologyModeling", () => {
  beforeEach(() => vi.clearAllMocks());

  it("候选列表按范围 / 类型 / 状态过滤", async () => {
    httpMock.get.mockResolvedValue({ data: [] });

    await listModelingCandidates({
      scopeKey: "scope-abc123",
      candidateType: "OBJECT",
      status: "PROPOSED",
    });

    expect(httpMock.get).toHaveBeenCalledWith("/ontology-modeling/candidates", {
      params: {
        scopeKey: "scope-abc123",
        candidateType: "OBJECT",
        status: "PROPOSED",
        limit: 200,
        offset: 0,
      },
    });
  });

  it("接受 / 修改 / 合并 / 驳回各走各的路径（只生成草稿，不发布）", async () => {
    httpMock.post.mockResolvedValue({ data: {} });

    await acceptModelingCandidate(7, { note: "ok" });
    await modifyModelingCandidate(7, { payloadPatch: { classAlias: "x" } });
    await mergeModelingCandidate(7, { mergedIntoKey: "class:PurOrderExisting" });
    await rejectModelingCandidate(7, { note: "重复" });

    expect(httpMock.post).toHaveBeenNthCalledWith(
      1,
      "/ontology-modeling/candidates/7/accept",
      { note: "ok" },
    );
    expect(httpMock.post).toHaveBeenNthCalledWith(
      2,
      "/ontology-modeling/candidates/7/modify",
      { payloadPatch: { classAlias: "x" } },
    );
    expect(httpMock.post).toHaveBeenNthCalledWith(
      3,
      "/ontology-modeling/candidates/7/merge",
      { mergedIntoKey: "class:PurOrderExisting" },
    );
    expect(httpMock.post).toHaveBeenNthCalledWith(
      4,
      "/ontology-modeling/candidates/7/reject",
      { note: "重复" },
    );
  });

  it("运行列表不带过滤（默认 50 条）", async () => {
    httpMock.get.mockResolvedValue({ data: [] });

    await listModelingRuns();

    expect(httpMock.get).toHaveBeenCalledWith("/ontology-modeling/runs", {
      params: { limit: 50, offset: 0 },
    });
  });

  it("发起建模：POST /ontology-modeling/runs（只产出候选，不发布）", async () => {
    httpMock.post.mockResolvedValue({ data: RUN });

    await createModelingRun({ sourceId: 2, tableNames: ["T_PO"] });

    expect(httpMock.post).toHaveBeenCalledWith("/ontology-modeling/runs", {
      sourceId: 2,
      tableNames: ["T_PO"],
    });
  });

  it("发起建模：表留空 ⇒ tableNames 为 null（= 全部有权表）", async () => {
    httpMock.post.mockResolvedValue({ data: RUN });

    await createModelingRun({ sourceId: 2, tableNames: null });

    expect(httpMock.post).toHaveBeenCalledWith("/ontology-modeling/runs", {
      sourceId: 2,
      tableNames: null,
    });
  });
});

describe("pages/discovery/ModelingPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") return { data: [RUN] };
      if (url === "/ontology-modeling/candidates") return { data: [CANDIDATE] };
      if (url === "/ontology-modeling/baseline") return { data: BASELINE };
      return { data: [] };
    });
    httpMock.post.mockResolvedValue({
      data: { candidateId: 7, status: "ACCEPTED", draftRef: "ont08-7", note: null },
    });
  });

  it("列出候选并展示四件套溯源（来源 / 理由 / 冲突 / 相似对象）", async () => {
    renderPanel();

    await waitFor(() => {
      expect(screen.getByText("class:PurOrder")).toBeTruthy();
    });
    expect(screen.getByText("T_PO")).toBeTruthy();
    expect(screen.getByText("T_PO 是采购订单主表")).toBeTruthy();
    expect(screen.getByText(/SIMILAR_EXISTS/)).toBeTruthy();
    expect(screen.getByText(/class:PurOrderOld/)).toBeTruthy();
  });

  it("效果基线展示真值版本与四个数字；采纳率未知时显示「未知」", async () => {
    renderPanel();

    await waitFor(() => {
      expect(screen.getByText("proc-truth-v1")).toBeTruthy();
    });
    expect(screen.getByText("未知")).toBeTruthy();
  });

  it("接受候选 ⇒ 调接受接口（只生成草稿）", async () => {
    renderPanel();

    await waitFor(() => {
      expect(screen.getByText("class:PurOrder")).toBeTruthy();
    });
    fireEvent.click(screen.getByText("接受"));

    // ⚠️ antd 会给**两字中文按钮**中间插空格（"确 定"）⇒ 用正则匹配。
    const okButton = await screen.findByRole("button", { name: /确\s*定/ });
    fireEvent.click(okButton);

    await waitFor(() => {
      expect(httpMock.post).toHaveBeenCalledWith(
        "/ontology-modeling/candidates/7/accept",
        { note: null },
      );
    });
  });

  it("无来源候选不给「接受」（后端会 409）⇒ 动作被禁用", async () => {
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") return { data: [RUN] };
      if (url === "/ontology-modeling/candidates") {
        return { data: [{ ...CANDIDATE, status: "INVALID", sourceRefs: [] }] };
      }
      if (url === "/ontology-modeling/baseline") return { data: BASELINE };
      return { data: [] };
    });

    renderPanel();

    await waitFor(() => {
      expect(screen.getByText("无来源（不可采纳）")).toBeTruthy();
    });
    const acceptLink = screen.getByText("接受");
    expect(acceptLink.getAttribute("aria-disabled")).toBe("true");
  });

  // ⚠ 回归（2026-12-26 用户实测「AI 建模没法使用」）：
  // 建模接口**全部 admin-only** ⇒ 非管理员拿到 403；此前所有 catch 都是空的
  // ⇒ 界面一片空白 ⇒ 看起来像功能坏了 ⇒ 必须显式说「需要管理员权限」。
  it("建模接口 403 ⇒ 显式提示需要管理员权限（不再静默空白）", async () => {
    const denied = Object.assign(new Error("forbidden"), { status: 403 });
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") throw denied;
      return { data: [] };
    });

    renderPanel();

    await waitFor(() => {
      expect(screen.getByTestId("ontology-modeling-admin-required")).toBeTruthy();
    });
    expect(screen.getByText("AI 建模需要管理员权限")).toBeTruthy();
    // 无权时也不能发起建模
    expect(
      (screen.getByTestId("ontology-modeling-start") as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("「发起建模」⇒ 选发现源后 POST /runs，并刷新运行列表", async () => {
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") return { data: [RUN] };
      if (url === "/ontology-modeling/candidates") return { data: [CANDIDATE] };
      if (url === "/ontology-modeling/baseline") return { data: BASELINE };
      if (url === "/ontology-discovery/sources") {
        return { data: { rows: [{ id: 2, name: "THBI Oracle" }], total: 1 } };
      }
      return { data: [] };
    });
    httpMock.post.mockResolvedValue({ data: RUN });

    renderPanel();

    const startButton = await screen.findByTestId("ontology-modeling-start");
    fireEvent.click(startButton);

    // 选发现源（antd Select：先点开再选选项）
    const sourceSelect = await screen.findByTestId("ontology-modeling-source");
    fireEvent.mouseDown(sourceSelect.querySelector(".ant-select-selector") ?? sourceSelect);
    const option = await screen.findByText("THBI Oracle (#2)");
    fireEvent.click(option);

    const okButton = await within(
      await screen.findByRole("dialog"),
    ).findByRole("button", { name: /发\s*起\s*建\s*模/ });
    fireEvent.click(okButton);

    await waitFor(() => {
      expect(httpMock.post).toHaveBeenCalledWith("/ontology-modeling/runs", {
        sourceId: 2,
        tableNames: null,
      });
    });
  });
});
