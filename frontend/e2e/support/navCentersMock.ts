/**
 * NAV-08 浏览器用例共享脚手架（测试支撑，非 Playwright spec，不被 vitest 收集）。
 *
 * 读取 NAV-01 冻结 fixtures 与 menu-map（只读），提供登录态、浏览器层路由 mock
 * 与请求计数；`nav-centers.spec.ts` 的用例不直接写第二份菜单映射。
 */
import { expect, type Page, type Route } from "@playwright/test";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import type {
  NavCenter,
  NavGroup,
  NavPage,
  NavPerspective,
  NavigationConfig,
} from "../../src/types/menuConfig";
import { mockApi } from "./mockApi";
import { ok } from "./mockShared";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..", "..");

const AUTH_STORAGE_KEY = "qa-system-auth";
const FAKE_TOKEN = "fake-token-for-e2e-nav08";

function readJsonFile<T>(relativeToRepo: string): T {
  return JSON.parse(readFileSync(resolve(REPO_ROOT, relativeToRepo), "utf8")) as T;
}

// =============================================================================
// 数据来源：NAV-01 冻结 fixtures 与 menu-map（只读，不复制到仓库外）
// =============================================================================

export type FixtureName = "business" | "technical" | "procurement" | "empty";

export function loadFixture(name: FixtureName): NavigationConfig {
  return readJsonFile<NavigationConfig>(`docs/nav/fixtures/navigation.${name}.json`);
}

export interface MenuMapGroup {
  code: string;
  center: string;
  label: string;
  order: number;
  perspective: string | null;
}

interface MenuMapItem {
  code: string;
  path: string;
  targetCenter: string;
  groupCode: string;
  labelKey: string;
  order: number;
  placement: "global" | "workspace" | "utility";
  perspective: string | null;
  flag: string | null;
  hidden: boolean;
  canonical: boolean;
  presentationId: string;
  iconCode?: string | null;
}

interface MenuMapCenter {
  code: string;
  labelKey: string;
  shortLabelKey: string;
  iconCode: string;
  order: number;
  perspectives: string[];
  defaultPerspectivePolicy: string | null;
}

interface MenuMap {
  centers: MenuMapCenter[];
  groups: MenuMapGroup[];
  items: MenuMapItem[];
}

function toNavPage(item: MenuMapItem): NavPage {
  const perspective = (item.perspective ?? null) as NavPerspective | null;
  return {
    code: item.code,
    kind: "page",
    labelKey: item.labelKey,
    iconCode: item.iconCode ?? null,
    sortOrder: item.order,
    path: item.path,
    placement: item.placement,
    flag: item.flag,
    presentationId: item.presentationId,
    canonical: true,
    aliasOf: null,
    presentations: [
      {
        id: item.presentationId,
        perspective,
        canonical: true,
        labelKey: item.labelKey,
      },
    ],
  };
}

/** 由 NAV-01 menu-map.json 推导七中心可见树（排除隐藏/退役；仅 canonical 叶）。 */
export function buildSevenCentersNav(): NavigationConfig {
  const map = readJsonFile<MenuMap>("docs/nav/menu-map.json");
  const centers: NavCenter[] = [];
  const utilities: NavPage[] = [];

  for (const center of [...map.centers].sort((a, b) => a.order - b.order)) {
    const groups: NavGroup[] = [];
    for (const group of [...map.groups]
      .filter((g) => g.center === center.code)
      .sort((a, b) => a.order - b.order)) {
      const leaves = map.items
        .filter(
          (item) =>
            item.groupCode === group.code &&
            !item.hidden &&
            item.canonical &&
            item.placement !== "utility",
        )
        .sort((a, b) => a.order - b.order)
        .map(toNavPage);
      if (leaves.length === 0) continue;
      groups.push({
        code: group.code,
        kind: "group",
        labelKey: `nav.group.${group.code.replace(/^group\./, "")}`,
        sortOrder: group.order,
        perspectives: group.perspective
          ? [group.perspective as NavPerspective]
          : [],
        children: leaves,
      });
    }
    if (groups.length === 0) continue;
    const perspectives = center.perspectives as NavPerspective[];
    centers.push({
      code: center.code,
      kind: "center",
      labelKey: center.labelKey,
      shortLabelKey: center.shortLabelKey,
      iconCode: center.iconCode,
      sortOrder: center.order,
      perspectives,
      defaultPerspective:
        center.defaultPerspectivePolicy === "business-first"
          ? "business"
          : perspectives[0] ?? null,
      children: groups,
    });
  }

  for (const item of map.items
    .filter((i) => i.placement === "utility" && !i.hidden && i.canonical)
    .sort((a, b) => a.order - b.order)) {
    utilities.push(toNavPage(item));
  }

  return {
    version: "nav-v1",
    configVersion: "nav-config-v1",
    centers,
    utilities,
    warnings: [],
  };
}

/** 双视角（业务 + 技术）响应：合并 NAV-01 business/technical 冻结样本，同一资产授权。 */
export function buildDualPerspectiveNav(): NavigationConfig {
  const business = loadFixture("business");
  const technical = loadFixture("technical");
  const businessCenter = business.centers[0];
  const technicalCenter = technical.centers[0];
  return {
    version: "nav-v1",
    configVersion: "nav-config-v1",
    centers: [
      {
        ...businessCenter,
        perspectives: ["business", "technical"],
        defaultPerspective: "business",
        children: [...businessCenter.children, ...technicalCenter.children],
      },
    ],
    utilities: business.utilities,
    warnings: [],
  };
}

