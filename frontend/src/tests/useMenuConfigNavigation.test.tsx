/** NAV-03：新导航加载器 useNavigationShell（用户树 + 旧壳 404 回退）。
 *
 * 契约 §2.2 / §8.3：
 * - 200 ⇒ centers 模式；404（NAV_CENTERS_DISABLED 或普通 404）⇒ 回退旧 GET /menu-config；
 * - 5xx / 网络错误 ⇒ 显式错误 + 重试，不静默回退、不调用旧接口；
 * - 401 ⇒ 不静默回退旧壳（沿用登录失效处理，由 RequireAuth 跳登录）；
 * - 空授权是合法 200（centers=[] / utilities=[]），不是错误；
 * - 换人立即清空旧导航并丢弃迟到响应。
 */
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MenuConfig, NavigationConfig } from "../types/menuConfig";

const navMock = vi.hoisted(() => vi.fn());
const legacyMock = vi.hoisted(() => vi.fn());
vi.mock("../api/menuConfig", () => ({
  fetchNavigationConfig: navMock,
  fetchMenuConfig: legacyMock,
}));

import { useNavigationShell } from "../hooks/useNavigationShell";
import { useAuthStore } from "../stores/authStore";
import { loadNavFixture } from "./navTestFixtures";

function httpError(status: number, code = "UNKNOWN", message = "err"): Error & {
  status: number;
  code: string;
} {
  return Object.assign(new Error(message), { status, code });
}

const LEGACY_CONFIG: MenuConfig = {
  version: "2026-09-01",
  sections: [
    {
      code: "section.aiAgent",
      labelKey: "menu.section.aiAgent",
      iconCode: "robot",
      sortOrder: 100,
      permissionCode: null,
      roles: [],
      path: null,
      children: [
        {
          code: "item.chat",
          labelKey: "menu.item.chat",
          iconCode: "message",
          sortOrder: 110,
          permissionCode: null,
          roles: [],
          path: "/chat",
        },
      ],
    },
  ],
};

function setUser(id: number | null): void {
  useAuthStore.setState({
    user: id === null ? null : ({ id, username: `u${id}` } as never),
  });
}

