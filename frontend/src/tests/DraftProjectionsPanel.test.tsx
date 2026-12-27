/** 投影状态与单目标重放（C5 · ONT-10）：四项分列 / 缺项单列 / 只重放指定目标 / 取消旧请求 / 脱敏。 */

import { render, screen, waitFor, within, fireEvent } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n/i18n";
import { DraftProjectionsPanel } from "../components/ontology/drafts/DraftProjectionsPanel";
import { sanitizeProjectionError } from "../components/ontology/drafts/draftLabels";

const api = vi.hoisted(() => ({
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

function renderPanel(releaseId = 9, isAdmin = true) {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <DraftProjectionsPanel releaseId={releaseId} isAdmin={isAdmin} />
      </ConfigProvider>
    </I18nextProvider>,
  );
}

async function confirmReplay(): Promise<void> {
  const ok = await screen.findByRole("button", { name: /确\s*定/ });
  fireEvent.click(ok);
}

beforeEach(() => {
  vi.resetAllMocks();
  api.listDraftProjections.mockResolvedValue([
    {
      target: "DOCUMENT_RELATION",
      status: "OK",
      attempts: 1,
      lastError: null,
      objectKeys: ["document_relation:1"],
    },
    { target: "SEMANTIC_RELATION", status: "OK", attempts: 1, lastError: null, objectKeys: [] },
    {
      target: "GRAPH",
      status: "FAILED",
      attempts: 2,
      lastError: "RuntimeError: password=super-secret token=abc123 http://u:p@host:7687 down",
      objectKeys: ["class:A", "class:B", "class:C", "class:D"],
    },
  ]);
  api.replayDraftProjections.mockResolvedValue([
    { target: "GRAPH", status: "OK", attempts: 3, lastError: null, objectKeys: [] },
  ]);
});

describe("DraftProjectionsPanel", () => {
  it("四项分列 + 缺项单列 + 错误脱敏 + 对象键概览", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByTestId("draft-projections-panel")).toBeTruthy());
    const panel = screen.getByTestId("draft-projections-panel");
    await waitFor(() => expect(within(panel).getByText(/缺项（未记录）/)).toBeTruthy());
    expect(within(panel).getAllByText(/图投影/).length).toBeGreaterThan(0);
    expect(within(panel).getAllByText(/向量索引/).length).toBeGreaterThan(0);
    expect(within(panel).getAllByText(/文档知识关联/).length).toBeGreaterThan(0);
    // 脱敏：密码 / token 被掩盖，长错误截断
    expect(panel.textContent).not.toContain("super-secret");
    expect(panel.textContent).not.toContain("abc123");
    expect(panel.textContent).toContain("password=***");
    // 对象键 >3 折叠显示数量
    expect(panel.textContent).toContain("…(4)");
    expect(sanitizeProjectionError(null)).toBeNull();
    expect(sanitizeProjectionError("x".repeat(400))?.endsWith("…")).toBe(true);
  });

  it("未选目标禁止提交；只重放选中目标，可重复两次且不重发其他目标", async () => {
    renderPanel();
    const submit = await screen.findByTestId("draft-replay-submit");
    expect(submit).toBeDisabled();

    fireEvent.click(screen.getByTestId("draft-replay-target-GRAPH"));
    await waitFor(() => expect(screen.getByTestId("draft-replay-submit")).toBeEnabled());
    fireEvent.click(screen.getByTestId("draft-replay-submit"));
    await confirmReplay();
    await waitFor(() =>
      expect(api.replayDraftProjections).toHaveBeenCalledWith(
        9,
        ["GRAPH"],
        expect.objectContaining({ silentErrors: true }),
      ),
    );

    // 第二次重放仍只带 GRAPH（不包含其他目标）
    fireEvent.click(screen.getByTestId("draft-replay-submit"));
    await confirmReplay();
    await waitFor(() => expect(api.replayDraftProjections).toHaveBeenCalledTimes(2));
    for (const call of api.replayDraftProjections.mock.calls) {
      expect(call[1]).toEqual(["GRAPH"]);
    }
    expect(await screen.findByText(/已重放选中的投影目标/)).toBeTruthy();
  });

  it("普通用户只读：不渲染重放选择与提交", async () => {
    renderPanel(9, false);
    await screen.findByTestId("draft-projections-panel");
    expect(screen.queryByTestId("draft-replay-submit")).toBeNull();
    expect(screen.queryByTestId("draft-replay-target-GRAPH")).toBeNull();
  });

  it("切换 releaseId 取消旧请求，旧回执不得覆盖新结果", async () => {
    let resolveOld!: (value: unknown) => void;
    let oldSignal: AbortSignal | undefined;
    const oldPromise = new Promise<unknown>((resolve) => {
      resolveOld = resolve;
    });
    api.listDraftProjections.mockImplementationOnce(
      (_releaseId: number, options?: { signal?: AbortSignal }) => {
        oldSignal = options?.signal;
        return oldPromise;
      },
    );
    api.listDraftProjections.mockResolvedValueOnce([
      { target: "GRAPH", status: "OK", attempts: 7, lastError: null, objectKeys: [] },
    ]);

    const { rerender } = renderPanel(1);
    rerender(
      <I18nextProvider i18n={i18n}>
        <ConfigProvider locale={zhCN}>
          <DraftProjectionsPanel releaseId={2} isAdmin />
        </ConfigProvider>
      </I18nextProvider>,
    );
    await waitFor(() => expect(screen.getByText(/成功 OK/)).toBeTruthy());
    expect(oldSignal?.aborted).toBe(true);

    // 旧请求迟到返回 FAILED：不得覆盖新的 OK 结果
    resolveOld({
      data: [{ target: "GRAPH", status: "FAILED", attempts: 99, lastError: "old", objectKeys: [] }],
    });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByText(/FAILED/)).toBeNull();
    expect(screen.getByText(/成功 OK/)).toBeTruthy();
  });

  it("重放请求进行中切换 releaseId：取消旧请求，迟到响应不覆盖新版本状态", async () => {
    let resolveReplay!: (value: unknown) => void;
    let replaySignal: AbortSignal | undefined;
    api.replayDraftProjections.mockImplementationOnce(
      (_releaseId: number, _targets: string[], options?: { signal?: AbortSignal }) => {
        replaySignal = options?.signal;
        return new Promise<unknown>((resolve) => {
          resolveReplay = resolve;
        });
      },
    );
    // 初始版本（releaseId=1）显示 GRAPH 失败；切到版本 2 后为成功。
    api.listDraftProjections
      .mockResolvedValueOnce([
        { target: "GRAPH", status: "FAILED", attempts: 2, lastError: "旧失败", objectKeys: [] },
      ])
      .mockResolvedValueOnce([
        { target: "GRAPH", status: "OK", attempts: 7, lastError: null, objectKeys: [] },
      ]);

    const { rerender } = renderPanel(1);
    await waitFor(() => expect(screen.getByText(/失败 FAILED/)).toBeTruthy());
    fireEvent.click(screen.getByTestId("draft-replay-target-GRAPH"));
    await waitFor(() => expect(screen.getByTestId("draft-replay-submit")).toBeEnabled());
    fireEvent.click(screen.getByTestId("draft-replay-submit"));
    await confirmReplay();
    await waitFor(() => expect(api.replayDraftProjections).toHaveBeenCalledTimes(1));
    expect(replaySignal).toBeDefined();

    rerender(
      <I18nextProvider i18n={i18n}>
        <ConfigProvider locale={zhCN}>
          <DraftProjectionsPanel releaseId={2} isAdmin />
        </ConfigProvider>
      </I18nextProvider>,
    );
    await waitFor(() => expect(screen.getByText(/成功 OK/)).toBeTruthy());
    expect(replaySignal?.aborted).toBe(true);

    // 旧版本的重放迟到返回失败：不得覆盖版本 2 的状态，也不得显示旧的成功提示。
    resolveReplay([
      { target: "GRAPH", status: "FAILED", attempts: 99, lastError: "旧重放失败", objectKeys: [] },
    ]);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByText(/FAILED/)).toBeNull();
    expect(screen.queryByText(/已重放选中的投影目标/)).toBeNull();
    expect(screen.getByText(/成功 OK/)).toBeTruthy();
  });

  it("重放进行中切换勾选目标：取消旧请求，迟到响应不回写", async () => {
    let resolveReplay!: (value: unknown) => void;
    let replaySignal: AbortSignal | undefined;
    api.listDraftProjections.mockResolvedValueOnce([
      { target: "GRAPH", status: "FAILED", attempts: 2, lastError: "旧失败", objectKeys: [] },
      { target: "VECTOR", status: "FAILED", attempts: 1, lastError: null, objectKeys: [] },
    ]);
    api.replayDraftProjections.mockImplementationOnce(
      (_releaseId: number, _targets: string[], options?: { signal?: AbortSignal }) => {
        replaySignal = options?.signal;
        return new Promise<unknown>((resolve) => {
          resolveReplay = resolve;
        });
      },
    );

    renderPanel(9);
    await waitFor(() => expect(screen.getAllByText(/失败 FAILED/).length).toBe(2));
    fireEvent.click(screen.getByTestId("draft-replay-target-GRAPH"));
    await waitFor(() => expect(screen.getByTestId("draft-replay-submit")).toBeEnabled());
    fireEvent.click(screen.getByTestId("draft-replay-submit"));
    await confirmReplay();
    await waitFor(() => expect(api.replayDraftProjections).toHaveBeenCalledTimes(1));

    // 切换目标选择 ⇒ 旧请求被取消。
    fireEvent.click(screen.getByTestId("draft-replay-target-VECTOR"));
    await waitFor(() => expect(replaySignal?.aborted).toBe(true));

    resolveReplay([
      { target: "GRAPH", status: "OK", attempts: 9, lastError: null, objectKeys: [] },
    ]);
    await new Promise((resolve) => setTimeout(resolve, 20));
    // 旧回执不得把 GRAPH 改成成功，也不得显示成功提示。
    expect(screen.queryByText(/成功 OK/)).toBeNull();
    expect(screen.getAllByText(/失败 FAILED/).length).toBe(2);
    expect(screen.queryByText(/已重放选中的投影目标/)).toBeNull();
    // 取消后按钮恢复可用（未永久锁定）。
    expect(screen.getByTestId("draft-replay-submit")).toBeEnabled();
  });

  it("重放连点只提交一次（进行中忽略重复调用）", async () => {
    let resolveReplay!: (value: unknown) => void;
    api.replayDraftProjections.mockImplementationOnce(
      () =>
        new Promise<unknown>((resolve) => {
          resolveReplay = resolve;
        }),
    );
    renderPanel(9);
    await screen.findByTestId("draft-projections-panel");
    await waitFor(() => expect(screen.getAllByText(/失败 FAILED/).length).toBe(1));
    fireEvent.click(screen.getByTestId("draft-replay-target-GRAPH"));
    await waitFor(() => expect(screen.getByTestId("draft-replay-submit")).toBeEnabled());
    fireEvent.click(screen.getByTestId("draft-replay-submit"));
    const ok = await screen.findByRole("button", { name: /确\s*定/ });
    fireEvent.click(ok);
    await waitFor(() => expect(api.replayDraftProjections).toHaveBeenCalledTimes(1));
    fireEvent.click(ok);
    fireEvent.click(screen.getByTestId("draft-replay-submit"));
    const okAgain = screen.queryByRole("button", { name: /确\s*定/ });
    if (okAgain) fireEvent.click(okAgain);
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(api.replayDraftProjections).toHaveBeenCalledTimes(1);
    resolveReplay([
      { target: "GRAPH", status: "OK", attempts: 3, lastError: null, objectKeys: [] },
    ]);
    await waitFor(() => expect(screen.getByText(/已重放选中的投影目标/)).toBeTruthy());
    expect(api.replayDraftProjections).toHaveBeenCalledTimes(1);
  });

  it("读取失败显示可重试错误；重放失败显示错误", async () => {
    api.listDraftProjections.mockRejectedValueOnce({ status: 0, message: "网络异常" });
    renderPanel();
    expect(await screen.findByText(/加载失败：网络异常/)).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: /刷\s*新/ })[0]);
    await waitFor(() => expect(api.listDraftProjections).toHaveBeenCalledTimes(2));

    api.replayDraftProjections.mockRejectedValueOnce({
      status: 409,
      message: "重放冲突",
    });
    fireEvent.click(screen.getByTestId("draft-replay-target-GRAPH"));
    await waitFor(() => expect(screen.getByTestId("draft-replay-submit")).toBeEnabled());
    fireEvent.click(screen.getByTestId("draft-replay-submit"));
    await confirmReplay();
    expect(await screen.findByText(/加载失败：重放冲突/)).toBeTruthy();
  });
});
