/**
 * 批 2a 解析块抽屉（前端）：
 * 1) 抽屉打开先解析 PUBLISHED 版本 ⇒ 拉 runs + blocks（默认最新 READY run），
 *    渲染块列表与 run 元信息条
 * 2) 分页游标：加载更多拼接下一页，无重叠
 * 3) admin 修正文本成功链：POST review CORRECT（expectedRevision 取当前值）后列表刷新
 * 4) 409 冲突：显示后端 message 并提示刷新，不静默
 * 5) 非 admin 无修正/确认按钮（列表只读）
 *
 * 与 `DocumentVersion.test.tsx` 同款做法：只打桩真实 transport（httpClient），
 * 被测的 api/document.ts 与 DocumentParseDrawer 均为真实实现。
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider, message } from "antd";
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

vi.mock("axios", () => ({ default: { postForm: vi.fn(), post: vi.fn() } }));

import DocumentParseDrawer from "../components/documents/DocumentParseDrawer";
import { useAuthStore } from "../stores/authStore";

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

/** version_no 降序：第一条 PENDING（不能当默认），第二条 PUBLISHED（真正的现行版本 id=2）。 */
const VERSION_ROWS = [
  { id: 3, versionNo: 3, versionLabel: "v3.0", status: "PENDING", sha256: null, mimeType: null, fileSize: null, effectiveAt: null, createdBy: null, createdAt: "2026-11-29T03:00:00Z" },
  { id: 2, versionNo: 2, versionLabel: "v2.0", status: "PUBLISHED", sha256: null, mimeType: null, fileSize: null, effectiveAt: null, createdBy: null, createdAt: "2026-11-28T03:00:00Z" },
  { id: 1, versionNo: 1, versionLabel: "v1.0", status: "SUPERSEDED", sha256: null, mimeType: null, fileSize: null, effectiveAt: null, createdBy: null, createdAt: "2026-11-27T03:00:00Z" },
];

/** run_no 降序：id=11 是最新 READY（默认目标），id=10 是 FAILED。 */
const RUNS = [
  { id: 11, runNo: 2, parserName: "paragraph-splitter", schemaVersion: "block-v1", blockCount: 3, pageCount: 2, qualityStatus: "READY", supersedesId: 10, createdAt: "2026-11-29T04:00:00Z" },
  { id: 10, runNo: 1, parserName: "paragraph-splitter", schemaVersion: "block-v1", blockCount: 0, pageCount: null, qualityStatus: "FAILED", supersedesId: null, createdAt: "2026-11-29T03:00:00Z" },
];

const RUN_11 = RUNS[0];

function makeBlock(blockNo: number, text: string, sectionName: string) {
  return {
    blockId: `b_2_${String(blockNo).padStart(4, "0")}`,
    blockNo,
    blockType: "TEXT",
    text,
    originalText: text,
    locator: { page: 1, paragraphNo: blockNo, sectionName },
    revision: 0,
    reviewStatus: "AUTO",
  };
}

const BLOCK_1 = makeBlock(1, "段落一内容", "引言");
const BLOCK_2 = makeBlock(2, "段落二内容", "正文");
const BLOCK_3 = makeBlock(3, "段落三内容", "附录");

const PAGE_1 = { run: RUN_11, blocks: [BLOCK_1, BLOCK_2], nextCursor: 2 };
const PAGE_2 = { run: RUN_11, blocks: [BLOCK_3], nextCursor: null };

const REVIEWED_BLOCK = {
  ...BLOCK_1,
  text: "修正后的文本",
  revision: 1,
  reviewStatus: "CORRECTED",
};

type GetConfig = { params?: Record<string, unknown> } | undefined;

/** 抽屉首屏：versions ⇒ runs ⇒ blocks（默认 run=11）。 */
function mockParseLoads(overrides: { versions?: unknown[]; runs?: unknown[] } = {}) {
  httpMock.get.mockImplementation((url: string, config?: GetConfig) => {
    if (url === "/documents/7/versions") {
      return Promise.resolve({ data: overrides.versions ?? VERSION_ROWS });
    }
    if (url === "/documents/7/versions/2/runs") {
      return Promise.resolve({ data: overrides.runs ?? RUNS });
    }
    if (url === "/documents/7/versions/2/blocks") {
      return Promise.resolve({ data: config?.params?.cursor === 2 ? PAGE_2 : PAGE_1 });
    }
    return Promise.resolve({ data: [] });
  });
}

function renderDrawer(props: { versionId?: number | null } = {}) {
  render(
    <ConfigProvider locale={zhCN}>
      <DocumentParseDrawer
        open
        catalogId={7}
        documentName="供应商质量协议"
        versionId={props.versionId}
        onClose={vi.fn()}
      />
    </ConfigProvider>,
  );
}

/** 等到块列表出现（首屏 2 块）。 */
async function waitForBlocks() {
  await waitFor(() => expect(screen.getByText("段落一内容")).toBeTruthy());
}

