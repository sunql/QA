import { afterEach, describe, it, expect, beforeEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import UserMenu from "../components/common/UserMenu";
import { i18n } from "../i18n";
import { useAuthStore } from "../stores/authStore";
import { useThemeStore } from "../stores/themeStore";
import type { NavPage } from "../types/menuConfig";

function LocationProbe(): JSX.Element {
  const location = useLocation();
  return <span data-testid="user-menu-location">{location.pathname}</span>;
}

function utilityPage(
  code: string,
  labelKey: string,
  path: string,
  sortOrder = 10,
): NavPage {
  return {
    code,
    kind: "page",
    labelKey,
    iconCode: null,
    sortOrder,
    path,
    placement: "utility",
    flag: null,
    presentationId: `${code}#utility`,
    canonical: true,
    aliasOf: null,
    presentations: [],
  };
}

// react-i18next 全局 mock 在 setup.ts（vi.mock hoisted 会覆盖本地 mock，故不在此处重复）

describe("UserMenu", () => {
  beforeEach(() => {
    localStorage.clear();
    useThemeStore.setState({ isDark: false });
    useAuthStore.setState({ token: "t", user: { username: "alice", displayName: "Alice" } as any, mustChangePassword: false });
  });

  afterEach(async () => {
    await act(async () => {
      await i18n.changeLanguage("zh-CN");
    });
    useThemeStore.setState({ isDark: false });
  });

  it("mustChangePassword=true 时改密项有红点", async () => {
    useAuthStore.setState({ mustChangePassword: true });
    render(<MemoryRouter><UserMenu /></MemoryRouter>);
    await userEvent.click(screen.getByText("alice"));
    // setup.ts 修复后 useTranslation 走真实 i18next，返回中文
    expect(screen.getByText("修改密码")).toBeTruthy();
    // Badge.dot 渲染出 .ant-badge-dot
    expect(document.querySelector(".ant-badge-dot")).toBeTruthy();
  });

  it("无 mustChangePassword 时无红点", async () => {
    useAuthStore.setState({ mustChangePassword: false });
    render(<MemoryRouter><UserMenu /></MemoryRouter>);
    await userEvent.click(screen.getByText("alice"));
    expect(document.querySelector(".ant-badge-dot")).toBeNull();
  });

  it("消费 navigation.utilities：改密/个人信息去重，额外工具项可导航", async () => {
    useAuthStore.setState({ mustChangePassword: true });
    render(
      <MemoryRouter initialEntries={["/profile"]}>
        <UserMenu
          utilities={[
            utilityPage("item.home", "首页", "/home", 10),
            utilityPage("item.changePassword", "menu.item.changePassword", "/change-password", 20),
            utilityPage("item.exportCenter", "导出中心", "/export-center", 30),
          ]}
        />
        <LocationProbe />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByText("alice"));
    expect(screen.getAllByText("修改密码")).toHaveLength(1);
    expect(screen.queryByText("首页")).toBeNull();
    expect(screen.getByText("导出中心")).toBeTruthy();
    await userEvent.click(screen.getByText("导出中心"));
    expect(screen.getByTestId("user-menu-location").textContent).toBe(
      "/export-center",
    );
  });

  it("个人菜单提供主题与语言入口（UI-04）：切换生效且保留既有菜单项", async () => {
    render(
      <MemoryRouter>
        <UserMenu />
      </MemoryRouter>,
    );
    const trigger = screen.getByTestId("user-menu-trigger");
    expect(trigger.tagName).toBe("BUTTON");
    expect(trigger).toHaveAttribute("aria-haspopup");
    await userEvent.click(trigger);

    expect(await screen.findByTestId("user-menu-theme-toggle")).toBeTruthy();
    expect(screen.getByText("中文")).toBeTruthy();
    expect(screen.getByText("EN")).toBeTruthy();
    expect(screen.getByText("修改密码")).toBeTruthy();
    expect(screen.getByText("个人信息")).toBeTruthy();
    expect(screen.getByText("登出")).toBeTruthy();

    await userEvent.click(screen.getByTestId("user-menu-theme-toggle"));
    expect(useThemeStore.getState().isDark).toBe(true);

    await userEvent.click(trigger);
    await waitFor(() => expect(screen.getByText("EN")).toBeTruthy());
    await userEvent.click(screen.getByText("EN"));
    await waitFor(() => expect(i18n.language).toBe("en-US"));
  });

  it("无 utilities 时保持现有默认项与路径", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <UserMenu />
        <LocationProbe />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByText("alice"));
    expect(screen.getByText("修改密码")).toBeTruthy();
    await userEvent.click(screen.getByText("修改密码"));
    expect(screen.getByTestId("user-menu-location").textContent).toBe(
      "/change-password",
    );
  });
});
