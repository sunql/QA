/** Object actions sandbox panel (ONT-05 · V1.4) frontend contract tests. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import i18n from "../i18n/i18n";
import {
  actionErrorStatus,
  getOntologyActionsView,
  isActionsNotEnabled,
} from "../api/ontologyActions";
import ObjectActionsPanel, {
  parseAndValidateRoles,
} from "../pages/object-workbench/ObjectActionsPanel";
import { useAuthStore } from "../stores/authStore";
import { EXTRA_WORKBENCH_SECTIONS } from "../pages/object-workbench/objectWorkbenchSections";

const VIEW = {
  capabilities: [
    {
      id: 1,
      kind: "RULE" as const,
      name: "POSITIVE_OPEN",
      version: 1,
      handlerRef: "rule_positive_open",
      paramsSchema: {},
      status: "ENABLED" as const,
      disabledReason: null,
      available: true,
      createdTime: "2026-12-20T00:00:00Z",
    },
    {
      id: 2,
      kind: "FUNCTION" as const,
      name: "AVAILABLE_QTY",
      version: 1,
      handlerRef: "fn_available_qty",
      paramsSchema: {},
      status: "ENABLED" as const,
      disabledReason: null,
      available: true,
      createdTime: "2026-12-20T00:00:00Z",
    },
    {
      id: 3,
      kind: "ACTION" as const,
      name: "SIM_REGISTER",
      version: 1,
      handlerRef: "action_sim_register",
      paramsSchema: { allowedFields: ["quantity", "unit"] },
      status: "ENABLED" as const,
      disabledReason: null,
      available: true,
      createdTime: "2026-12-20T00:00:00Z",
    },
    {
      id: 4,
      kind: "ACTION" as const,
      name: "SIM_REGISTER",
      version: 2,
      handlerRef: "action_sim_register",
      paramsSchema: { allowedFields: ["quantity", "unit"] },
      status: "DISABLED" as const,
      disabledReason: "规则维护中",
      available: false,
      createdTime: "2026-12-20T00:00:00Z",
    },
  ],
  bindings: [
    {
      id: 1,
      objectCode: "SIM_ITEM",
      kind: "RULE" as const,
      capabilityName: "POSITIVE_OPEN",
      capabilityId: 1,
      capabilityVersion: 1,
      capabilityStatus: "ENABLED" as const,
      allowedRoles: ["ONT05_OPERATOR"],
      enabled: true,
      effectiveAvailable: true,
      revision: 1,
      updatedTime: "2026-12-20T00:00:00Z",
    },
    {
      id: 2,
      objectCode: "SIM_ITEM",
      kind: "FUNCTION" as const,
      capabilityName: "AVAILABLE_QTY",
      capabilityId: 2,
      capabilityVersion: 1,
      capabilityStatus: "ENABLED" as const,
      allowedRoles: ["ONT05_OPERATOR"],
      enabled: true,
      effectiveAvailable: true,
      revision: 1,
      updatedTime: "2026-12-20T00:00:00Z",
    },
    {
      id: 3,
      objectCode: "SIM_ITEM",
      kind: "ACTION" as const,
      capabilityName: "SIM_REGISTER",
      capabilityId: 3,
      capabilityVersion: 1,
      capabilityStatus: "ENABLED" as const,
      allowedRoles: ["ONT05_OPERATOR"],
      enabled: true,
      effectiveAvailable: true,
      revision: 1,
      updatedTime: "2026-12-20T00:00:00Z",
    },
  ],
};

function renderPanel() {
  return render(
    <I18nextProvider i18n={i18n}>
      <ObjectActionsPanel code="SIM_ITEM" />
    </I18nextProvider>,
  );
}

/** 造一个登录用户（roles 决定能不能改绑定 —— 后端要求管理员）。 */
function signIn(roles: string[]): void {
  useAuthStore.setState({
    token: "tok",
    user: {
      id: 1,
      username: "tester",
      displayName: "Tester",
      email: null,
      enabled: true,
      mustChangePassword: false,
      roles,
      organizations: [],
      tenantId: "default",
      lastLoginAt: null,
    },
    mustChangePassword: false,
  });
}

beforeEach(async () => {
  vi.clearAllMocks();
  await i18n.changeLanguage("zh-CN");
  // 默认以管理员身份登录（绑定写面仅限管理员）
  signIn(["admin"]);
});

afterEach(() => {
  useAuthStore.setState({ token: null, user: null, mustChangePassword: false });
});

