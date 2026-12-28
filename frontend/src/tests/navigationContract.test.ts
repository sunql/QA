/** NAV-09 · 真实响应样本契约测试 + 经 httpClient 的 404/5xx 归一化契约。
 *
 * 直接读取 NAV-02 在真实测试库 + 完整 HTTP 链路生成的响应样本：
 * - `docs/nav/fixtures/nav02/navigation.business.v1.response.json`
 * - `docs/nav/fixtures/nav02/menu-config.legacy.v2.response.json`
 * 逐键断言前端适配器消费；404/5xx 使用 MSW 在 HTTP 层拦截真实 `httpClient`
 * （不手写 `{status}` 桩），验证 404 NAV_CENTERS_DISABLED 回退旧壳、5xx 显式错误不静默回退。
 */
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { renderHook, waitFor } from "@testing-library/react";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";

import { fetchNavigationConfig } from "../api/menuConfig";
import { useNavigationShell } from "../hooks/useNavigationShell";
import { buildNavigation } from "../navigation/navigationAdapter";
import {
  applicationLeavesForShell,
  collectAuthorizedCodes,
  collectUtilityPages,
  navPageToApplicationLeaf,
  toApplicationLeaves,
} from "../navigation/navigationLeaves";
import { menuItemsToLeaves } from "../components/applications/applicationDirectoryModel";
import { useAuthStore } from "../stores/authStore";
import type {
  MenuConfig,
  NavPage,
  NavigationConfig,
} from "../types/menuConfig";

const REPO_ROOT = resolve(__dirname, "..", "..", "..");
const NAV_FIXTURE_PATH = resolve(
  REPO_ROOT,
  "docs",
  "nav",
  "fixtures",
  "nav02",
  "navigation.business.v1.response.json",
);
const LEGACY_FIXTURE_PATH = resolve(
  REPO_ROOT,
  "docs",
  "nav",
  "fixtures",
  "nav02",
  "menu-config.legacy.v2.response.json",
);

function readFixture<T>(path: string): T {
  return JSON.parse(readFileSync(path, "utf8")) as T;
}

function allNavPages(navigation: NavigationConfig): NavPage[] {
  const pages: NavPage[] = [];
  for (const center of navigation.centers) {
    for (const child of center.children) {
      if (child.kind === "page") {
        pages.push(child);
        continue;
      }
      for (const page of child.children) pages.push(page);
    }
  }
  for (const page of navigation.utilities) pages.push(page);
  return pages;
}

function fieldSnapshot(page: NavPage): Record<string, unknown> {
  return {
    code: page.code,
    path: page.path,
    labelKey: page.labelKey,
    visible: true,
    placement: page.placement,
    flag: page.flag,
    sortOrder: page.sortOrder,
  };
}

describe("NAV-09 真实响应样本契约", () => {
  it("navigation.business.v1.response.json：每个导航叶逐键被适配器消费并按 code 去重", () => {
    const fixture = readFixture<NavigationConfig>(NAV_FIXTURE_PATH);
    expect(fixture.version).toBe("nav-v1");
    expect(fixture.configVersion).toBe("nav-config-v1");

    const pages = allNavPages(fixture);
    const uniqueCodes = new Set(pages.map((page) => page.code));
    const leaves = toApplicationLeaves(fixture);
    expect(leaves).toBeDefined();
    expect(leaves).toHaveLength(uniqueCodes.size);
    expect(leaves!.length).toBeGreaterThanOrEqual(6);

    const byCode = new Map(leaves!.map((leaf) => [leaf.code, leaf]));
    for (const page of pages) {
      expect(byCode.get(page.code), `缺叶 ${page.code}`).toEqual(
        fieldSnapshot(page),
      );
      expect(navPageToApplicationLeaf(page)).toEqual(fieldSnapshot(page));
    }
    // 具体字段抽查（真实样本值，防适配器改名/漏字段）
    expect(byCode.get("item.dataDomains")).toMatchObject({
      code: "item.dataDomains",
      path: "/data-domains",
      labelKey: "数据域",
      placement: "global",
      flag: null,
    });
    expect(byCode.get("item.home")).toMatchObject({
      code: "item.home",
      path: "/home",
      labelKey: "首页",
      placement: "utility",
    });

    expect([...collectAuthorizedCodes(fixture)].sort()).toEqual(
      [...uniqueCodes].sort(),
    );
    expect(collectUtilityPages(fixture).map((page) => page.code)).toEqual([
      "item.home",
    ]);
  });

  it("menu-config.legacy.v2.response.json：旧接口样本由旧适配器逐键消费且不混入新导航形态", () => {
    const fixture = readFixture<MenuConfig & { centers?: unknown }>(
      LEGACY_FIXTURE_PATH,
    );
    expect(fixture.version).toBe("2026-09-01");
    expect(fixture.centers).toBeUndefined();
    expect(Array.isArray(fixture.sections)).toBe(true);

    const sections = buildNavigation(fixture);
    expect(sections.map((section) => section.code)).toEqual(
      fixture.sections.map((section) => section.code),
    );
    const expectedLeaves = fixture.sections.flatMap((section) => section.children);
    const actualLeaves = sections.flatMap((section) => section.children);
    expect(actualLeaves).toHaveLength(expectedLeaves.length);
    for (const expected of expectedLeaves) {
      const actual = actualLeaves.find((leaf) => leaf.code === expected.code);
      expect(actual, `旧菜单缺叶 ${expected.code}`).toBeDefined();
      expect(actual).toMatchObject({
        code: expected.code,
        labelKey: expected.labelKey,
        path: expected.path,
        sortOrder: expected.sortOrder,
      });
    }

    const legacyLeafInputs = menuItemsToLeaves(actualLeaves);
    expect(legacyLeafInputs).toHaveLength(actualLeaves.length);
    for (const input of legacyLeafInputs) {
      expect(input).toMatchObject({ visible: true });
      expect(input.code).toBeTruthy();
    }

    // legacy 外壳上下文不产生新导航叶（必须回退旧 /menu-config）。
    expect(
      applicationLeavesForShell({ mode: "legacy", navigation: null }),
    ).toBeUndefined();
  });
});

