/** APP-02 · 纯函数单测：RunRead 映射 / 错误分类 / 身份键。 */

import { describe, expect, it } from "vitest";

import {
  citationsOf,
  classifyAppError,
  isAuthOrVersionFailure,
  mapRunToAssistantFields,
} from "../utils/aiAppRuntime";
import { appIdentityKeyOf } from "../stores/aiAppDirectoryStore";
import type { AiApplicationRun } from "../types/aiApplications";

function run(overrides: Partial<AiApplicationRun> = {}): AiApplicationRun {
  return {
    runId: "r-1",
    executionId: "e-1",
    sessionId: "s-1",
    appKey: "proc",
    versionNo: 2,
    manifestDigest: "digest-2",
    status: "SUCCEEDED",
    question: "问题",
    result: null,
    evidenceLocator: null,
    errorCode: null,
    errorMessage: null,
    createdTime: "2026-12-27T00:00:00+00:00",
    finishedTime: null,
    resumed: false,
    ...overrides,
  };
}

describe("APP-02 aiAppRuntime 纯函数", () => {
  it("mapRunToAssistantFields 取服务端 answer 文本与显式降级原因", () => {
    const mapped = mapRunToAssistantFields(
      run({
        result: {
          answer: { answerStatus: "OK", answer: "  服务端回答  " },
          runContract: {
            degradation: {
              degraded: true,
              reasons: ["UNIFIED_QUERY_NOT_BOUND", 42, "STATIC_DATASET_NO_REFRESH"] as unknown as string[],
            },
          },
        },
      }),
    );
    expect(mapped.content).toBe("服务端回答");
    expect(mapped.answerStatus).toBe("OK");
    expect(mapped.degradedReasons).toEqual([
      "UNIFIED_QUERY_NOT_BOUND",
      "STATIC_DATASET_NO_REFRESH",
    ]);
    expect(mapped.isError).toBe(false);
    expect(mapped.versionNo).toBe(2);
    expect(mapped.runId).toBe("r-1");
  });

  it("mapRunToAssistantFields 无 answer 时保留明确状态；失败运行标 isError", () => {
    const degraded = mapRunToAssistantFields(
      run({ result: { answer: { answerStatus: "LLM_UNAVAILABLE", answer: null } } }),
    );
    expect(degraded.content).toBe("");
    expect(degraded.answerStatus).toBe("LLM_UNAVAILABLE");
    expect(degraded.isError).toBe(false);

    const failed = mapRunToAssistantFields(
      run({ status: "FAILED", errorCode: "RUN_FAILED", errorMessage: "执行失败" }),
    );
    expect(failed.isError).toBe(true);
    expect(failed.errorCode).toBe("RUN_FAILED");
    expect(failed.errorMessage).toBe("执行失败");
    expect(failed.degradedReasons).toEqual([]);
  });

  it("classifyAppError 区分中止 / 受限 / 版本失效 / 功能关闭 / 系统错误", () => {
    const abort = classifyAppError({ name: "AbortError" });
    expect(abort.isAbort).toBe(true);
    expect(classifyAppError({ code: "ERR_CANCELED" }).isAbort).toBe(true);

    const forbidden = classifyAppError({
      status: 403,
      details: { code: "APPLICATION_NOT_AUTHORIZED" },
      message: "无权",
    });
    expect(forbidden.isRestricted).toBe(true);
    expect(forbidden.isVersionUnavailable).toBe(false);
    expect(forbidden.code).toBe("APPLICATION_NOT_AUTHORIZED");
    expect(forbidden.message).toBe("无权");

    const notFound = classifyAppError({ response: { status: 404 } });
    expect(notFound.status).toBe(404);
    expect(notFound.isFeatureUnavailable).toBe(true);
    expect(notFound.isRestricted).toBe(true);
    expect(notFound.message).toBe("HTTP 404");

    const retired = classifyAppError({
      response: { data: { details: { code: "VERSION_RETIRED" } } },
      status: 409,
    });
    expect(retired.isVersionUnavailable).toBe(true);
    expect(retired.code).toBe("VERSION_RETIRED");
    expect(isAuthOrVersionFailure({ status: 403 })).toBe(true);
    expect(isAuthOrVersionFailure({ status: 400 })).toBe(false);

    const unknown = classifyAppError(undefined);
    expect(unknown.status).toBeUndefined();
    expect(unknown.code).toBeUndefined();
    expect(unknown.message).toBe("");
    expect(unknown.isRestricted).toBe(false);
  });

  it("citationsOf 对空值返回空数组，对证据返回引用列表", () => {
    expect(citationsOf(null)).toEqual([]);
    const citations = [
      {
        citationId: "c1",
        snapshotId: "s1",
        documentId: "d1",
        versionId: "v1",
        locator: "page:1",
        text: "正文",
      },
    ];
    expect(
      citationsOf({
        runId: "r-1",
        executionId: "e-1",
        appKey: "proc",
        versionNo: 1,
        manifestDigest: "d",
        evidenceLocator: {},
        citations,
      }),
    ).toEqual(citations);
  });

  it("appIdentityKeyOf 按身份 + 排序后的组织生成；无用户时返回 null", () => {
    expect(appIdentityKeyOf(null, "token")).toBeNull();
    expect(
      appIdentityKeyOf({ id: 1, username: "proc", organizations: ["B", "A"] }, "t"),
    ).toBe("1:proc:A,B");
    expect(appIdentityKeyOf({ id: 2, username: "x" }, "t")).toBe("2:x:");
    expect(appIdentityKeyOf({ id: 3, username: "" }, null)).toBeNull();
  });
});