function blockGetCalls() {
  return httpMock.get.mock.calls.filter(([url]) =>
    String(url).endsWith("/blocks"),
  );
}

// ---------------------------------------------------------------------------
// 用例
// ---------------------------------------------------------------------------

describe("解析块抽屉（批 2a 前端）", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER });
    httpMock.post.mockResolvedValue({ data: REVIEWED_BLOCK });
    mockParseLoads();
  });

  it("抽屉打开拉 runs+blocks（默认最新 READY run），渲染块列表与 run 元信息条", async () => {
    renderDrawer();
    await waitForBlocks();

    const urls = httpMock.get.mock.calls.map(([url]) => String(url));
    expect(urls).toContain("/documents/7/versions");
    expect(urls).toContain("/documents/7/versions/2/runs");

    const [blocksCall] = blockGetCalls();
    expect(blocksCall).toBeTruthy();
    expect(String(blocksCall[0])).toBe("/documents/7/versions/2/blocks");
    // 默认 run 是最新 READY（id=11），不是 FAILED 的 id=10
    expect((blocksCall[1] as GetConfig)?.params?.runId).toBe(11);

    expect(screen.getByText("解析器：paragraph-splitter")).toBeTruthy();
    expect(screen.getByText("schema：block-v1")).toBeTruthy();
    expect(screen.getByText(/第 1 页 · 引言/)).toBeTruthy();
    expect(screen.getByText("段落二内容")).toBeTruthy();
    expect(screen.getAllByText(/READY/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("AUTO").length).toBe(2);
  });

  it("分页游标：加载更多拼接下一页，无重叠", async () => {
    renderDrawer();
    await waitForBlocks();

    fireEvent.click(screen.getByRole("button", { name: /加载更多/ }));

    await waitFor(() => expect(screen.getByText("段落三内容")).toBeTruthy());
    const calls = blockGetCalls();
    const moreCall = calls[calls.length - 1];
    expect((moreCall?.[1] as GetConfig)?.params?.cursor).toBe(2);
    // 不可变拼接：首屏两块各只出现一次，不重叠
    expect(screen.getAllByText("段落一内容").length).toBe(1);
    expect(screen.getAllByText("段落二内容").length).toBe(1);
    expect(screen.getAllByText("段落三内容").length).toBe(1);
    // 末页无游标 ⇒ 「加载更多」消失
    expect(screen.queryByRole("button", { name: /加载更多/ })).toBeNull();
  });

  it("admin 修正文本成功链：POST review CORRECT（expectedRevision 取当前值）后列表刷新", async () => {
    renderDrawer();
    await waitForBlocks();

    fireEvent.click(screen.getAllByRole("button", { name: /修\s*正/ })[0]);
    const textarea = await screen.findByPlaceholderText("请输入修正后的文本");
    fireEvent.change(textarea, { target: { value: "修正后的文本" } });
    fireEvent.click(screen.getByRole("button", { name: /提交修正/ }));

    await waitFor(() => expect(httpMock.post).toHaveBeenCalledTimes(1));
    const [url, body] = httpMock.post.mock.calls[0] as [string, Record<string, unknown>];
    expect(url).toBe("/documents/7/versions/2/blocks/b_2_0001/review");
    expect(body).toEqual({
      action: "CORRECT",
      correctedText: "修正后的文本",
      expectedRevision: 0,
    });

    // 成功后重新拉块列表（首屏 1 次 + 刷新 1 次）
    await waitFor(() => expect(blockGetCalls().length).toBeGreaterThanOrEqual(2));
  });

  it("409 冲突：显示后端 message 并提示刷新，不静默", async () => {
    const errorSpy = vi
      .spyOn(message, "error")
      .mockReturnValue(1 as unknown as ReturnType<typeof message.error>);
    httpMock.post.mockRejectedValueOnce({
      response: {
        status: 409,
        data: { detail: "块已被他人修订，请刷新后重试" },
      },
    });

    renderDrawer();
    await waitForBlocks();

    fireEvent.click(screen.getAllByRole("button", { name: /确\s*认/ })[0]);

    await waitFor(() => expect(errorSpy).toHaveBeenCalled());
    const toast = errorSpy.mock.calls.map((call) => String(call[0]).trim()).join(" | ");
    expect(toast).toContain("块已被他人修订，请刷新后重试");
    // 冲突后自动刷新列表（拿到最新 revision）
    await waitFor(() => expect(blockGetCalls().length).toBeGreaterThanOrEqual(2));
  });

  it("非 admin 无修正/确认按钮（列表只读）", async () => {
    useAuthStore.setState({ user: NORMAL_USER });
    renderDrawer();
    await waitForBlocks();

    expect(screen.queryByRole("button", { name: /修\s*正/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /确\s*认/ })).toBeNull();
    // 块内容仍可见
    expect(screen.getByText("段落二内容")).toBeTruthy();
  });
});
