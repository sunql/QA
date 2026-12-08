/** 收藏共享 store 并发正确性测试（2026-12-08 终审 IMPORTANT-4）。
 *
 * 覆盖三件事：
 * 1. 同 tick 两次 toggle ⇒ 串行化，第二次 PUT 基于第一次完成后的最新 codes；
 * 2. ensureLoaded 旧响应迟到（换人 / reset 后）⇒ 丢弃，不覆盖新用户数据；
 * 3. setCodes 只做首份快照注入 ⇒ 已有本地状态时不覆盖。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const homeApiMock = vi.hoisted(() => ({
  fetchHomeFavorites: vi.fn(),
  saveHomeFavorites: vi.fn(),
}));
vi.mock("../api/home", () => homeApiMock);

import type { AuthMeRead } from "../types/auth";
import { useAuthStore } from "../stores/authStore";
import { useHomeFavoritesStore } from "../stores/homeFavoritesStore";

interface Deferred<T> {
  promise: Promise<T>;
  resolve: (value: T) => void;
  reject: (reason: unknown) => void;
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function setIdentity(userId: number | null, token: string | null): void {
  useAuthStore.setState({
    token,
    user: userId === null ? null : ({ id: userId } as unknown as AuthMeRead),
  });
}

describe("homeFavoritesStore", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useHomeFavoritesStore.getState().reset();
    setIdentity(null, null);
  });

  it("同 tick 两次 toggle：第二次 PUT 基于第一次完成后的最新 codes", async () => {
    const firstSave = deferred<string[]>();
    homeApiMock.saveHomeFavorites.mockImplementationOnce(
      () => firstSave.promise,
    );
    homeApiMock.saveHomeFavorites.mockImplementationOnce(
      async (codes: string[]) => codes,
    );

    const toggleA = useHomeFavoritesStore.getState().toggle("item.a");
    const toggleB = useHomeFavoritesStore.getState().toggle("item.b");

    // 第一次请求在飞时，第二次**尚未**发出（串行化，不并发 PUT）。
    await vi.waitFor(() => {
      expect(homeApiMock.saveHomeFavorites).toHaveBeenCalledTimes(1);
    });
    expect(homeApiMock.saveHomeFavorites.mock.calls[0][0]).toEqual(["item.a"]);
    expect(homeApiMock.saveHomeFavorites).toHaveBeenCalledTimes(1);

    firstSave.resolve(["item.a"]);
    await toggleA;
    await toggleB;

    // 第二次基于完成后的 codes（含 item.a）计算增量 ⇒ 不是 ["item.b"]。
    expect(homeApiMock.saveHomeFavorites).toHaveBeenCalledTimes(2);
    expect(homeApiMock.saveHomeFavorites.mock.calls[1][0]).toEqual([
      "item.a",
      "item.b",
    ]);
    expect(useHomeFavoritesStore.getState().codes).toEqual([
      "item.a",
      "item.b",
    ]);
  });

  it("ensureLoaded 旧响应迟到：换人后丢弃，不覆盖新用户数据", async () => {
    setIdentity(1, "token-1");
    const oldFetch = deferred<string[]>();
    homeApiMock.fetchHomeFavorites.mockImplementationOnce(() => oldFetch.promise);
    const oldLoad = useHomeFavoritesStore.getState().ensureLoaded();
    await vi.waitFor(() => {
      expect(homeApiMock.fetchHomeFavorites).toHaveBeenCalledTimes(1);
    });

    // 换人：先作废（reset 推进代际），新用户的 GET 先返回。
    setIdentity(2, "token-2");
    useHomeFavoritesStore.getState().reset();
    homeApiMock.fetchHomeFavorites.mockResolvedValueOnce(["item.new"]);
    await useHomeFavoritesStore.getState().ensureLoaded();
    expect(useHomeFavoritesStore.getState().codes).toEqual(["item.new"]);

    // 旧用户的响应此时才到 ⇒ 必须丢弃。
    oldFetch.resolve(["item.old"]);
    await oldLoad;
    expect(useHomeFavoritesStore.getState().codes).toEqual(["item.new"]);
    expect(useHomeFavoritesStore.getState().loaded).toBe(true);
  });

  it("setCodes 只注入首份快照：已有本地状态时跳过", () => {
    useHomeFavoritesStore.getState().setCodes(["item.a"]);
    expect(useHomeFavoritesStore.getState().codes).toEqual(["item.a"]);

    // 模拟 overview 迟到的旧快照注入 ⇒ 不得覆盖用户已更新的状态。
    useHomeFavoritesStore.getState().setCodes(["item.b"]);
    expect(useHomeFavoritesStore.getState().codes).toEqual(["item.a"]);
  });
});
