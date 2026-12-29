import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import axios from "axios";
import { createHttpClient, setMessageApi } from "../api/client";
import {
  GLOBAL_ERROR_TOAST_KEY,
  getGlobalErrorSnapshot,
  resetGlobalErrorSnapshot,
} from "../api/globalErrorToast";

/**
 * DEV-16：后端断开瞬间，页面上多个并发探针各自失败，拦截器对**每个**失败都弹一条
 * 全局 toast ⇒ 13 条「请求失败 (HTTP 500)」纵向堆叠铺满工作区（遮挡内容）。
 *
 * 口径：全局错误提示**单槽位** —— 固定 antd key ⇒ 同一时刻最多 1 条；
 * 同时错误不被吞掉（计数可见 + 控制台留痕）。
 */

vi.mock("axios", () => {
  const instance = {
    interceptors: {
      request: { use: vi.fn() },
      response: { use: vi.fn() },
    },
    get: vi.fn(),
    post: vi.fn(),
  };
  return {
    default: { create: vi.fn(() => instance) },
  };
});

interface MessageCall {
  content: string;
  config?: { key?: string; onClose?: () => void };
}

describe("api/client 全局错误提示单槽位（DEV-16）", () => {
  let responseHandlers: { onFulfilled: Function; onRejected: Function };
  let calls: MessageCall[];

  beforeEach(() => {
    resetGlobalErrorSnapshot();
    calls = [];
    responseHandlers = { onFulfilled: () => {}, onRejected: () => {} };
    const instance = (axios.create as ReturnType<typeof vi.fn>)();
    (instance.interceptors.response.use as ReturnType<typeof vi.fn>).mockImplementation(
      (onFulfilled: Function, onRejected: Function) => {
        responseHandlers.onFulfilled = onFulfilled;
        responseHandlers.onRejected = onRejected;
      },
    );
    createHttpClient();
    setMessageApi({
      open: (args: { content: string; key?: string; onClose?: () => void }) => {
        calls.push({ content: args.content, config: { key: args.key, onClose: args.onClose } });
      },
    } as never);
  });

  afterEach(() => {
    vi.clearAllMocks();
    setMessageApi(null);
  });

  function httpError(status: number, url: string, body?: unknown) {
    return {
      response: { status, data: body ?? "" },
      config: { url },
      message: `Request failed with status code ${status}`,
    };
  }

  it("13 个并发失败只占 1 个提示槽位（key 恒定 ⇒ antd 原地更新同一条）", async () => {
    for (let i = 0; i < 13; i += 1) {
      await responseHandlers.onRejected(httpError(500, "/business-objects")).catch(
        () => undefined,
      );
    }

    expect(calls).toHaveLength(13);
    const keys = new Set(calls.map((c) => c.config?.key));
    expect(keys.size).toBe(1);
    expect([...keys]).toEqual([GLOBAL_ERROR_TOAST_KEY]);
  });

  it("最后一条提示带上聚合计数（错误没被吞掉：用户看得见一共几条）", async () => {
    for (let i = 0; i < 13; i += 1) {
      await responseHandlers.onRejected(httpError(500, "/business-objects")).catch(
        () => undefined,
      );
    }

    expect(calls[12].content).toContain("×13");
    expect(getGlobalErrorSnapshot().count).toBe(13);
  });

  it("提示关闭后计数归零，下一轮重新计数", async () => {
    await responseHandlers.onRejected(httpError(500, "/a")).catch(() => undefined);
    expect(calls[0].content).not.toContain("×");

    calls[0].config?.onClose?.();

    expect(getGlobalErrorSnapshot().count).toBe(0);
  });

  it("不同文案也共用同一个槽位（不会各自堆一条）", async () => {
    await responseHandlers.onRejected(httpError(500, "/a")).catch(() => undefined);
    await responseHandlers
      .onRejected(httpError(403, "/b", { error: "无权修改该资源" }))
      .catch(() => undefined);

    const keys = new Set(calls.map((c) => c.config?.key));
    expect(keys.size).toBe(1);
    expect(getGlobalErrorSnapshot().messages).toEqual([
      "请求失败 (HTTP 500)",
      "无权修改该资源",
    ]);
  });

  it("失败会留下控制台诊断痕迹（方法/URL/状态），便于定位是哪个接口挂了", async () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);

    await responseHandlers.onRejected(httpError(500, "/business-objects")).catch(
      () => undefined,
    );

    expect(spy).toHaveBeenCalled();
    const logged = spy.mock.calls.map((c) => c.join(" ")).join("\n");
    expect(logged).toContain("/business-objects");
    expect(logged).toContain("500");
    spy.mockRestore();
  });

  it("401 / 预期 404 / silentErrors 仍然不弹全局提示（回归守卫）", async () => {
    await responseHandlers.onRejected(httpError(401, "/auth/me")).catch(() => undefined);
    await responseHandlers.onRejected(httpError(404, "/datasources/12/schema")).catch(
      () => undefined,
    );
    await responseHandlers
      .onRejected({ ...httpError(500, "/jobs/1/progress"), config: { url: "/jobs/1/progress", silentErrors: true } })
      .catch(() => undefined);

    expect(calls).toHaveLength(0);
  });
});
