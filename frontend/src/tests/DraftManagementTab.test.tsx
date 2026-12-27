/** 草稿管理页签（C5 · ONT-10）：列表 / 深链 / 详情 / 预检 / 审批 / 发布 / 错误处理。
 *
 * 判据（任务书 C01–C08 的前端部分）：
 * - 批准 ≠ 生效（APPROVED 显示「已批准、待发布」且需显式发布）；
 * - 基线 ≠ 结果版本（baseReleaseId 与 releaseId 分栏）；
 * - 已发布 ≠ 投影全部成功（投影分栏 + 单独重放）；
 * - 普通用户不渲染写按钮；403 清受限内容；409 保留现场 + 刷新入口；422 定位字段；
 * - 版本号未填/超长禁用提交；发布结果未确认不自动重发。
 */

import { useState } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n/i18n";
import { DraftManagementTab } from "../components/ontology/drafts/DraftManagementTab";
import type { KnowledgeDraftGroup } from "../api/knowledgeDrafts";

const api = vi.hoisted(() => ({
  listKnowledgeDrafts: vi.fn(),
  getDraft: vi.fn(),
  preflightDraftItems: vi.fn(),
  approveDraft: vi.fn(),
  rejectDraft: vi.fn(),
  revokeDraft: vi.fn(),
  publishDraft: vi.fn(),
  listDraftProjections: vi.fn(),
  replayDraftProjections: vi.fn(),
}));
vi.mock("../api/knowledgeDrafts", () => ({
  ...api,
  DRAFT_PROJECTION_TARGETS: [
    "DOCUMENT_RELATION",
    "SEMANTIC_RELATION",
    "GRAPH",
    "VECTOR",
  ],
}));

function makeDraft(over: Partial<KnowledgeDraftGroup> = {}): KnowledgeDraftGroup {
  return {
    draftKey: "ont08-7",
    status: "DRAFT",
    baseReleaseId: 3,
    createdBy: "admin",
    createdTime: "2026-12-27T00:00:00Z",
    items: [
      {
        id: 1,
        itemOrder: 1,
        kind: "PROPERTY",
        operation: "UPDATE",
        targetId: 11,
        payload: { propertyAlias: "约定交期" },
        baseDigest: "a".repeat(64),
        status: "DRAFT",
        createdBy: "admin",
        reviewedBy: null,
        publishedAt: null,
      },
    ],
    releaseId: null,
    releaseIdConflict: false,
    sourceType: "AI_MODELING",
    sourceRef: "candidate:7",
    ...over,
  };
}

function renderTab(
  props: {
    isAdmin?: boolean;
    initialKey?: string | null;
    onChange?: (key: string | null) => void;
  } = {},
) {
  const { isAdmin = true, initialKey = null, onChange } = props;
  function Harness(): JSX.Element {
    const [key, setKey] = useState<string | null>(initialKey);
    return (
      <DraftManagementTab
        isAdmin={isAdmin}
        draftKey={key}
        onDraftKeyChange={(next) => {
          setKey(next);
          onChange?.(next);
        }}
      />
    );
  }
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <Harness />
      </ConfigProvider>
    </I18nextProvider>,
  );
}

async function pickOption(ariaLabel: string, optionText: string): Promise<void> {
  const combo = screen.getByRole("combobox", { name: ariaLabel });
  fireEvent.mouseDown(combo);
  const option = await waitFor(() => {
    const items = Array.from(
      document.querySelectorAll<HTMLElement>(".ant-select-item-option"),
    );
    const found = items.find((el) => el.textContent?.includes(optionText));
    if (!found) throw new Error(`option not found: ${optionText}`);
    return found;
  });
  fireEvent.click(option);
}

async function confirmPop(): Promise<void> {
  const okButton = await screen.findByRole("button", { name: /确\s*定/ });
  fireEvent.click(okButton);
}

