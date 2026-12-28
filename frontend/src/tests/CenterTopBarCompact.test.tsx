/** NAV-R04：七中心顶栏窄屏收口单元测试。
 *
 * 覆盖窄屏（<768px，与外壳 Drawer 形态同断点）顶栏行为（**结构层**）：
 * - 窄屏收口类名生效（顶栏 `topBarCompact` + 菜单按钮 `menuButtonCompact`）；
 * - 品牌缩为图标态（rail variant）；
 * - 低频工具（语言）收进「更多」下拉菜单且仍可切换语言；
 * - 右侧主题开关仍直接可见、可操作；
 * - 宽屏（UI-04 精简）：顶栏只保留通知与个人入口，语言与主题收进个人菜单；
 *   品牌可回授权首页时不渲染冗余「首页快捷」，无真实全局搜索不放搜索图标。
 *
 * 注：jsdom 无布局，**几何与命中层判定在 e2e 完成**
 * （`frontend/e2e/nav-centers-touch.spec.ts` 的 `expectMenuButtonHitSelf` /
 * `expectTopbarGroupsDoNotOverlap`）；本文件只判结构与交互，不重复几何断言。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import CenterTopBar from "../components/layout/CenterTopBar";
import ThemedRoot from "../components/common/ThemedRoot";
import { i18n } from "../i18n";
import { VIEWPORT_QUERIES } from "../hooks/useResponsiveLayout";
import { useThemeStore } from "../stores/themeStore";

import { originalMatchMedia, setViewport } from "./navShellHelpers";

vi.mock("../components/MessageBell", () => ({
  default: () => null,
}));

interface RenderTopBarOptions {
  brandTarget?: string | null;
  showHomeShortcut?: boolean;
  onHomeShortcut?: () => void;
}

function renderTopBar(options: RenderTopBarOptions = {}): void {
  const {
    brandTarget = "/home",
    showHomeShortcut = true,
    onHomeShortcut = () => undefined,
  } = options;
  render(
    <ThemedRoot>
      <MemoryRouter>
        <CenterTopBar
          brandTarget={brandTarget}
          onBrandClick={() => undefined}
          sidebarToggle={{ show: true, opened: false, mode: "drawer", onClick: () => undefined }}
          showHomeShortcut={showHomeShortcut}
          onHomeShortcut={onHomeShortcut}
        />
      </MemoryRouter>
    </ThemedRoot>,
  );
}

describe("CenterTopBar 窄屏收口", () => {
  beforeEach(() => {
    localStorage.clear();
    useThemeStore.setState({ isDark: false });
  });

  afterEach(async () => {
    // 语言切换是全局状态，用例结束后复原，避免污染其它断言；
    // 放在 act 内，避免 i18next 订阅触发未包裹的重渲染告警。
    await act(async () => {
      await i18n.changeLanguage("zh-CN");
    });
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: originalMatchMedia,
    });
  });

  it("窄屏：菜单按钮保留点击区、品牌缩为图标态、主题开关可见、语言收入更多菜单", async () => {
    setViewport(VIEWPORT_QUERIES.mobile);
    renderTopBar();

    const topbar = screen.getByTestId("center-topbar");
    expect(topbar.getAttribute("data-compact")).toBe("true");

    // 菜单按钮：仍在，且带窄屏收口类名（44×44 固定点击区）
    const menuButton = screen.getByRole("button", { name: "打开菜单" });
    expect(menuButton).toBeInTheDocument();
    expect(menuButton.className).toContain("menuButtonCompact");
    expect(topbar.className).toContain("topBarCompact");

    // 品牌缩为图标态
    expect(document.querySelector('[data-brand-variant="rail"]')).not.toBeNull();
    expect(document.querySelector('[data-brand-variant="expanded"]')).toBeNull();

    // 右侧主题开关仍直接可见
    expect(screen.getByRole("switch", { name: "切换暗色模式" })).toBeInTheDocument();

    // 语言选择器不在顶栏，收进「更多」菜单
    expect(document.querySelector(".ant-select")).toBeNull();
    const more = screen.getByTestId("topbar-overflow-trigger");
    expect(more).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(more);
    await waitFor(() => {
      expect(screen.getByText("中文")).toBeInTheDocument();
      expect(screen.getByText("EN")).toBeInTheDocument();
      expect(screen.getByText("首页快捷入口")).toBeInTheDocument();
    });
  });

  it("窄屏：更多菜单里的语言项可切换语言", async () => {
    setViewport(VIEWPORT_QUERIES.mobile);
    renderTopBar();

    const user = userEvent.setup();
    await user.click(screen.getByTestId("topbar-overflow-trigger"));
    await waitFor(() => expect(screen.getByText("EN")).toBeInTheDocument());
    await user.click(screen.getByText("EN"));
    await waitFor(() => {
      expect(i18n.language).toBe("en-US");
    });
  });

  it("窄屏：右侧主题开关仍可切换暗色模式", async () => {
    setViewport(VIEWPORT_QUERIES.mobile);
    renderTopBar();

    const user = userEvent.setup();
    const themeSwitch = screen.getByRole("switch", { name: "切换暗色模式" });
    await user.click(themeSwitch);
    expect(useThemeStore.getState().isDark).toBe(true);
  });

  it("宽屏：顶栏精简为通知与个人入口；语言/主题收入个人菜单；无冗余首页快捷与假搜索", async () => {
    setViewport(VIEWPORT_QUERIES.wide);
    renderTopBar();

    const topbar = screen.getByTestId("center-topbar");
    expect(topbar.getAttribute("data-compact")).toBe("false");
    expect(document.querySelector('[data-brand-variant="expanded"]')).not.toBeNull();

    // 宽屏顶栏不再直接堆叠语言选择器、主题开关与首页快捷。
    expect(document.querySelector(".ant-select")).toBeNull();
    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.queryByTestId("topbar-overflow-trigger")).toBeNull();
    expect(screen.queryByTestId("topbar-home-shortcut")).toBeNull();
    // 没有真实全局搜索时不放无效搜索入口。
    expect(within(topbar).queryByRole("searchbox")).toBeNull();
    expect(within(topbar).queryByRole("textbox")).toBeNull();

    // 个人菜单仍可切主题与语言。
    const user = userEvent.setup();
    await user.click(screen.getByTestId("user-menu-trigger"));
    await waitFor(() => {
      expect(screen.getByText("中文")).toBeInTheDocument();
      expect(screen.getByText("EN")).toBeInTheDocument();
      expect(screen.getByTestId("user-menu-theme-toggle")).toBeInTheDocument();
    });
    await user.click(screen.getByTestId("user-menu-theme-toggle"));
    expect(useThemeStore.getState().isDark).toBe(true);
    await user.click(screen.getByTestId("user-menu-trigger"));
    await waitFor(() => expect(screen.getByText("EN")).toBeInTheDocument());
    await user.click(screen.getByText("EN"));
    await waitFor(() => expect(i18n.language).toBe("en-US"));
  });

  it("宽屏：品牌不可回授权首页（brandTarget=null）时仍保留首页快捷入口", async () => {
    setViewport(VIEWPORT_QUERIES.wide);
    const onHomeShortcut = vi.fn();
    renderTopBar({ brandTarget: null, showHomeShortcut: true, onHomeShortcut });

    const shortcut = screen.getByTestId("topbar-home-shortcut");
    await userEvent.click(shortcut);
    expect(onHomeShortcut).toHaveBeenCalledTimes(1);
  });

  it("宽屏长语言（en-US）与暗色主题：个人菜单文案随语言切换", async () => {
    await act(async () => {
      await i18n.changeLanguage("en-US");
    });
    useThemeStore.setState({ isDark: true });
    setViewport(VIEWPORT_QUERIES.wide);
    renderTopBar();

    expect(screen.queryByRole("switch")).toBeNull();
    expect(document.querySelector(".ant-select")).toBeNull();
    const trigger = screen.getByTestId("user-menu-trigger");
    expect(trigger).toHaveAttribute("aria-label", "Account menu");
    await userEvent.click(trigger);
    await waitFor(() =>
      expect(screen.getByTestId("user-menu-theme-toggle")).toHaveTextContent(
        "Dark mode",
      ),
    );
    expect(screen.getByText("Language")).toBeInTheDocument();
  });
});
