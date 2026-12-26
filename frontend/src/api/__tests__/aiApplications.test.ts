/**
 * P1-08 · AI 应用管理 API 层单元测试（真实现 + mock httpClient）。
 *
 * 背景：src/pages/__tests__/p1_08.test.tsx 用 vi.mock("../../api/aiApplications")
 * 把本模块整体 mock 掉了 ⇒ 模块的真实实现从未被执行，覆盖率分母里 22 个函数
 * 全部记为未覆盖。本文件直接 import 真实现，只 mock 底层 httpClient，逐个断言：
 *   - HTTP method / URL（appKey 走 encodeURIComponent 转义）
 *   - payload 原样传递
 *   - 返回值取 res.data
 *   - 错误码解析的两种形态（detail.code / response.data.details.code）
 *   - timeout 判定（ECONNABORTED）与 404 判定
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Mock } from "vitest";
import { httpClient } from "../client";
import {
  addAiApplicationGrant,
  aiApplicationErrorCode,
  aiApplicationErrorIssues,
  aiApplicationErrorStatus,
  aiApplicationValidationDetail,
  createAiApplication,
  createAiApplicationVersion,
  createMyAiApplicationSession,
  disableAiApplication,
  enableAiApplication,
  getAiApplication,
  getAiApplicationDiff,
  getAiApplicationHistory,
  getMyAiApplicationRun,
  getMyAiApplicationRunEvidence,
  getMyAiApplicationSession,
  grayAiApplicationVersion,
  isAiApplicationNotFound,
  isAiApplicationTimeout,
  listAiApplications,
  listMyAiApplicationRuns,
  listMyAiApplicationSessions,
  listMyAiApplications,
  publishAiApplicationVersion,
  queryMyAiApplication,
  removeAiApplicationGrant,
  resolveMyAiApplication,
  retireAiApplication,
  retireAiApplicationVersion,
  rollbackAiApplication,
  updateAiApplication,
  updateAiApplicationVersion,
  validateAiApplicationVersion,
  withdrawAiApplicationGray,
} from "../aiApplications";

vi.mock("../client", () => ({
  httpClient: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    delete: vi.fn(),
  },
}));

/** appKey 含斜杠与空格 ⇒ 必须验证 encodeURIComponent 转义生效。 */
const APP_KEY = "procurement/readonly app";

const get = httpClient.get as Mock;
const post = httpClient.post as Mock;
const put = httpClient.put as Mock;
const del = httpClient.delete as Mock;