describe("useNavigationShell", () => {
  beforeEach(() => {
    navMock.mockReset();
    legacyMock.mockReset();
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    setUser(1);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("新接口 200 ⇒ centers 模式，透传 centers/utilities/warnings", async () => {
    const fixture = loadNavFixture("business");
    navMock.mockResolvedValue(fixture);

    const { result } = renderHook(() => useNavigationShell());

    await waitFor(() => expect(result.current.mode).toBe("centers"));
    expect(result.current.loading).toBe(false);
    expect(result.current.error).toBeNull();
    expect(result.current.navigation?.centers.map((c) => c.code)).toEqual([
      "center.data",
    ]);
    expect(result.current.navigation?.utilities.map((u) => u.code)).toEqual([
      "item.home",
    ]);
    expect(result.current.warnings).toEqual([]);
    expect(legacyMock).not.toHaveBeenCalled();
  });

  it("404 + NAV_CENTERS_DISABLED ⇒ 回退旧接口并进入 legacy，旧分组按 sortOrder 构建", async () => {
    navMock.mockRejectedValue(httpError(404, "NAV_CENTERS_DISABLED", "新导航未启用"));
    legacyMock.mockResolvedValue(LEGACY_CONFIG);

    const { result } = renderHook(() => useNavigationShell());

    await waitFor(() => expect(result.current.mode).toBe("legacy"));
    expect(result.current.loading).toBe(false);
    expect(result.current.error).toBeNull();
    expect(result.current.legacySections.map((s) => s.code)).toEqual([
      "section.aiAgent",
    ]);
    expect(result.current.legacyConfig).not.toBeNull();
    expect(legacyMock).toHaveBeenCalledTimes(1);
  });

  it("旧后端普通 404（无业务码）同样回退旧壳", async () => {
    navMock.mockRejectedValue(httpError(404, "UNKNOWN", "Not Found"));
    legacyMock.mockResolvedValue({ version: "0", sections: [] });

    const { result } = renderHook(() => useNavigationShell());
    await waitFor(() => expect(result.current.mode).toBe("legacy"));
    expect(result.current.legacySections).toEqual([]);
    expect(result.current.error).toBeNull();
    expect(legacyMock).toHaveBeenCalledTimes(1);
  });

  it("5xx 显式错误 + 重试：不调用旧接口；重试重新请求新接口并恢复", async () => {
    navMock.mockRejectedValueOnce(httpError(500, "NAV_INTERNAL_ERROR", "服务器错误"));
    const fixture = loadNavFixture("technical");
    navMock.mockResolvedValueOnce(fixture);

    const { result } = renderHook(() => useNavigationShell());

    await waitFor(() => expect(result.current.mode).toBe("error"));
    expect(result.current.error).toContain("服务器错误");
    expect(result.current.errorSource).toBe("centers");
    expect(legacyMock).not.toHaveBeenCalled();

    act(() => result.current.reload());
    await waitFor(() => expect(result.current.mode).toBe("centers"));
    expect(result.current.error).toBeNull();
    expect(navMock).toHaveBeenCalledTimes(2);
    expect(legacyMock).not.toHaveBeenCalled();
  });

  it("网络错误（无 status）同样显式错误，不静默回退", async () => {
    navMock.mockRejectedValue(new Error("Network Error"));

    const { result } = renderHook(() => useNavigationShell());
    await waitFor(() => expect(result.current.mode).toBe("error"));
    expect(result.current.error).toBe("Network Error");
    expect(legacyMock).not.toHaveBeenCalled();
  });

  it("401 ⇒ 进入错误态且不调用旧接口（登录失效由认证层处理）", async () => {
    navMock.mockRejectedValue(httpError(401, "UNAUTHORIZED", "登录已失效"));

    const { result } = renderHook(() => useNavigationShell());
    await waitFor(() => expect(result.current.mode).toBe("error"));
    expect(result.current.errorSource).toBe("centers");
    expect(legacyMock).not.toHaveBeenCalled();
  });

  it("404 回退后旧接口失败 ⇒ legacy 错误态（错误来源 legacy）", async () => {
    navMock.mockRejectedValue(httpError(404, "NAV_CENTERS_DISABLED"));
    legacyMock.mockRejectedValue(httpError(503, "DOWN", "旧菜单加载失败"));

    const { result } = renderHook(() => useNavigationShell());
    await waitFor(() => expect(result.current.mode).toBe("error"));
    expect(result.current.errorSource).toBe("legacy");
    expect(result.current.error).toContain("旧菜单加载失败");
  });

  it("合法空授权（200 + centers=[]/-utilities=[]）不是错误", async () => {
    navMock.mockResolvedValue(loadNavFixture("empty"));

    const { result } = renderHook(() => useNavigationShell());
    await waitFor(() => expect(result.current.mode).toBe("centers"));
    expect(result.current.error).toBeNull();
    expect(result.current.navigation?.centers).toEqual([]);
    expect(result.current.navigation?.utilities).toEqual([]);
  });

  it("响应带 warnings 时保留告警不报错", async () => {
    const fixture: NavigationConfig = {
      ...loadNavFixture("business"),
      warnings: [{ code: "item.bad", reason: "DUPLICATE_CODE" }],
    };
    navMock.mockResolvedValue(fixture);

    const { result } = renderHook(() => useNavigationShell());
    await waitFor(() => expect(result.current.mode).toBe("centers"));
    expect(result.current.warnings).toEqual([
      { code: "item.bad", reason: "DUPLICATE_CODE" },
    ]);
    expect(result.current.error).toBeNull();
  });

  it("换人立即清空旧导航、丢弃迟到旧响应，并重新请求", async () => {
    let resolveOld: (value: NavigationConfig) => void = () => undefined;
    let resolveNew: (value: NavigationConfig) => void = () => undefined;
    const oldPromise = new Promise<NavigationConfig>((resolve) => {
      resolveOld = resolve;
    });
    const newPromise = new Promise<NavigationConfig>((resolve) => {
      resolveNew = resolve;
    });
    navMock.mockReturnValueOnce(oldPromise).mockReturnValueOnce(newPromise);

    setUser(1);
    const { result } = renderHook(() => useNavigationShell());
    await waitFor(() => expect(navMock).toHaveBeenCalledTimes(1));

    act(() => setUser(2));
    // 刷新/换人后新响应未到：旧导航必须已清空且处于 loading。
    await waitFor(() => expect(result.current.navigation).toBeNull());
    expect(result.current.loading).toBe(true);
    expect(result.current.mode).toBe("loading");
    await waitFor(() => expect(navMock).toHaveBeenCalledTimes(2));

    const business = loadNavFixture("business");
    const technical = loadNavFixture("technical");
    await act(async () => {
      resolveOld(business);
      await oldPromise;
    });
    // 旧用户响应晚到必须被丢弃
    expect(result.current.navigation).toBeNull();
    expect(result.current.loading).toBe(true);

    await act(async () => {
      resolveNew(technical);
      await newPromise;
    });
    await waitFor(() => expect(result.current.mode).toBe("centers"));
    expect(result.current.navigation?.centers[0].code).toBe("center.data");
    expect(result.current.navigation?.centers[0].perspectives).toEqual([
      "technical",
    ]);
  });

  it("loading 初始态不携带任何菜单", () => {
    navMock.mockReturnValue(new Promise(() => undefined));
    const { result } = renderHook(() => useNavigationShell());
    expect(result.current.loading).toBe(true);
    expect(result.current.mode).toBe("loading");
    expect(result.current.navigation).toBeNull();
    expect(result.current.legacySections).toEqual([]);
  });
});
