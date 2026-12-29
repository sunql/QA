import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import AppLayout from "../components/common/AppLayout";
import ThemedRoot from "../components/common/ThemedRoot";
import { useRestoreUser } from "../hooks/useRestoreUser";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";

/**
 * DEV-19：后端断开后点真实的「重 试」按钮 ⇒ 导航与工作区恢复，
 * 但**用户身份没恢复**（头像「?」、用户名「—」、无「新建业务对象」入口）。
 *
 * 根因：身份恢复（GET /auth/me）只在 `useRestoreUser` 的依赖变化时跑一次；
 * 后端断开期间那次调用失败 ⇒ 依赖没变 ⇒ 永远不再试 ⇒ user 停在 null。
 * 而导航壳的「重 试」只重载导航/工作区，**不重试身份**。
 */

const ADMIN_USER: AuthMeRead = {
  id: 1,
  username: "admin",
  displayName: "管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};

const authApi = vi.hoisted(() => ({
  getMe: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
  changeOwnPassword: vi.fn(),
  getPasswordPolicy: vi.fn(),
}));
vi.mock("../api/auth", () => ({ authApi }));

vi.mock("../api/menuConfig", () => ({
  fetchMenuConfig: vi.fn().mockRejectedValue(
    Object.assign(new Error("Request failed with status code 500"), { status: 500 }),
  ),
  fetchNavigationConfig: vi.fn().mockRejectedValue(
    Object.assign(new Error("Request failed with status code 500"), { status: 500 }),
  ),
}));

vi.mock("../api/home", () => ({
  fetchHomeOverview: vi.fn().mockResolvedValue({}),
  fetchHomeCopilotCards: vi.fn().mockResolvedValue({}),
  fetchHomeFavorites: vi.fn().mockResolvedValue([]),
  saveHomeFavorites: vi.fn().mockResolvedValue([]),
}));

vi.mock("../api/messages", () => ({
  listMessages: vi.fn().mockResolvedValue([]),
  getUnreadCount: vi.fn().mockResolvedValue(0),
  markMessageRead: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("../api/branding", () => ({
  fetchBranding: vi.fn().mockResolvedValue({
    brandTitle: "Easy AI Plat",
    brandSubtitle: "",
    logoUrl: null,
    systemName: "Easy AI Plat",
  }),
}));

function TestApp() {
  // App.tsx 在路由树根部调用 useRestoreUser —— 身份恢复的挂载点在这里。
  useRestoreUser();
  return (
    <MemoryRouter initialEntries={["/models"]}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route path="/models" element={<div>模型页</div>} />
        </Route>
      </Routes>
    </MemoryRouter>
  );
}

function renderLayout() {
  return render(
    <ThemedRoot>
      <TestApp />
    </ThemedRoot>,
  );
}

/** antd 对两个汉字的按钮会插入间距（"重 试"）⇒ 匹配要容忍空格。 */
function retryButton(): HTMLElement {
  return screen.getByRole("button", { name: /重\s*试/ });
}

describe("导航失败重试 ⇒ 身份一并恢复（DEV-19）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({
      token: "t-1",
      user: null,
      mustChangePassword: false,
      rememberMe: false,
      identityRestoreNonce: 0,
    });
  });

  it("后端断开期间 /auth/me 失败 ⇒ 身份停在未恢复态（复现前提）", async () => {
    authApi.getMe.mockRejectedValue(new Error("network down"));

    renderLayout();

    await waitFor(() => {
      expect(authApi.getMe).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      expect(retryButton()).toBeInTheDocument();
    });
    expect(useAuthStore.getState().user).toBeNull();
  });

  it("点「重 试」⇒ 重新发起 /auth/me 并在成功后恢复身份", async () => {
    const user = userEvent.setup();
    authApi.getMe
      .mockRejectedValueOnce(new Error("network down"))
      .mockResolvedValue(ADMIN_USER);

    renderLayout();

    await waitFor(() => {
      expect(authApi.getMe).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      expect(retryButton()).toBeInTheDocument();
    });

    await user.click(retryButton());

    await waitFor(() => {
      expect(authApi.getMe).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(useAuthStore.getState().user).toEqual(ADMIN_USER);
    });
  });
});
