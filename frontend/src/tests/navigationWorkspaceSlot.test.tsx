/** NAV-09 · 默认 applicationWorkspace 插槽适配器测试。 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { DEFAULT_NAVIGATION_SLOTS } from "../navigation/navigationSlots";
import { useAuthStore } from "../stores/authStore";
import { useHomeFavoritesStore } from "../stores/homeFavoritesStore";
import { useLayoutStore } from "../stores/layoutStore";
import { useThemeStore } from "../stores/themeStore";
import { clearNavigationPreferences } from "../navigation/navigationPreferences";
import { resetUnsavedChangesGuard } from "../navigation/unsavedChangesGuard";
import { loadNavFixture } from "./navTestFixtures";
import {
  PageProbe,
  originalMatchMedia,
  railCenter,
  renderShell,
} from "./navShellHelpers";

const navMock = vi.hoisted(() => vi.fn());
const legacyMock = vi.hoisted(() => vi.fn());
vi.mock("../api/menuConfig", () => ({
  fetchNavigationConfig: navMock,
  fetchMenuConfig: legacyMock,
}));

const homeApi = vi.hoisted(() => ({
  fetchHomeFavorites: vi.fn().mockResolvedValue([]),
  saveHomeFavorites: vi.fn().mockImplementation(async (codes: string[]) => codes),
}));
vi.mock("../api/home", () => homeApi);
vi.mock("../components/MessageBell", () => ({ default: () => null }));

function procurementWithHome() {
  return {
    ...loadNavFixture("procurement"),
    utilities: [loadNavFixture("business").utilities[0]],
  };
}

describe("NAV-09 默认 applicationWorkspace 插槽", () => {
  beforeEach(() => {
    navMock.mockReset();
    legacyMock.mockReset();
    navMock.mockResolvedValue(procurementWithHome());
    legacyMock.mockResolvedValue({ version: "0", sections: [] });
    homeApi.fetchHomeFavorites.mockReset().mockResolvedValue([]);
    homeApi.saveHomeFavorites
      .mockReset()
      .mockImplementation(async (codes: string[]) => codes);
    localStorage.clear();
    resetUnsavedChangesGuard();
    useThemeStore.setState({ isDark: false });
    useLayoutStore.setState({ sidebarMode: "auto" });
    useAuthStore.setState({ token: "t", user: { id: 1, username: "u1" } as never });
    useHomeFavoritesStore.getState().reset();
  });

  afterEach(() => {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: originalMatchMedia,
    });
    clearNavigationPreferences();
    resetUnsavedChangesGuard();
    useHomeFavoritesStore.getState().reset();
  });

  it("DEFAULT_NAVIGATION_SLOTS 已登记 applicationWorkspace 适配器", () => {
    expect(typeof DEFAULT_NAVIGATION_SLOTS.applicationWorkspace).toBe("function");
  });

  it("按 NAV-06 契约顺序渲染有效采购工作区叶、当前路径高亮并可导航", async () => {
    const user = userEvent.setup();
    renderShell({
      path: "/procurement/chase",
      slots: DEFAULT_NAVIGATION_SLOTS,
    });
    await waitFor(() => expect(railCenter("center.app")).not.toBeNull());
    const slot = await screen.findByTestId("application-workspace-slot");
    const items = Array.from(
      slot.querySelectorAll<HTMLElement>("[data-nav-item]"),
    );
    expect(items.map((item) => item.dataset.navItem)).toEqual([
      "item.procurementCopilot",
      "item.procurementAgents",
      "item.procurementPendingDelivery",
      "item.procurementChase",
    ]);
    expect(
      within(slot).getByText("催货管理"),
    ).toBeInTheDocument();
    const chaseButton = slot.querySelector<HTMLElement>(
      '[data-nav-item="item.procurementChase"]',
    );
    expect(chaseButton).toHaveAttribute("aria-current", "page");

    await user.click(
      slot.querySelector<HTMLElement>('[data-nav-item="item.procurementCopilot"]')!,
    );
    await waitFor(() =>
      expect(screen.getByTestId("page-path").textContent).toBe(
        "/procurement/copilot",
      ),
    );
  });

  it("收藏使用共享 useHomeFavorites store 并全量保存", async () => {
    const user = userEvent.setup();
    renderShell({
      path: "/procurement/chase",
      slots: DEFAULT_NAVIGATION_SLOTS,
    });
    const slot = await screen.findByTestId("application-workspace-slot");
    const favorite = slot.querySelector<HTMLElement>(
      '[data-nav-favorite="item.procurementChase"]',
    );
    expect(favorite).not.toBeNull();
    expect(favorite).toHaveAttribute("aria-pressed", "false");
    await user.click(favorite!);
    await waitFor(() =>
      expect(homeApi.saveHomeFavorites).toHaveBeenCalledWith([
        "item.procurementChase",
      ]),
    );
    await waitFor(() =>
      expect(
        slot.querySelector('[data-nav-favorite="item.procurementChase"]'),
      ).toHaveAttribute("aria-pressed", "true"),
    );
  });

  it("自定义插槽仍可覆盖默认适配器", async () => {
    renderShell({
      path: "/procurement/chase",
      slots: {
        applicationWorkspace: () => (
          <div data-testid="custom-workspace-slot">自定义</div>
        ),
      },
    });
    await waitFor(() =>
      expect(screen.getByTestId("custom-workspace-slot")).toBeInTheDocument(),
    );
    expect(screen.queryByTestId("application-workspace-slot")).toBeNull();
    expect(screen.getByTestId("page-path")).toBeInTheDocument();
    expect(PageProbe).toBeDefined();
  });
});
