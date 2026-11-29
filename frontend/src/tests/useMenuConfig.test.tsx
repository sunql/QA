import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MenuConfig, MenuSection } from "../types/menuConfig";

const fetchMenuConfigMock = vi.hoisted(() => vi.fn());
vi.mock("../api/menuConfig", () => ({
  fetchMenuConfig: fetchMenuConfigMock,
}));

import { useMenuConfig } from "../hooks/useMenuConfig";
import { useAuthStore } from "../stores/authStore";

const configA: MenuConfig = {
  version: "a",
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

const configB: MenuConfig = {
  version: "b",
  sections: [
    {
      code: "section.analytics",
      labelKey: "menu.section.analytics",
      iconCode: "alert",
      sortOrder: 200,
      permissionCode: null,
      roles: [],
      path: null,
      children: [
        {
          code: "item.dataQuality",
          labelKey: "menu.item.dataQuality",
          iconCode: "alert",
          sortOrder: 210,
          permissionCode: null,
          roles: [],
          path: "/data-quality",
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

function sectionCodes(sections: MenuSection[]): string[] {
  return sections.map((section) => section.code);
}

describe("useMenuConfig", () => {
  beforeEach(() => {
    fetchMenuConfigMock.mockReset();
    // hook 对失败路径记录详细上下文（console.error）；测试里静音避免刷屏。
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    setUser(1);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("成功后 buildNavigation 产出排序/过滤后的分组", async () => {
    fetchMenuConfigMock.mockResolvedValue(configA);
    const { result } = renderHook(() => useMenuConfig());

    await waitFor(() => expect(result.current.config).not.toBeNull());
    expect(result.current.error).toBeNull();
    expect(result.current.loading).toBe(false);
    expect(sectionCodes(result.current.sections)).toEqual(["section.aiAgent"]);
  });

  it("接口失败 ⇒ error 明确暴露（空 sections 不算错误）", async () => {
    fetchMenuConfigMock.mockResolvedValueOnce({
      version: "0",
      sections: [],
    });
    const { result } = renderHook(() => useMenuConfig());

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.error).toBeNull();
    expect(result.current.config).not.toBeNull();
    expect(result.current.sections).toEqual([]);
  });

  it("请求失败 ⇒ error 为错误消息，且不渲染任何兜底菜单", async () => {
    fetchMenuConfigMock.mockRejectedValue(new Error("network error"));
    const { result } = renderHook(() => useMenuConfig());

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.error).toBe("network error");
    expect(result.current.config).toBeNull();
    expect(result.current.sections).toEqual([]);
  });

  it("切换用户 ⇒ 先清空旧菜单，再拉新用户菜单（竞态丢弃旧结果）", async () => {
    let resolveSecond: (value: MenuConfig) => void = () => undefined;
    const second = new Promise<MenuConfig>((resolve) => {
      resolveSecond = resolve;
    });
    fetchMenuConfigMock
      .mockResolvedValueOnce(configA)
      .mockReturnValueOnce(second);

    setUser(1);
    const { result } = renderHook(() => useMenuConfig());
    await waitFor(() => expect(result.current.config).not.toBeNull());
    expect(sectionCodes(result.current.sections)).toEqual(["section.aiAgent"]);

    act(() => setUser(2));

    await waitFor(() => expect(fetchMenuConfigMock).toHaveBeenCalledTimes(2));
    // 新请求未返回前，上一个用户的菜单必须已经清掉。
    await waitFor(() => expect(result.current.config).toBeNull());
    expect(result.current.sections).toEqual([]);

    await act(async () => {
      resolveSecond(configB);
      await second;
    });
    await waitFor(() =>
      expect(sectionCodes(result.current.sections)).toEqual([
        "section.analytics",
      ]),
    );
  });

  it("reload 重新请求（失败重试路径）", async () => {
    fetchMenuConfigMock.mockResolvedValue(configA);
    const { result } = renderHook(() => useMenuConfig());
    await waitFor(() => expect(result.current.config).not.toBeNull());

    act(() => result.current.reload());

    await waitFor(() => expect(fetchMenuConfigMock).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(result.current.config).not.toBeNull());
  });
});