/** 旧两层菜单响应（ENABLE_NAV_CENTERS 关闭/404 回退旧壳时使用）。 */
export function legacySectionsResponse(): Record<string, unknown> {
  return {
    version: "2026-09-01",
    sections: [
      {
        code: "section.aiAgent",
        labelKey: "menu.section.aiAgent",
        iconCode: "robot",
        sortOrder: 10,
        permissionCode: null,
        roles: [],
        path: null,
        children: [
          {
            code: "item.chat",
            labelKey: "menu.item.chat",
            iconCode: "message",
            sortOrder: 10,
            permissionCode: null,
            roles: [],
            path: "/chat",
          },
          {
            code: "item.agents",
            labelKey: "menu.item.agents",
            iconCode: "team",
            sortOrder: 20,
            permissionCode: null,
            roles: [],
            path: "/agents",
          },
        ],
      },
      {
        code: "section.systemConfig",
        labelKey: "menu.section.systemConfig",
        iconCode: "setting",
        sortOrder: 20,
        permissionCode: null,
        roles: [],
        path: null,
        children: [
          {
            code: "item.adminUsers",
            labelKey: "menu.item.adminUsers",
            iconCode: "user",
            sortOrder: 10,
            permissionCode: null,
            roles: [],
            path: "/admin/users",
          },
        ],
      },
    ],
  };
}

// =============================================================================
// 测试脚手架：登录态 + 浏览器层路由 mock + 请求计数
// =============================================================================

export interface NavStep {
  /** 非空时模拟网络错误（route.abort）。 */
  abort?: boolean;
  status?: number;
  body?: unknown;
}

export interface BootstrapOptions {
  navSteps?: NavStep[];
  navHandler?: () => NavStep;
  legacy?: unknown;
  favorites?: string[];
  user?: { id: number; username: string; displayName: string; roles: string[] };
}

export interface BootstrapResult {
  navCalls: () => number;
  legacyCalls: () => number;
  favoritePuts: string[][];
}

export async function loginAsMock(page: Page, userId = 1): Promise<void> {
  const user = {
    id: userId,
    username: `nav08.user${userId}`,
    displayName: `NAV08 测试用户 ${userId}`,
    email: null,
    enabled: true,
    mustChangePassword: false,
    roles: ["admin"],
    organizations: ["dept-nav"],
    tenantId: "default",
    lastLoginAt: null,
  };
  await page.addInitScript(
    (data: { key: string; value: string; user: unknown }) => {
      window.localStorage.setItem(data.key, data.value);
      window.localStorage.setItem("nav08-user", JSON.stringify(data.user));
    },
    {
      key: AUTH_STORAGE_KEY,
      value: JSON.stringify({
        state: {
          token: FAKE_TOKEN,
          user,
          mustChangePassword: false,
          rememberMe: false,
        },
        version: 0,
      }),
      user,
    },
  );
}

export async function fulfillJson(route: Route, status: number, body: unknown): Promise<void> {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

export async function bootstrap(
  page: Page,
  options: BootstrapOptions = {},
): Promise<BootstrapResult> {
  const navSteps: NavStep[] = options.navSteps ?? [
    { status: 200, body: buildSevenCentersNav() },
  ];
  const legacy = options.legacy ?? legacySectionsResponse();
  const favorites = options.favorites ?? [];
  const user = options.user ?? {
    id: 1,
    username: "nav08.admin",
    displayName: "NAV08 测试管理员",
    email: null,
    enabled: true,
    mustChangePassword: false,
    roles: ["admin"],
    organizations: ["dept-nav"],
    tenantId: "default",
    lastLoginAt: null,
  };
  let navCalls = 0;
  let legacyCalls = 0;
  const favoritePuts: string[][] = [];

  await mockApi(page);
  await page.route("**/api/v1/auth/me", (route) =>
    fulfillJson(route, 200, ok(user)),
  );
  await page.route("**/api/v1/branding", (route) =>
    fulfillJson(route, 200, {
      brandTitle: "Easy AI Plat",
      brandName: "Easy AI Plat",
      brandNameEn: "Easy AI Plat",
      brandShortName: "Easy AI",
    }),
  );
  await page.route("**/api/v1/messages/unread-count", (route) =>
    fulfillJson(route, 200, ok(0)),
  );
  await page.route("**/api/v1/home/favorites", async (route) => {
    const request = route.request();
    if (request.method() === "PUT") {
      const body = (request.postDataJSON() ?? {}) as { codes?: string[] };
      const codes = Array.isArray(body.codes) ? body.codes : [];
      favoritePuts.push(codes);
      await fulfillJson(route, 200, { codes });
      return;
    }
    await fulfillJson(route, 200, { codes: favorites });
  });
  await page.route("**/api/v1/menu-config/navigation", async (route) => {
    navCalls += 1;
    const step = options.navHandler
      ? options.navHandler()
      : navSteps[Math.min(navCalls - 1, navSteps.length - 1)];
    if (step.abort) {
      await route.abort("failed");
      return;
    }
    await fulfillJson(route, step.status ?? 200, step.body);
  });
  await page.route("**/api/v1/menu-config", (route) => {
    legacyCalls += 1;
    return fulfillJson(route, 200, legacy);
  });

  return {
    navCalls: () => navCalls,
    legacyCalls: () => legacyCalls,
    favoritePuts,
  };
}

export function shellRoot(page: Page) {
  return page
    .locator("div[data-mode]")
    .filter({ has: page.getByTestId("center-topbar") });
}

export async function assertNoHorizontalOverflow(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(2);
}