beforeEach(() => {
  vi.resetAllMocks();
  api.listKnowledgeDrafts.mockResolvedValue([makeDraft()]);
  api.getDraft.mockResolvedValue(makeDraft());
  api.preflightDraftItems.mockResolvedValue({
    protocolVersion: "v152-int02/1.0",
    ok: true,
    issues: [],
  });
  api.approveDraft.mockResolvedValue(makeDraft({ status: "APPROVED" }));
  api.rejectDraft.mockResolvedValue(makeDraft({ status: "REJECTED" }));
  api.revokeDraft.mockResolvedValue(makeDraft({ status: "REVOKED" }));
  api.publishDraft.mockResolvedValue({
    draftKey: "ont08-7",
    releaseId: 9,
    version: "ont-v2-1",
    manifestHash: "manifest-hash-9",
    previousReleaseId: 3,
    projections: [
      { target: "DOCUMENT_RELATION", status: "OK" },
      { target: "SEMANTIC_RELATION", status: "OK" },
      { target: "GRAPH", status: "PENDING" },
      { target: "VECTOR", status: "PENDING" },
    ],
  });
  api.listDraftProjections.mockResolvedValue([
    { target: "DOCUMENT_RELATION", status: "OK", attempts: 1, lastError: null, objectKeys: [] },
    { target: "SEMANTIC_RELATION", status: "OK", attempts: 1, lastError: null, objectKeys: [] },
    { target: "GRAPH", status: "PENDING", attempts: 0, lastError: null, objectKeys: [] },
    { target: "VECTOR", status: "PENDING", attempts: 0, lastError: null, objectKeys: [] },
  ]);
  api.replayDraftProjections.mockResolvedValue([]);
});

describe("草稿管理页签 · 列表与筛选", () => {
  it("列表展示键/来源/提交人/变更统计/状态/基线/发布版本/允许操作，并有顶部说明", async () => {
    renderTab();
    await waitFor(() => expect(api.listKnowledgeDrafts).toHaveBeenCalled());
    expect(screen.getByTestId("draft-management-intro")).toBeTruthy();
    expect(screen.getByText("ont08-7")).toBeTruthy();
    expect(screen.getByText(/AI 建模 · candidate:7/)).toBeTruthy();
    expect(screen.getByText(/共 1 项（新增 0 \/ 修改 1 \/ 删除 0）/)).toBeTruthy();
    expect(screen.getByText(/草稿·待审批/)).toBeTruthy();
    expect(screen.getAllByText("#3").length).toBeGreaterThan(0);
    // 草稿状态：允许操作列包含「批准」（多处出现「批准」，只断言存在）
    expect(screen.getAllByText(/批准/).length).toBeGreaterThan(0);
  });

  it("分页：下一页按页长请求，页长不等于总数（到末页给出提示）", async () => {
    const page1 = Array.from({ length: 20 }, (_, index) =>
      makeDraft({ draftKey: `ont08-${100 + index}` }),
    );
    api.listKnowledgeDrafts.mockResolvedValueOnce(page1).mockResolvedValueOnce([
      makeDraft({ draftKey: "ont08-last" }),
    ]);
    renderTab();
    await waitFor(() => expect(screen.getByText("ont08-100")).toBeTruthy());

    expect(screen.getByTestId("draft-page-prev")).toBeDisabled();
    fireEvent.click(screen.getByTestId("draft-page-next"));
    await waitFor(() =>
      expect(api.listKnowledgeDrafts).toHaveBeenLastCalledWith(
        expect.objectContaining({ limit: 20, offset: 20 }),
      ),
    );
    await waitFor(() => expect(screen.getByText("ont08-last")).toBeTruthy());
    expect(screen.getByTestId("draft-page-next")).toBeDisabled();
    expect(screen.getByText(/已到末页/)).toBeTruthy();
  });

  it("状态 / 来源筛选只作用于当前页，并显式标注", async () => {
    api.listKnowledgeDrafts.mockResolvedValue([
      makeDraft({ draftKey: "draft-draft", status: "DRAFT", sourceType: "AI_MODELING" }),
      makeDraft({
        draftKey: "draft-pub",
        status: "PUBLISHED",
        releaseId: 5,
        sourceType: null,
        sourceRef: null,
      }),
    ]);
    renderTab();
    await waitFor(() => expect(screen.getByText("draft-draft")).toBeTruthy());
    expect(screen.getByText(/仅作用于当前已加载页/)).toBeTruthy();

    await pickOption("按状态筛选", "已发布");
    await waitFor(() => expect(screen.queryByText("draft-draft")).toBeNull());
    expect(screen.getByText("draft-pub")).toBeTruthy();

    await pickOption("按来源筛选", "来源未记录");
    expect(screen.getByText("draft-pub")).toBeTruthy();
  });

  it("精确查键：命中打开详情；未找到给出独立提示", async () => {
    const onChange = vi.fn();
    api.getDraft.mockResolvedValueOnce(makeDraft({ draftKey: "exact-key" }));
    renderTab({ onChange });
    await waitFor(() => expect(screen.getByText("ont08-7")).toBeTruthy());

    fireEvent.change(screen.getByTestId("draft-key-search"), {
      target: { value: "exact-key" },
    });
    fireEvent.click(screen.getByTestId("draft-key-search-button"));
    await waitFor(() => expect(onChange).toHaveBeenCalledWith("exact-key"));

    api.getDraft.mockRejectedValueOnce({ status: 404, message: "不存在" });
    fireEvent.change(screen.getByTestId("draft-key-search"), {
      target: { value: "missing-key" },
    });
    fireEvent.click(screen.getByTestId("draft-key-search-button"));
    expect(await screen.findByText(/未找到该草稿键/)).toBeTruthy();
  });

  it("列表错误分开呈现：关闭（404）/ 无权（403）/ 网络重试", async () => {
    api.listKnowledgeDrafts.mockRejectedValueOnce({ status: 404, message: "not found" });
    const first = renderTab();
    expect(await screen.findByText(/草稿层未启用/)).toBeTruthy();
    first.unmount();

    api.listKnowledgeDrafts.mockRejectedValueOnce({ status: 403, message: "denied" });
    const second = renderTab();
    expect(await screen.findByText(/无权查看或操作该内容/)).toBeTruthy();
    second.unmount();

    api.listKnowledgeDrafts
      .mockRejectedValueOnce({ status: 0, message: "网络异常" })
      .mockResolvedValueOnce([makeDraft()]);
    renderTab();
    expect(await screen.findByText(/网络异常或超时/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /重\s*试/ }));
    await waitFor(() => expect(screen.getByText("ont08-7")).toBeTruthy());
  });

  it("深链 draftKey 不在当前列表页时仍独立加载详情", async () => {
    api.listKnowledgeDrafts.mockResolvedValue([]);
    api.getDraft.mockResolvedValue(makeDraft({ draftKey: "deep-key" }));
    renderTab({ initialKey: "deep-key" });
    await waitFor(() => expect(api.getDraft).toHaveBeenCalledWith("deep-key", expect.anything()));
    expect(await screen.findByTestId("draft-changes-panel")).toBeTruthy();
    expect(screen.getByText(/草稿详情：deep-key/)).toBeTruthy();
  });
});

