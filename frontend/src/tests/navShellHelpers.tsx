/** NAV-03 七中心外壳测试共享夹具与渲染辅助（测试专用，不进覆盖率分母）。 */
import { render, waitFor } from "@testing-library/react";
import { expect } from "vitest";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import type { ReactNode } from "react";

import AppLayout from "../components/common/AppLayout";
import DefaultLandingRedirect from "../components/common/DefaultLandingRedirect";
import ThemedRoot from "../components/common/ThemedRoot";
import { NavigationSlotsProvider } from "../navigation/navigationSlots";
import type { NavigationSlots } from "../navigation/navigationSlots";
import type { NavCenter, NavPage, NavigationConfig } from "../types/menuConfig";
import { loadNavFixture } from "./navTestFixtures";

export { loadNavFixture };

export function httpError(status: number, code: string, message: string): Error {
  return Object.assign(new Error(message), { status, code });
}

export function PageProbe(): JSX.Element {
  const location = useLocation();
  const navigate = useNavigate();
  return (
    <div>
      <div data-testid="page-path">{location.pathname + location.search}</div>
      <button type="button" data-testid="history-back" onClick={() => navigate(-1)}>
        back
      </button>
      <button type="button" data-testid="history-forward" onClick={() => navigate(1)}>
        forward
      </button>
      <button type="button" data-testid="go-root" onClick={() => navigate("/")}>
        root
      </button>
    </div>
  );
}

export type SlotOverrides = NavigationSlots;

export function renderShell(
  options:
    | string
    | { path?: string; slots?: SlotOverrides; extraRoutes?: ReactNode } = {},
) {
  const normalized = typeof options === "string" ? { path: options } : options;
  const { path = "/home", slots, extraRoutes } = normalized;
  return render(
    <ThemedRoot>
      <NavigationSlotsProvider slots={slots}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route index element={<DefaultLandingRedirect />} />
              {extraRoutes}
              <Route path="*" element={<PageProbe />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </NavigationSlotsProvider>
    </ThemedRoot>,
  );
}

export function railCenter(code: string): HTMLElement | null {
  return document.querySelector(`[data-rail-center="${code}"]`);
}

export function navGroup(code: string): HTMLElement | null {
  return document.querySelector(`[data-nav-group="${code}"]`);
}

export function navItem(code: string): HTMLElement | null {
  return document.querySelector(`[data-nav-item="${code}"]`);
}

export function setViewport(matchingQuery: string | null): void {
  const media = (query: string) => ({
    matches: matchingQuery !== null && query === matchingQuery,
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  });
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: media as unknown as typeof window.matchMedia,
  });
}

export const originalMatchMedia = window.matchMedia;

export function leaf(
  code: string,
  path: string,
  sortOrder: number,
  extra: Partial<NavPage> = {},
): NavPage {
  const presentationId = extra.presentationId ?? `${code}#global`;
  return {
    code,
    kind: "page",
    labelKey: code,
    iconCode: null,
    sortOrder,
    path,
    placement: "global",
    flag: null,
    presentationId,
    canonical: true,
    aliasOf: null,
    presentations: [
      {
        id: presentationId,
        perspective: null,
        canonical: true,
        labelKey: code,
      },
    ],
    ...extra,
  };
}

export function center(
  code: string,
  sortOrder: number,
  children: NavCenter["children"],
  extra: Partial<NavCenter> = {},
): NavCenter {
  return {
    code,
    kind: "center",
    labelKey: `nav.center.${code.replace("center.", "")}`,
    shortLabelKey: `nav.center.${code.replace("center.", "")}.short`,
    iconCode: "cluster",
    sortOrder,
    perspectives: [],
    defaultPerspective: null,
    children,
    ...extra,
  };
}

export function navConfig(centers: NavCenter[], utilities: NavPage[] = []): NavigationConfig {
  return {
    version: "nav-v1",
    configVersion: "nav-config-v1",
    centers,
    utilities,
    warnings: [],
  };
}

export const homeUtility = leaf("item.home", "/home", 10, { placement: "utility" });

export function sevenCentersNav(): NavigationConfig {
  const order: [string, string][] = [
    ["center.system", "系统管理"],
    ["center.qa", "智能问答"],
    ["center.app", "应用"],
    ["center.knowledge", "知识"],
    ["center.data", "数据"],
    ["center.ops", "运维"],
    ["center.security", "安全"],
  ];
  const sortOrders: Record<string, number> = {
    "center.qa": 10,
    "center.app": 20,
    "center.knowledge": 30,
    "center.data": 40,
    "center.ops": 50,
    "center.security": 60,
    "center.system": 70,
  };
  return navConfig(
    order.map(([code]) =>
      center(code, sortOrders[code], [
        leaf(`item.${code}Page`, `/${code.replace("center.", "")}`, 10),
      ]),
    ),
  );
}

export function dualPerspectiveNav(): NavigationConfig {
  return navConfig([
    center(
      "center.data",
      40,
      [
        {
          code: "group.data.business.architecture",
          kind: "group",
          labelKey: "nav.group.data.business.architecture",
          sortOrder: 10,
          perspectives: ["business"],
          children: [
            leaf("item.dataDomains", "/data-domains", 10, {
              labelKey: "数据域",
              presentationId: "item.dataDomains#business",
              presentations: [
                {
                  id: "item.dataDomains#business",
                  perspective: "business",
                  canonical: true,
                  labelKey: "数据域",
                },
              ],
            }),
            leaf("item.businessObjects", "/business-objects", 20, {
              labelKey: "业务对象",
              presentationId: "item.businessObjects#business",
              presentations: [
                {
                  id: "item.businessObjects#business",
                  perspective: "business",
                  canonical: true,
                  labelKey: "业务对象",
                },
              ],
            }),
          ],
        },
        {
          code: "group.data.tech.ingest",
          kind: "group",
          labelKey: "nav.group.data.tech.ingest",
          sortOrder: 60,
          perspectives: ["technical"],
          children: [
            leaf("item.localImport", "/local-import", 10, {
              labelKey: "menu.item.localImport",
              presentationId: "item.localImport#technical",
              presentations: [
                {
                  id: "item.localImport#technical",
                  perspective: "technical",
                  canonical: true,
                  labelKey: "menu.item.localImport",
                },
              ],
            }),
          ],
        },
      ],
      {
        perspectives: ["business", "technical"],
        defaultPerspective: "business",
      },
    ),
  ]);
}

export function mergeProcurementWithHome(): NavigationConfig {
  const fixture = loadNavFixture("procurement");
  return { ...fixture, utilities: [homeUtility] };
}

export async function waitForCenterData(): Promise<void> {
  await waitFor(() => expect(railCenter("center.data")).not.toBeNull());
}