describe("NAV-09 HTTP 契约（MSW 经真实 httpClient 归一化）", () => {
  const server = setupServer();
  const legacyResponse = readFixture<MenuConfig>(LEGACY_FIXTURE_PATH);
  let legacyCalls = 0;
  let errorSpy: ReturnType<typeof vi.spyOn>;

  beforeAll(() => {
    server.listen({ onUnhandledRequest: "error" });
  });

  afterAll(() => {
    server.close();
  });

  beforeEach(() => {
    legacyCalls = 0;
    errorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    useAuthStore.setState({
      token: "contract-token",
      user: { id: 1, username: "contract" } as never,
    });
  });

  afterEach(() => {
    server.resetHandlers();
    errorSpy.mockRestore();
  });

  it("404 NAV_CENTERS_DISABLED 经 httpClient 归一化后回退旧壳并消费 legacy 响应", async () => {
    server.use(
      http.get("*/api/v1/menu-config/navigation", () =>
        HttpResponse.json(
          {
            detail: {
              code: "NAV_CENTERS_DISABLED",
              message: "新导航未启用",
            },
          },
          { status: 404 },
        ),
      ),
      http.get("*/api/v1/menu-config", () => {
        legacyCalls += 1;
        return HttpResponse.json(legacyResponse);
      }),
    );

    let caught: unknown = null;
    try {
      await fetchNavigationConfig();
    } catch (error) {
      caught = error;
    }
    expect(caught).toMatchObject({
      status: 404,
      code: "NAV_CENTERS_DISABLED",
      message: "新导航未启用",
    });

    const { result } = renderHook(() => useNavigationShell());
    await waitFor(() => expect(result.current.mode).toBe("legacy"));
    expect(result.current.loading).toBe(false);
    expect(result.current.error).toBeNull();
    expect(result.current.navigation).toBeNull();
    expect(result.current.legacySections.map((section) => section.code)).toEqual(
      legacyResponse.sections.map((section) => section.code),
    );
    expect(legacyCalls).toBe(1);
  });

  it("5xx 经 httpClient 归一化后进入显式错误态，不静默回退旧壳也不请求旧接口", async () => {
    server.use(
      http.get("*/api/v1/menu-config/navigation", () =>
        HttpResponse.json(
          {
            detail: {
              code: "NAV_INTERNAL_ERROR",
              message: "内部错误，请稍后重试",
            },
          },
          { status: 500 },
        ),
      ),
      http.get("*/api/v1/menu-config", () => {
        legacyCalls += 1;
        return HttpResponse.json(legacyResponse);
      }),
    );

    let caught: unknown = null;
    try {
      await fetchNavigationConfig();
    } catch (error) {
      caught = error;
    }
    expect(caught).toMatchObject({
      status: 500,
      code: "NAV_INTERNAL_ERROR",
      message: "内部错误，请稍后重试",
    });

    const { result } = renderHook(() => useNavigationShell());
    await waitFor(() => expect(result.current.mode).toBe("error"));
    expect(result.current.loading).toBe(false);
    expect(result.current.errorSource).toBe("centers");
    expect(result.current.navigation).toBeNull();
    expect(result.current.error).toBe("内部错误，请稍后重试");
    expect(legacyCalls).toBe(0);
  });
});