describe("aiApplications API 层", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  // -------------------------------------------------------------------------
  // 错误解析辅助函数
  // -------------------------------------------------------------------------
  describe("错误解析辅助函数", () => {
    it("aiApplicationErrorStatus 优先取 response.status，其次取顶层 status，都没有则 undefined", () => {
      expect(aiApplicationErrorStatus({ response: { status: 404 } })).toBe(404);
      expect(aiApplicationErrorStatus({ status: 500 })).toBe(500);
      expect(aiApplicationErrorStatus({ response: { status: 409 }, status: 500 })).toBe(409);
      expect(aiApplicationErrorStatus(undefined)).toBeUndefined();
      expect(aiApplicationErrorStatus({})).toBeUndefined();
    });

    it("aiApplicationErrorCode 解析 detail.code 与 response.data.details.code 两种形态", () => {
      expect(aiApplicationErrorCode({ detail: { code: "REVISION_CONFLICT" } })).toBe(
        "REVISION_CONFLICT",
      );
      expect(
        aiApplicationErrorCode({
          response: { data: { details: { code: "SEMANTIC_RELEASE_NOT_FOUND" } } },
        }),
      ).toBe("SEMANTIC_RELEASE_NOT_FOUND");
      // detail.code 优先于嵌套形态
      expect(
        aiApplicationErrorCode({
          detail: { code: "FIRST" },
          response: { data: { details: { code: "SECOND" } } },
        }),
      ).toBe("FIRST");
    });

    it("aiApplicationErrorCode 对非字符串 code / 缺失返回 undefined", () => {
      expect(aiApplicationErrorCode({ detail: { code: 42 } })).toBeUndefined();
      expect(aiApplicationErrorCode({ response: { data: { details: {} } } })).toBeUndefined();
      expect(aiApplicationErrorCode(undefined)).toBeUndefined();
    });

    it("isAiApplicationTimeout 只认 ECONNABORTED", () => {
      expect(isAiApplicationTimeout({ code: "ECONNABORTED" })).toBe(true);
      expect(isAiApplicationTimeout({ code: "ETIMEDOUT" })).toBe(false);
      expect(isAiApplicationTimeout(undefined)).toBe(false);
    });

    it("isAiApplicationNotFound 依据 404 状态判定", () => {
      expect(isAiApplicationNotFound({ response: { status: 404 } })).toBe(true);
      expect(isAiApplicationNotFound({ response: { status: 403 } })).toBe(false);
      expect(isAiApplicationNotFound({ status: 404 })).toBe(true);
      expect(isAiApplicationNotFound(undefined)).toBe(false);
    });
  });

  // -------------------------------------------------------------------------
  // REST 包装函数
  // -------------------------------------------------------------------------
  it("listAiApplications GET /ai-applications 并返回 res.data", async () => {
    const payload = [{ appKey: "a", name: "A" }];
    get.mockResolvedValue({ data: payload });
    await expect(listAiApplications()).resolves.toBe(payload);
    expect(get).toHaveBeenCalledWith("/ai-applications");
  });

  it("getAiApplication GET 转义后的应用键路径", async () => {
    const payload = { appKey: APP_KEY };
    get.mockResolvedValue({ data: payload });
    await expect(getAiApplication(APP_KEY)).resolves.toBe(payload);
    expect(get).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}`,
    );
  });

  it("createAiApplication POST 应用清单 payload", async () => {
    const payload = {
      appKey: "procurement-readonly",
      name: "采购只读问答",
      organizationScope: null,
      owner: "p108-admin",
      description: null,
    };
    post.mockResolvedValue({ data: payload });
    await expect(createAiApplication(payload)).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith("/ai-applications", payload);
  });

  it("addAiApplicationGrant POST grants 并补齐 permission=READ", async () => {
    const payload = { appKey: "a", name: "A" };
    post.mockResolvedValue({ data: payload });
    await expect(
      addAiApplicationGrant(APP_KEY, { subjectType: "ROLE", subjectKey: "R1" }),
    ).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/grants`,
      { subjectType: "ROLE", subjectKey: "R1", permission: "READ" },
    );
  });

  it("removeAiApplicationGrant DELETE grants/{grantId}", async () => {
    const payload = { appKey: "a", name: "A" };
    del.mockResolvedValue({ data: payload });
    await expect(removeAiApplicationGrant(APP_KEY, 7)).resolves.toBe(payload);
    expect(del).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/grants/7`,
    );
  });

  it("createAiApplicationVersion POST versions 原样传递 payload", async () => {
    const payload = { versionNo: 3 };
    post.mockResolvedValue({ data: payload });
    await expect(
      createAiApplicationVersion(APP_KEY, {
        manifest: { a: 1 },
        sourceVersionId: 2,
        changeReason: "候选",
      }),
    ).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/versions`,
      { manifest: { a: 1 }, sourceVersionId: 2, changeReason: "候选" },
    );
  });

  it("updateAiApplicationVersion PUT versions/{versionNo}", async () => {
    const payload = { versionNo: 3 };
    put.mockResolvedValue({ data: payload });
    await expect(
      updateAiApplicationVersion(APP_KEY, 3, {
        manifest: { a: 1 },
        changeReason: "修订",
        expectedRevision: 5,
      }),
    ).resolves.toBe(payload);
    expect(put).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/versions/3`,
      { manifest: { a: 1 }, changeReason: "修订", expectedRevision: 5 },
    );
  });

  it("validateAiApplicationVersion POST versions/{versionNo}/validate", async () => {
    const payload = { valid: true };
    post.mockResolvedValue({ data: payload });
    await expect(validateAiApplicationVersion(APP_KEY, 3)).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/versions/3/validate`,
    );
  });

  it("grayAiApplicationVersion POST versions/{versionNo}/gray 传受众与期望修订号", async () => {
    const payload = { appKey: "a", name: "A" };
    post.mockResolvedValue({ data: payload });
    const audience = { roles: ["R1"], userIds: [], organizations: [] };
    await expect(
      grayAiApplicationVersion(APP_KEY, 3, audience, 9),
    ).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/versions/3/gray`,
      { audience, expectedRevision: 9 },
    );
  });

  it("withdrawAiApplicationGray POST gray/withdraw", async () => {
    const payload = { appKey: "a", name: "A" };
    post.mockResolvedValue({ data: payload });
    await expect(withdrawAiApplicationGray(APP_KEY, 9)).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/gray/withdraw`,
      { expectedRevision: 9 },
    );
  });

  it("publishAiApplicationVersion POST versions/{versionNo}/publish", async () => {
    const payload = { appKey: "a", name: "A" };
    post.mockResolvedValue({ data: payload });
    await expect(publishAiApplicationVersion(APP_KEY, 3, 9)).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/versions/3/publish`,
      { expectedRevision: 9 },
    );
  });

  it("retireAiApplicationVersion POST versions/{versionNo}/retire，reason 缺省为 null", async () => {
    const payload = { appKey: "a", name: "A" };
    post.mockResolvedValue({ data: payload });
    await expect(retireAiApplicationVersion(APP_KEY, 3, 9)).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/versions/3/retire`,
      { expectedRevision: 9, reason: null },
    );
    await expect(
      retireAiApplicationVersion(APP_KEY, 3, 9, "到期退役"),
    ).resolves.toBe(payload);
    expect(post).toHaveBeenLastCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/versions/3/retire`,
      { expectedRevision: 9, reason: "到期退役" },
    );
  });

  it("disableAiApplication POST disable，reason 缺省为 null", async () => {
    const payload = { appKey: "a", name: "A" };
    post.mockResolvedValue({ data: payload });
    await expect(disableAiApplication(APP_KEY, 9)).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/disable`,
      { expectedRevision: 9, reason: null },
    );
    await expect(disableAiApplication(APP_KEY, 9, "维护窗口")).resolves.toBe(payload);
    expect(post).toHaveBeenLastCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/disable`,
      { expectedRevision: 9, reason: "维护窗口" },
    );
  });

  it("enableAiApplication POST enable", async () => {
    const payload = { appKey: "a", name: "A" };
    post.mockResolvedValue({ data: payload });
    await expect(enableAiApplication(APP_KEY, 9)).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/enable`,
      { expectedRevision: 9 },
    );
  });

  it("retireAiApplication POST retire，reason 缺省为 null", async () => {
    const payload = { appKey: "a", name: "A" };
    post.mockResolvedValue({ data: payload });
    await expect(retireAiApplication(APP_KEY, 9)).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/retire`,
      { expectedRevision: 9, reason: null },
    );
    await expect(retireAiApplication(APP_KEY, 9, "下线")).resolves.toBe(payload);
    expect(post).toHaveBeenLastCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/retire`,
      { expectedRevision: 9, reason: "下线" },
    );
  });

  it("rollbackAiApplication POST rollback 传目标版本号与期望修订号", async () => {
    const payload = { appKey: "a", name: "A" };
    post.mockResolvedValue({ data: payload });
    await expect(rollbackAiApplication(APP_KEY, 1, 9)).resolves.toBe(payload);
    expect(post).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/rollback`,
      { targetVersionNo: 1, expectedRevision: 9 },
    );
  });

  it("getAiApplicationDiff GET diff 并传 from/to 查询参数", async () => {
    const payload = { fromVersionNo: 1, toVersionNo: 2, changes: [] };
    get.mockResolvedValue({ data: payload });
    await expect(getAiApplicationDiff(APP_KEY, 1, 2)).resolves.toBe(payload);
    expect(get).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/diff`,
      { params: { fromVersionNo: 1, toVersionNo: 2 } },
    );
  });

  it("getAiApplicationHistory GET history，默认 limit=50 offset=0 且可覆盖", async () => {
    const payload = [{ id: 1 }];
    get.mockResolvedValue({ data: payload });
    await expect(getAiApplicationHistory(APP_KEY)).resolves.toBe(payload);
    expect(get).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/history`,
      { params: { limit: 50, offset: 0 } },
    );
    await expect(getAiApplicationHistory(APP_KEY, 10, 20)).resolves.toBe(payload);
    expect(get).toHaveBeenLastCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}/history`,
      { params: { limit: 10, offset: 20 } },
    );
  });

  it("updateAiApplication PUT 转义后的应用键路径并原样传 payload", async () => {
    const payload = { appKey: "a", name: "A" };
    put.mockResolvedValue({ data: payload });
    await expect(
      updateAiApplication(APP_KEY, { owner: "p108-proc", organizationScope: "PLANT" }),
    ).resolves.toBe(payload);
    expect(put).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}`,
      { owner: "p108-proc", organizationScope: "PLANT" },
    );
  });

  it("aiApplicationErrorCode 优先取 details.code（领域异常口径）", () => {
    expect(aiApplicationErrorCode({ details: { code: "REVISION_CONFLICT" } })).toBe(
      "REVISION_CONFLICT",
    );
    expect(
      aiApplicationErrorCode({
        details: { code: "FIRST" },
        detail: { code: "SECOND" },
      }),
    ).toBe("FIRST");
  });

  it("aiApplicationErrorIssues 读 details.errors[] 并补默认严重度", () => {
    const issues = aiApplicationErrorIssues({
      details: {
        errors: [
          {
            field: "query.kind",
            reason: "QUERY_INVALID",
            message: "未选择查询口径",
            fixEntry: "在向导第 7 步选择查询类型",
            severity: "INCOMPLETE",
          },
          { field: "tools.toolNames", reason: "TOOL_DISABLED", message: "工具已禁用" },
        ],
      },
    });
    expect(issues).toHaveLength(2);
    expect(issues[0]).toEqual({
      field: "query.kind",
      reason: "QUERY_INVALID",
      message: "未选择查询口径",
      fixEntry: "在向导第 7 步选择查询类型",
      severity: "INCOMPLETE",
    });
    // 缺 severity ⇒ 保守按硬错误处理
    expect(issues[1].severity).toBe("INVALID");
    expect(issues[1].fixEntry).toBe("");
    expect(aiApplicationErrorIssues({})).toEqual([]);
    expect(aiApplicationErrorIssues(undefined)).toEqual([]);
  });

  it("aiApplicationValidationDetail 优先用 details.errors[] 的字段级清单", () => {
    const detail = aiApplicationValidationDetail({
      details: {
        errors: [
          { field: "query.kind", message: "未选择查询口径" },
          { field: "tools.toolNames", message: "工具已禁用" },
        ],
      },
    });
    expect(detail).toBe("query.kind: 未选择查询口径; tools.toolNames: 工具已禁用");
  });

  it("updateAiApplication 原样传递显式 null 与 expectedRevision", async () => {
    const payload = { appKey: "a", name: "A" };
    put.mockResolvedValue({ data: payload });
    await expect(
      updateAiApplication(APP_KEY, {
        owner: null,
        organizationScope: null,
        expectedRevision: 7,
      }),
    ).resolves.toBe(payload);
    expect(put).toHaveBeenCalledWith(
      `/ai-applications/${encodeURIComponent(APP_KEY)}`,
      { owner: null, organizationScope: null, expectedRevision: 7 },
    );
  });

  it("aiApplicationValidationDetail 支持单字段形态 details.field", () => {
    const detail = aiApplicationValidationDetail({
      details: { field: "organizationScope" },
      message: "组织 NOT_EXIST 不存在",
    });
    expect(detail).toBe("organizationScope: 组织 NOT_EXIST 不存在");
  });

  it("HTTP 失败时包装函数原样抛出错误", async () => {
    const failure = Object.assign(new Error("boom"), { response: { status: 500 } });
    get.mockRejectedValue(failure);
    await expect(listAiApplications()).rejects.toBe(failure);
  });

  // -------------------------------------------------------------------------
  // APP-02 · 普通用户应用入口 / 应用模式调度（R6–R9）
  // -------------------------------------------------------------------------
  describe("APP-02 普通用户应用 API", () => {
    it("listMyAiApplications GET /me/ai-applications 并传递分页与 signal", async () => {
      const page = { items: [], total: 0, limit: 20, offset: 0 };
      get.mockResolvedValue({ data: page });
      const controller = new AbortController();
      await expect(
        listMyAiApplications({ limit: 10, offset: 5 }, { signal: controller.signal }),
      ).resolves.toBe(page);
      expect(get).toHaveBeenCalledWith("/me/ai-applications", {
        params: { limit: 10, offset: 5 },
        signal: controller.signal,
      });
    });

    it("listMyAiApplications 默认空参数", async () => {
      get.mockResolvedValue({ data: { items: [], total: 0, limit: 20, offset: 0 } });
      await listMyAiApplications();
      expect(get).toHaveBeenCalledWith("/me/ai-applications", {
        params: {},
        signal: undefined,
      });
    });

    it("resolveMyAiApplication GET /ai-applications/{appKey}/resolve（路径编码）", async () => {
      const resolved = { appKey: "a/b", versionNo: 2 };
      get.mockResolvedValue({ data: resolved });
      await expect(resolveMyAiApplication("a/b")).resolves.toBe(resolved);
      expect(get).toHaveBeenCalledWith(
        `/ai-applications/${encodeURIComponent("a/b")}/resolve`,
        { signal: undefined },
      );
    });

    it("createMyAiApplicationSession POST /sessions（仅用户发起时调用）", async () => {
      const created = { sessionId: "s-1" };
      post.mockResolvedValue({ data: created });
      await expect(createMyAiApplicationSession("proc")).resolves.toBe(created);
      expect(post).toHaveBeenCalledWith(
        "/ai-applications/proc/sessions",
        undefined,
        { signal: undefined },
      );
    });

    it("getMyAiApplicationSession GET /sessions/{sessionId}（路径编码）", async () => {
      get.mockResolvedValue({ data: { sessionId: "s/1" } });
      await getMyAiApplicationSession("proc", "s/1");
      expect(get).toHaveBeenCalledWith(
        `/ai-applications/proc/sessions/${encodeURIComponent("s/1")}`,
        { signal: undefined },
      );
    });

    it("queryMyAiApplication POST /query 原样提交契约字段", async () => {
      const run = { runId: "r-1", executionId: "e-1", versionNo: 1 };
      post.mockResolvedValue({ data: run });
      const payload = {
        sessionId: "s-1",
        question: "哪些逾期？",
        filters: { organizationCodes: ["A"] },
        parameters: { x: 1 },
      };
      await expect(queryMyAiApplication("proc", payload)).resolves.toBe(run);
      expect(post).toHaveBeenCalledWith(
        "/ai-applications/proc/query",
        payload,
        { signal: undefined },
      );
    });

    it("listMyAiApplicationSessions GET /sessions 并带分页", async () => {
      const page = { items: [], total: 0, limit: 20, offset: 0 };
      get.mockResolvedValue({ data: page });
      await listMyAiApplicationSessions("proc", { limit: 20, offset: 20 });
      expect(get).toHaveBeenCalledWith("/ai-applications/proc/sessions", {
        params: { limit: 20, offset: 20 },
        signal: undefined,
      });
    });

    it("listMyAiApplicationRuns GET /sessions/{sessionId}/runs", async () => {
      const page = { items: [], total: 0, limit: 20, offset: 0 };
      get.mockResolvedValue({ data: page });
      await listMyAiApplicationRuns("proc", "s-1", { limit: 50, offset: 0 });
      expect(get).toHaveBeenCalledWith(
        "/ai-applications/proc/sessions/s-1/runs",
        { params: { limit: 50, offset: 0 }, signal: undefined },
      );
    });

    it("getMyAiApplicationRun / getMyAiApplicationRunEvidence 走运行路径", async () => {
      get.mockResolvedValueOnce({ data: { runId: "r-1" } });
      await expect(getMyAiApplicationRun("proc", "r-1")).resolves.toEqual({ runId: "r-1" });
      expect(get).toHaveBeenLastCalledWith("/ai-applications/proc/runs/r-1", {
        signal: undefined,
      });
      get.mockResolvedValueOnce({ data: { runId: "r-1", citations: [] } });
      await expect(getMyAiApplicationRunEvidence("proc", "r-1")).resolves.toEqual({
        runId: "r-1",
        citations: [],
      });
      expect(get).toHaveBeenLastCalledWith("/ai-applications/proc/runs/r-1/evidence", {
        signal: undefined,
      });
    });
  });
});