describe("草稿管理页签 · 详情与预检", () => {
  it("详情：按类型分组、删除突出标记、缺基线不可比；基线与发布版本分栏", async () => {
    api.getDraft.mockResolvedValue(
      makeDraft({
        draftKey: "detail-key",
        items: [
          {
            id: 1,
            itemOrder: 1,
            kind: "CLASS",
            operation: "DELETE",
            targetId: 5,
            payload: { className: "OldClass" },
            status: "DRAFT",
          },
          {
            id: 2,
            itemOrder: 2,
            kind: "PROPERTY",
            operation: "UPDATE",
            targetId: 11,
            payload: { propertyAlias: "约定交期" },
            baseDigest: "b".repeat(64),
            status: "DRAFT",
          },
          {
            id: 3,
            itemOrder: 3,
            kind: "SEMANTIC_RELATION",
            operation: "CREATE",
            targetId: null,
            payload: { sourceClassName: "A", targetClassName: "B" },
            baseDigest: "c".repeat(64),
            status: "DRAFT",
          },
        ],
      }),
    );
    renderTab({ initialKey: "detail-key" });
    const panel = await screen.findByTestId("draft-changes-panel");
    expect(within(panel).getByText("本体类")).toBeTruthy();
    expect(within(panel).getByText("本体属性")).toBeTruthy();
    expect(within(panel).getByText("语义关系")).toBeTruthy();
    expect(within(panel).getByText(/含 1 条删除项/)).toBeTruthy();
    expect(within(panel).getByText(/不可比（缺基线摘要）/)).toBeTruthy();
    expect(within(panel).getByText(/基线摘要 bbbbbbbbbbbb/)).toBeTruthy();
    expect(within(panel).getByText(/新增项（无变更前）/)).toBeTruthy();
    expect(screen.getAllByText("创建时基线版本（baseReleaseId）").length).toBeGreaterThan(0);
    expect(screen.getByText("发布产生的版本（releaseId）")).toBeTruthy();
    expect(screen.getAllByText(/草稿·待审批/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/批准只绑定当前候选内容，不会自动生效/).length).toBeGreaterThan(0);
    expect(screen.getByText(/批准不等于生效/)).toBeTruthy();
  });

  it("归档缺口如实标注：审批时间未存储 / 影响面未知待核 / 无来源记录", async () => {
    api.getDraft.mockResolvedValue(
      makeDraft({
        draftKey: "gap-key",
        sourceType: null,
        sourceRef: null,
        items: [
          {
            id: 1,
            itemOrder: 1,
            kind: "PROPERTY",
            operation: "UPDATE",
            targetId: 11,
            payload: { propertyAlias: "约定交期" },
            baseDigest: "a".repeat(64),
            status: "APPROVED",
            reviewedBy: "admin",
            publishedAt: null,
          },
        ],
      }),
    );
    renderTab({ initialKey: "gap-key" });
    await screen.findByTestId("draft-changes-panel");
    expect(screen.getAllByText(/来源未记录/).length).toBeGreaterThan(0);
    expect(screen.getByText(/审批时间未保存：后端无该字段/)).toBeTruthy();
    expect(screen.getByText(/未知／待核/)).toBeTruthy();
    // 已存储但无原文：只展示基线摘要与说明，不伪造变更前原文。
    expect(screen.getByText(/基线摘要 aaaaaaaaaaaa/)).toBeTruthy();
    expect(screen.getByText(/原文需按基线版本核对/)).toBeTruthy();
  });

  it("预检：只读（不发布），问题按项序/字段/问题码/建议定位", async () => {
    api.preflightDraftItems.mockResolvedValue({
      protocolVersion: "v152-int02/1.0",
      ok: false,
      issues: [
        {
          code: "STALE_REVISION",
          message: "基线已变",
          severity: "error",
          field: "baseDigest",
          fixHint: "刷新后重新编辑",
          itemOrder: 1,
        },
      ],
    });
    renderTab({ initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");
    fireEvent.click(screen.getByTestId("draft-preflight-action"));

    await waitFor(() =>
      expect(api.preflightDraftItems).toHaveBeenCalledWith(
        [
          {
            kind: "PROPERTY",
            operation: "UPDATE",
            targetId: 11,
            payload: { propertyAlias: "约定交期" },
            baseDigest: "a".repeat(64),
          },
        ],
        "ont08-7",
      ),
    );
    const issues = await screen.findByTestId("draft-preflight-issues");
    expect(within(issues).getByText("STALE_REVISION")).toBeTruthy();
    expect(within(issues).getByText("baseDigest")).toBeTruthy();
    expect(within(issues).getByText("刷新后重新编辑")).toBeTruthy();
    // 预检零写入：不调用任何写接口
    expect(api.approveDraft).not.toHaveBeenCalled();
    expect(api.publishDraft).not.toHaveBeenCalled();
    expect(api.revokeDraft).not.toHaveBeenCalled();
  });

  it("普通用户不渲染写按钮，但可看详情与预检", async () => {
    renderTab({ isAdmin: false, initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");
    expect(screen.queryByTestId("draft-approve-button")).toBeNull();
    expect(screen.queryByTestId("draft-reject-button")).toBeNull();
    expect(screen.queryByTestId("draft-revoke-button")).toBeNull();
    expect(screen.queryByTestId("draft-publish-button")).toBeNull();
    expect(screen.getByTestId("draft-preflight-action")).toBeTruthy();
  });

  it("403 清受限内容；409 保留现场并给刷新入口 + 可展开原码", async () => {
    api.approveDraft.mockRejectedValueOnce({
      status: 409,
      code: "DRAFT_APPROVAL_STALE",
      message: "候选在批准后被改动",
    });
    const first = renderTab({ initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");
    fireEvent.click(screen.getByTestId("draft-approve-button"));
    await confirmPop();
    const err = await screen.findByTestId("draft-action-error");
    expect(err.textContent).toContain("操作冲突（409）");
    expect(err.textContent).toContain("DRAFT_APPROVAL_STALE");
    expect(screen.getByTestId("draft-changes-panel")).toBeTruthy();
    expect(within(err).getByRole("button", { name: /刷新详情/ })).toBeTruthy();
    first.unmount();

    api.getDraft.mockRejectedValueOnce({ status: 403, message: "无权限" });
    renderTab({ initialKey: "ont08-7" });
    expect(await screen.findByTestId("draft-detail-error")).toBeTruthy();
    expect(screen.queryByTestId("draft-changes-panel")).toBeNull();
  });
});

describe("草稿管理页签 · 审批 / 驳回 / 撤销", () => {
  it("批准前重取详情，批准后仍显示「已批准、待发布」并启用发布", async () => {
    api.getDraft
      .mockResolvedValueOnce(makeDraft())
      .mockResolvedValueOnce(makeDraft());
    renderTab({ initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");
    expect(screen.getByTestId("draft-publish-button")).toBeDisabled();

    fireEvent.click(screen.getByTestId("draft-approve-button"));
    await confirmPop();
    await waitFor(() => expect(api.approveDraft).toHaveBeenCalledWith("ont08-7"));
    expect(api.getDraft.mock.calls.length).toBeGreaterThanOrEqual(2);
    await waitFor(() => expect(screen.getByText(/已批准、待发布/)).toBeTruthy());
    expect(screen.getByTestId("draft-publish-button")).toBeEnabled();
    expect(api.publishDraft).not.toHaveBeenCalled();
  });

  it("批准前重取发现内容变化 ⇒ 不调用批准，刷新详情要求重新审阅", async () => {
    const changed = makeDraft();
    changed.items = [
      {
        ...changed.items[0],
        payload: { propertyAlias: "被别人改成了新值" },
      },
    ];
    api.getDraft.mockResolvedValueOnce(makeDraft()).mockResolvedValueOnce(changed);
    renderTab({ initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");
    fireEvent.click(screen.getByTestId("draft-approve-button"));
    await confirmPop();
    const error = await screen.findByTestId("draft-action-error");
    expect(error.textContent).toContain("批准前发现草稿内容已变化");
    expect(api.approveDraft).not.toHaveBeenCalled();
    expect(api.getDraft.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("驳回 / 撤销需二次确认（取消不写入；确认影响整个 draftKey）", async () => {
    renderTab({ initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");

    fireEvent.click(screen.getByTestId("draft-reject-button"));
    expect(await screen.findByText(/驳回将影响整个草稿组/)).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: /取\s*消/ }));
    await waitFor(() => expect(api.rejectDraft).not.toHaveBeenCalled());

    fireEvent.click(screen.getByTestId("draft-revoke-button"));
    expect(await screen.findByText(/撤销将作废整个草稿组/)).toBeTruthy();
    await confirmPop();
    await waitFor(() => expect(api.revokeDraft).toHaveBeenCalledWith("ont08-7"));
    await waitFor(() => expect(screen.getByText(/已撤销（只读历史）/)).toBeTruthy());
  });
});

describe("草稿管理页签 · 显式发布", () => {
  it("发布确认框：列出键/基线/变更数/预检；版本号校验后才可提交且只提交一次", async () => {
    api.getDraft.mockResolvedValue(makeDraft({ status: "APPROVED" }));
    api.approveDraft.mockResolvedValue(makeDraft({ status: "APPROVED" }));
    renderTab({ initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");
    fireEvent.click(screen.getByTestId("draft-publish-button"));

    await screen.findByTestId("draft-publish-submit");
    expect(await screen.findByText("确认发布草稿")).toBeTruthy();
    expect(screen.getAllByText("创建时基线版本（baseReleaseId）").length).toBeGreaterThan(0);
    expect(screen.getByTestId("draft-publish-submit")).toBeDisabled();

    fireEvent.change(screen.getByTestId("draft-publish-version"), {
      target: { value: "ont-v2-1" },
    });
    await waitFor(() => expect(screen.getByTestId("draft-publish-submit")).toBeEnabled());
    fireEvent.click(screen.getByTestId("draft-publish-submit"));

    await waitFor(() =>
      expect(api.publishDraft).toHaveBeenCalledWith("ont08-7", "ont-v2-1"),
    );
    expect(api.publishDraft).toHaveBeenCalledTimes(1);
    const receipt = await screen.findByTestId("draft-publish-receipt");
    expect(receipt.textContent).toContain("#9");
    expect(receipt.textContent).toContain("ont-v2-1");
    expect(receipt.textContent).toContain("manifest-hash-9");
    expect(receipt.textContent).toContain("#3");
    expect(receipt.textContent).toContain("GRAPH=PENDING");
    // 发布后回读投影状态（发布回执只有目标+状态）
    await waitFor(() =>
      expect(api.listDraftProjections).toHaveBeenCalledWith(
        9,
        expect.objectContaining({ silentErrors: true }),
      ),
    );
  });

  it("发布超时/断网：先按 draftKey 回读；已成功显示真实回执，不自动重发", async () => {
    api.getDraft
      .mockResolvedValueOnce(makeDraft({ status: "APPROVED" }))
      .mockResolvedValueOnce(makeDraft({ status: "APPROVED" }))
      .mockResolvedValueOnce(makeDraft({ status: "APPROVED" }))
      .mockResolvedValue(makeDraft({ status: "PUBLISHED", releaseId: 9 }));
    api.publishDraft.mockRejectedValueOnce({ status: 0, message: "网络异常" });
    renderTab({ initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");
    fireEvent.click(screen.getByTestId("draft-publish-button"));
    await screen.findByTestId("draft-publish-submit");
    fireEvent.change(screen.getByTestId("draft-publish-version"), {
      target: { value: "ont-v2-1" },
    });
    await waitFor(() => expect(screen.getByTestId("draft-publish-submit")).toBeEnabled());
    fireEvent.click(screen.getByTestId("draft-publish-submit"));

    const receipt = await screen.findByTestId("draft-publish-receipt");
    expect(receipt.textContent).toContain("#9");
    expect(api.publishDraft).toHaveBeenCalledTimes(1);
  });

  it("发布结果未确认：显示剩余刷新次数与单次手动刷新（不自动重提）", async () => {
    api.getDraft
      .mockResolvedValueOnce(makeDraft({ status: "APPROVED" }))
      .mockResolvedValueOnce(makeDraft({ status: "APPROVED" }))
      .mockResolvedValueOnce(makeDraft({ status: "APPROVED" }))
      .mockResolvedValueOnce(makeDraft({ status: "APPROVED" }))
      .mockResolvedValue(makeDraft({ status: "PUBLISHED", releaseId: 9 }));
    api.publishDraft.mockRejectedValueOnce({ status: 0, message: "超时" });
    renderTab({ initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");
    fireEvent.click(screen.getByTestId("draft-publish-button"));
    await screen.findByTestId("draft-publish-submit");
    fireEvent.change(screen.getByTestId("draft-publish-version"), {
      target: { value: "ont-v2-1" },
    });
    await waitFor(() => expect(screen.getByTestId("draft-publish-submit")).toBeEnabled());
    fireEvent.click(screen.getByTestId("draft-publish-submit"));

    const unknown = await screen.findByTestId("draft-publish-unknown");
    expect(unknown.textContent).toContain("剩余 3 次");
    expect(api.publishDraft).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId("draft-publish-refresh-status"));
    const receipt = await screen.findByTestId("draft-publish-receipt");
    expect(receipt.textContent).toContain("#9");
    expect(api.publishDraft).toHaveBeenCalledTimes(1);
  });

  it("发布被服务端拒绝（409）时显示原因与原码，不强行激活", async () => {
    api.getDraft.mockResolvedValue(makeDraft({ status: "APPROVED" }));
    api.publishDraft.mockRejectedValueOnce({
      status: 409,
      code: "DRAFT_IMPACT_BLOCKED",
      message: "影响面核验未通过",
    });
    renderTab({ initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");
    fireEvent.click(screen.getByTestId("draft-publish-button"));
    await screen.findByTestId("draft-publish-submit");
    fireEvent.change(screen.getByTestId("draft-publish-version"), {
      target: { value: "ont-v2-1" },
    });
    await waitFor(() => expect(screen.getByTestId("draft-publish-submit")).toBeEnabled());
    fireEvent.click(screen.getByTestId("draft-publish-submit"));

    const error = await screen.findByTestId("draft-publish-error");
    expect(error.textContent).toContain("影响面核验未通过");
    expect(error.textContent).toContain("DRAFT_IMPACT_BLOCKED");
    expect(screen.getByTestId("draft-publish-submit")).toBeDisabled();
  });
});

describe("草稿管理页签 · 发布归属冲突", () => {
  it("releaseIdConflict 告警且不展示投影面板", async () => {
    api.getDraft.mockResolvedValue(
      makeDraft({ status: "PUBLISHED", releaseId: null, releaseIdConflict: true }),
    );
    renderTab({ initialKey: "ont08-7" });
    await screen.findByTestId("draft-changes-panel");
    expect(screen.getByText(/发布归属冲突/)).toBeTruthy();
    expect(screen.queryByTestId("draft-projections-panel")).toBeNull();
  });
});
