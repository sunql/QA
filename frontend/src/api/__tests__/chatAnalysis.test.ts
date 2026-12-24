/**
 * CHAT-02 · 分析面 API 层单元测试（真实现 + mock httpClient）。
 *
 * 背景：`src/pages/__tests__/v15_chat_02.test.tsx` 用 `vi.mock` 把本模块整体
 * mock 掉了 ⇒ 模块的真实实现从未被执行，覆盖率分母里 9 个函数全部记为未覆盖
 * （CI 首跑因此报 `Coverage for functions (79.93%) does not meet global
 * threshold (80%)`）。
 *
 * 本文件直接 import 真实现，只 mock 底层 httpClient，逐个断言：
 *   - HTTP method / URL（含 favoriteId / exportId 走路径拼接）
 *   - payload 原样传递（**前端不做算术、不推算总量**）
 *   - 返回值取 res.data（downloadChatExport 取 blob）
 *
 * ⚠️ 判权语义由**服务端**负责（撤权后按新范围重建 / 拒绝），本文件只验证
 * 前端如实转调，不重复实现判权逻辑。
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Mock } from "vitest";
import { httpClient } from "../client";
import {
  createChatExport,
  createChatFavorite,
  deleteChatFavorite,
  downloadChatExport,
  drilldownChat,
  listChatExports,
  listChatFavorites,
  openChatFavorite,
  shareChatExport,
} from "../chatAnalysis";

vi.mock("../client", () => ({
  httpClient: {
    get: vi.fn(),
    post: vi.fn(),
    delete: vi.fn(),
  },
}));

const get = httpClient.get as unknown as Mock;
const post = httpClient.post as unknown as Mock;
const del = httpClient.delete as unknown as Mock;

const filters = {
  orgCodes: ["A"],
  supplierKeys: [],
  materialKeys: [],
  dateFrom: null,
  dateTo: null,
  monthsBack: 3,
  minOverdueDays: null,
  overdueOnly: true,
};

beforeEach(() => {
  vi.clearAllMocks();
});

describe("chatAnalysis API", () => {
  it("drilldownChat 原样转调 POST /chat-analysis/drilldown 并取 res.data", async () => {
    const payload = { question: "逾期多少", metricCode: "OVERDUE_QTY", filters };
    post.mockResolvedValue({ data: { total: 2, totalRows: 2 } });

    const result = await drilldownChat(payload);

    expect(post).toHaveBeenCalledWith("/chat-analysis/drilldown", payload);
    expect(result).toEqual({ total: 2, totalRows: 2 });
  });

  it("createChatFavorite 只提交查询定义（问题 + 筛选），不含结果", async () => {
    const input = {
      title: "甲的逾期",
      question: "逾期多少",
      objectCode: "PO",
      metricCode: "OVERDUE_QTY",
      filters,
    };
    post.mockResolvedValue({ data: { favoriteId: 7 } });

    const result = await createChatFavorite(input);

    expect(post).toHaveBeenCalledWith("/chat-analysis/favorites", input);
    expect(result).toEqual({ favoriteId: 7 });
  });

  it("listChatFavorites 走 GET /chat-analysis/favorites", async () => {
    get.mockResolvedValue({ data: [{ favoriteId: 7 }] });

    const result = await listChatFavorites();

    expect(get).toHaveBeenCalledWith("/chat-analysis/favorites");
    expect(result).toEqual([{ favoriteId: 7 }]);
  });

  it("openChatFavorite 走 POST .../favorites/{id}/open（服务端按当前权限重查）", async () => {
    post.mockResolvedValue({ data: { total: 2, overdueQty: 60 } });

    const result = await openChatFavorite(7);

    expect(post).toHaveBeenCalledWith("/chat-analysis/favorites/7/open", {});
    expect(result).toEqual({ total: 2, overdueQty: 60 });
  });

  it("deleteChatFavorite 走 DELETE .../favorites/{id} 且不取返回值", async () => {
    del.mockResolvedValue({ data: undefined });

    await deleteChatFavorite(7);

    expect(del).toHaveBeenCalledWith("/chat-analysis/favorites/7");
  });

  it("createChatExport 提交 format（excel / report）", async () => {
    const input = {
      title: "A 汇总",
      question: "逾期多少",
      objectCode: "PO",
      metricCode: "OVERDUE_QTY",
      filters,
      format: "excel" as const,
    };
    post.mockResolvedValue({ data: { exportId: 9 } });

    const result = await createChatExport(input);

    expect(post).toHaveBeenCalledWith("/chat-analysis/exports", input);
    expect(result).toEqual({ exportId: 9 });
  });

  it("listChatExports 走 GET /chat-analysis/exports", async () => {
    get.mockResolvedValue({ data: [{ exportId: 9 }] });

    const result = await listChatExports();

    expect(get).toHaveBeenCalledWith("/chat-analysis/exports");
    expect(result).toEqual([{ exportId: 9 }]);
  });

  it("downloadChatExport 按 blob 取字节（服务端按当前权限重新生成）", async () => {
    const blob = new Blob(["x"]) as unknown as Blob;
    get.mockResolvedValue({ data: blob });

    const result = await downloadChatExport(9);

    expect(get).toHaveBeenCalledWith("/chat-analysis/exports/9/download", {
      responseType: "blob",
    });
    expect(result).toBe(blob);
  });

  it("shareChatExport 返回 sharePath（**不是**公开地址，接收人仍须重新判权）", async () => {
    post.mockResolvedValue({ data: { sharePath: "/chat-analysis/shared/abc" } });

    const result = await shareChatExport(9);

    expect(post).toHaveBeenCalledWith("/chat-analysis/exports/9/share", {});
    expect(result).toBe("/chat-analysis/shared/abc");
  });
});
