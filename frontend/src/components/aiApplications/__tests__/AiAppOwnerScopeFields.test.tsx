/** APP-01 需求 1 ·「负责人 / 组织范围」维护位组件测试。
 *
 * 覆盖：候选项来自 users / organizations（**不是自由文本**）、选中即回调、
 * 清空即回调 null（显式清空 ⇒ 服务端按 model_fields_set 清空该字段）。
 */
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { i18n } from "../../../i18n";
import AiAppOwnerScopeFields from "../AiAppOwnerScopeFields";

vi.mock("../../../api/users", () => ({
  listUsers: vi.fn(async () => [
    {
      id: 2,
      username: "p108-proc",
      displayName: "采购A",
      email: null,
      enabled: true,
      roleIds: [],
      roleCodes: [],
      organizationIds: [],
      organizationCodes: [],
      createdTime: "2026-12-24",
      updatedTime: null,
    },
  ]),
}));

vi.mock("../../../api/organizations", () => ({
  listOrganizations: vi.fn(async () => [
    {
      id: 1,
      code: "PLANT",
      name: "工厂",
      parentId: null,
      description: null,
      sortOrder: 0,
      createdTime: "2026-12-24",
      updatedTime: null,
    },
  ]),
}));

function renderFields(
  onOwnerChange: (owner: string | null) => void,
  onOrganizationScopeChange: (scope: string | null) => void,
) {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <App>
          <AiAppOwnerScopeFields
            owner={null}
            organizationScope={null}
            onOwnerChange={onOwnerChange}
            onOrganizationScopeChange={onOrganizationScopeChange}
          />
        </App>
      </ConfigProvider>
    </I18nextProvider>,
  );
}

describe("AiAppOwnerScopeFields", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("渲染负责人 / 组织范围两个选择项（候选项来自清单）", async () => {
    renderFields(() => undefined, () => undefined);
    expect(screen.getByTestId("ai-designer-owner")).toBeInTheDocument();
    expect(screen.getByTestId("ai-designer-org-scope")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("combobox", { name: "负责人" }));
    expect(
      await screen.findByText("采购A · p108-proc", {
        selector: ".ant-select-item-option-content",
      }),
    ).toBeInTheDocument();
  });

  it("选中负责人即回调（取值 = 用户名）", async () => {
    const onOwnerChange = vi.fn();
    renderFields(onOwnerChange, () => undefined);

    await userEvent.click(screen.getByRole("combobox", { name: "负责人" }));
    const option = await screen.findByText("采购A · p108-proc", {
      selector: ".ant-select-item-option-content",
    });
    await userEvent.click(option);

    await waitFor(() => expect(onOwnerChange).toHaveBeenCalledWith("p108-proc"));
  });

  it("清空负责人即回调 null（显式清空，不是「没传」）", async () => {
    const onOwnerChange = vi.fn();
    function Stateful() {
      const [owner, setOwner] = useState<string | null>("p108-proc");
      return (
        <AiAppOwnerScopeFields
          owner={owner}
          organizationScope={null}
          onOwnerChange={(next) => {
            onOwnerChange(next);
            setOwner(next);
          }}
          onOrganizationScopeChange={() => undefined}
        />
      );
    }
    render(
      <I18nextProvider i18n={i18n}>
        <ConfigProvider locale={zhCN}>
          <App>
            <Stateful />
          </App>
        </ConfigProvider>
      </I18nextProvider>,
    );

    const clear = document.querySelector(
      ".ant-select-clear",
    ) as HTMLElement | null;
    expect(clear).not.toBeNull();
    await userEvent.click(clear as HTMLElement);

    await waitFor(() => expect(onOwnerChange).toHaveBeenCalledWith(null));
  });

  it("选中组织范围即回调（取值 = 组织编码）", async () => {
    const onOrganizationScopeChange = vi.fn();
    renderFields(() => undefined, onOrganizationScopeChange);

    await userEvent.click(screen.getByRole("combobox", { name: "组织范围" }));
    const option = await screen.findByText("工厂 · PLANT", {
      selector: ".ant-select-item-option-content",
    });
    await userEvent.click(option);

    await waitFor(() =>
      expect(onOrganizationScopeChange).toHaveBeenCalledWith("PLANT"),
    );
  });
});
