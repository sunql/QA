/** 统一知识草稿客户端（api/knowledgeDrafts）契约测试。
 *
 * 直接 import 真实实现，只 mock 底层 httpClient（避免整模块 mock 导致覆盖率归零）。
 * 钉住：路径、参数、预检字段白名单（只映射五字段）、重放空目标拒绝。
 */

import { beforeEach, describe, expect, it, vi } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../api/client", () => ({
  httpClient: httpMock,
  showMessageError: vi.fn(),
}));

import {
  approveDraft,
  getDraft,
  getKnowledgeDraft,
  listDraftProjections,
  listKnowledgeDrafts,
  preflightDraftItems,
  publishDraft,
  rejectDraft,
  replayDraftProjections,
  revokeDraft,
} from "../api/knowledgeDrafts";
import { getCanvasDraft } from "../api/ontologyCanvas";
import { getKnowledgeDraft as getModelingDraft } from "../api/ontologyModeling";

describe("api/knowledgeDrafts", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    httpMock.get.mockResolvedValue({ data: [] });
    httpMock.post.mockResolvedValue({ data: {} });
  });

  it("列表：默认 limit=50 / offset=0；releaseId 精确过滤与 signal 透传", async () => {
    await listKnowledgeDrafts();
    expect(httpMock.get).toHaveBeenCalledWith("/knowledge-drafts", {
      params: { limit: 50, offset: 0 },
    });

    const controller = new AbortController();
    await listKnowledgeDrafts({
      releaseId: 9,
      limit: 20,
      offset: 40,
      signal: controller.signal,
      silentErrors: true,
    });
    expect(httpMock.get).toHaveBeenLastCalledWith("/knowledge-drafts", {
      params: { limit: 20, offset: 40, releaseId: 9 },
      signal: controller.signal,
      silentErrors: true,
    });
  });

  it("详情：完整键编码，禁止截断；旧导出委托到同一客户端", async () => {
    await getDraft("ont 09/a", { silentErrors: true });
    expect(httpMock.get).toHaveBeenLastCalledWith(
      "/knowledge-drafts/ont%2009%2Fa",
      { silentErrors: true },
    );

    await getKnowledgeDraft("ont08-7");
    expect(httpMock.get).toHaveBeenLastCalledWith("/knowledge-drafts/ont08-7", {
      silentErrors: true,
    });

    await getCanvasDraft("dk 1");
    expect(httpMock.get).toHaveBeenLastCalledWith("/knowledge-drafts/dk%201");
    expect(getModelingDraft).toBeTypeOf("function");
  });

  it("预检：只映射 kind/operation/targetId/payload/baseDigest，丢弃额外字段", async () => {
    await preflightDraftItems(
      [
        {
          kind: "PROPERTY",
          operation: "UPDATE",
          targetId: 3,
          payload: { propertyAlias: "x" },
          baseDigest: "abc",
          // 额外字段（读取信封里的多余键）不得外发
          ...({ irrelevantField: "leak", items: [1] } as Record<string, unknown>),
        } as never,
      ],
      "ont08-7",
    );
    expect(httpMock.post).toHaveBeenLastCalledWith(
      "/knowledge-drafts/preflight",
      {
        items: [
          {
            kind: "PROPERTY",
            operation: "UPDATE",
            targetId: 3,
            payload: { propertyAlias: "x" },
            baseDigest: "abc",
          },
        ],
      },
      { params: { draftKey: "ont08-7" } },
    );

    await preflightDraftItems([
      { kind: "CLASS", operation: "CREATE", targetId: null, payload: {}, baseDigest: null },
    ]);
    expect(httpMock.post).toHaveBeenLastCalledWith(
      "/knowledge-drafts/preflight",
      {
        items: [
          { kind: "CLASS", operation: "CREATE", targetId: null, payload: {}, baseDigest: null },
        ],
      },
    );
  });

  it("审批 / 驳回 / 撤销 / 发布：各自独立端点与请求体", async () => {
    await approveDraft("k 1");
    expect(httpMock.post).toHaveBeenLastCalledWith(
      "/knowledge-drafts/k%201/approve",
    );
    await rejectDraft("k 1");
    expect(httpMock.post).toHaveBeenLastCalledWith(
      "/knowledge-drafts/k%201/reject",
    );
    await revokeDraft("k 1");
    expect(httpMock.post).toHaveBeenLastCalledWith(
      "/knowledge-drafts/k%201/revoke",
    );
    await publishDraft("k 1", "ont-test-1");
    expect(httpMock.post).toHaveBeenLastCalledWith(
      "/knowledge-drafts/k%201/publish",
      { version: "ont-test-1" },
    );
  });

  it("投影读取与重放：空目标直接拒绝；目标去重", async () => {
    const controller = new AbortController();
    await listDraftProjections(5, { signal: controller.signal, silentErrors: true });
    expect(httpMock.get).toHaveBeenLastCalledWith(
      "/knowledge-drafts/releases/5/projections",
      { signal: controller.signal, silentErrors: true },
    );

    await expect(replayDraftProjections(5, [])).rejects.toThrow(/未选目标禁止提交/);
    expect(httpMock.post).not.toHaveBeenCalledWith(
      "/knowledge-drafts/releases/5/projections/replay",
      expect.anything(),
      expect.anything(),
    );

    await replayDraftProjections(5, ["GRAPH", "GRAPH"]);
    expect(httpMock.post).toHaveBeenLastCalledWith(
      "/knowledge-drafts/releases/5/projections/replay",
      { targets: ["GRAPH"] },
    );
  });
});