describe("ObjectActionsPanel (ONT-05 T03)", () => {
  it("renders rules/functions/actions with version, params source, roles, status and disabled reason", async () => {
    httpMock.get.mockResolvedValue({ data: VIEW });
    renderPanel();
    expect(await screen.findByText("POSITIVE_OPEN")).toBeInTheDocument();
    expect(await screen.findByText("SIM_REGISTER")).toBeInTheDocument();
    expect(httpMock.get).toHaveBeenCalledWith(
      "/ontology-actions/capabilities",
      { params: { objectCode: "SIM_ITEM" } },
    );
    expect(
      screen.getByRole("heading", { name: "规则" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "只读函数" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "受控动作" }),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText("action_sim_register (quantity, unit)").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("ONT05_OPERATOR").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("可用").length).toBeGreaterThanOrEqual(1);
  });

  it("excludes disabled capabilities from selectable registered options", async () => {
    httpMock.get.mockResolvedValue({ data: VIEW });
    renderPanel();
    const select = await screen.findByLabelText("已注册能力");
    const options = Array.from(select.querySelectorAll("option")).map(
      (option) => option.textContent,
    );
    expect(options).toContain("SIM_REGISTER@v1");
    expect(options).not.toContain("SIM_REGISTER@v2");
  });

  it("shows empty state when nothing is bound", async () => {
    httpMock.get.mockResolvedValue({ data: { capabilities: [], bindings: [] } });
    renderPanel();
    expect(await screen.findByText("暂无已绑定能力")).toBeInTheDocument();
  });

  it("shows timeout message and retry action", async () => {
    httpMock.get.mockRejectedValueOnce({ code: "ECONNABORTED" });
    renderPanel();
    expect(await screen.findByText("请求超时，请稍后重试")).toBeInTheDocument();
    httpMock.get.mockResolvedValueOnce({ data: VIEW });
    fireEvent.click(screen.getByRole("button", { name: /重\s*试/ }));
    expect(await screen.findByText("POSITIVE_OPEN")).toBeInTheDocument();
  });

  it("saves a binding with optimistic revision and reports success", async () => {
    httpMock.get.mockResolvedValue({ data: VIEW });
    httpMock.put.mockResolvedValue({ data: VIEW.bindings[2] });
    renderPanel();
    await screen.findByText("POSITIVE_OPEN");
    fireEvent.change(screen.getByLabelText("当前绑定修订号"), {
      target: { value: "2" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存绑定" }));
    await waitFor(() => {
      expect(httpMock.put).toHaveBeenCalledWith("/ontology-actions/bindings", {
        objectCode: "SIM_ITEM",
        kind: "ACTION",
        capabilityName: "SIM_REGISTER",
        capabilityVersion: 1,
        allowedRoles: ["ONT05_OPERATOR"],
        enabled: true,
        expectedRevision: 2,
      });
    });
    expect(await screen.findByText("绑定已保存")).toBeInTheDocument();
  });

  it("rejects script/url/dynamic import roles client-side without calling API", async () => {
    httpMock.get.mockResolvedValue({ data: VIEW });
    renderPanel();
    await screen.findByText("POSITIVE_OPEN");
    fireEvent.change(screen.getByLabelText("允许角色（逗号分隔）"), {
      target: { value: "<script>alert(1)</script>" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存绑定" }));
    expect(
      await screen.findByText("拒绝任意脚本、URL 或动态导入"),
    ).toBeInTheDocument();
    expect(httpMock.put).not.toHaveBeenCalled();
    expect(parseAndValidateRoles("__import__('os').system('id')").error).toBe(
      "forbidden",
    );
  });

  it("shows conflict / unauthorized messages from server", async () => {
    httpMock.get.mockResolvedValue({ data: VIEW });
    httpMock.put.mockRejectedValueOnce({ response: { status: 409 } });
    renderPanel();
    await screen.findByText("POSITIVE_OPEN");
    fireEvent.click(screen.getByRole("button", { name: "保存绑定" }));
    expect(
      await screen.findByText("绑定版本冲突，请刷新后重试"),
    ).toBeInTheDocument();

    httpMock.put.mockRejectedValueOnce({ response: { status: 403 } });
    fireEvent.click(screen.getByRole("button", { name: "保存绑定" }));
    expect(
      await screen.findByText("无权修改绑定（仅管理员）"),
    ).toBeInTheDocument();
  });

  it("renders English locale and keeps keyboard-focusable controls", async () => {
    await i18n.changeLanguage("en-US");
    httpMock.get.mockResolvedValue({ data: VIEW });
    renderPanel();
    expect(
      await screen.findByText("Rules / Functions / Actions (sandbox configuration)"),
    ).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save binding" });
    save.focus();
    expect(save).toHaveFocus();
    fireEvent.click(save);
    await waitFor(() => expect(httpMock.put).toHaveBeenCalled());
  });

  it("非管理员：保存按钮前置禁用并解释原因（不点才不会有 403）", async () => {
    signIn(["user"]);
    httpMock.get.mockResolvedValue({ data: VIEW });
    renderPanel();
    expect(await screen.findByText("POSITIVE_OPEN")).toBeInTheDocument();
    expect(screen.getByText("绑定修改仅限管理员")).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "保存绑定" });
    expect((save as HTMLButtonElement).disabled).toBe(true);
  });

  it("probe functions handle 404/status mapping and workbench section registration", async () => {
    expect(isActionsNotEnabled({ response: { status: 404 } })).toBe(true);
    expect(actionErrorStatus({ response: { status: 403 } })).toBe(403);
    httpMock.get.mockRejectedValueOnce({ response: { status: 404 } });
    await expect(getOntologyActionsView("SIM_ITEM")).rejects.toBeTruthy();
    const section = EXTRA_WORKBENCH_SECTIONS.find(
      (item) => item.key === "ontologyActions",
    );
    expect(section).toBeTruthy();
    httpMock.get.mockResolvedValueOnce({ data: VIEW });
    await expect(section!.isEnabled("SIM_ITEM")).resolves.toBe(true);
    httpMock.get.mockRejectedValueOnce({ response: { status: 404 } });
    await expect(section!.isEnabled("SIM_ITEM")).resolves.toBe(false);
  });
});
