/** UI-02 · 公共帮助组件（HelpDrawer）行为测试。
 *
 * 验收口径（UI-02 任务书 §3）：
 * - 触发按钮带可访问名称，默认关闭（不占首屏）；
 * - 按需打开 Drawer，沿用调用方原文；
 * - 支持键盘打开 / Esc 关闭，关闭后焦点返回触发按钮；
 * - 打开 / 关闭不重置调用方状态、不触发重复请求（内容不重复挂载）。
 */
import { useEffect, useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { enUS, i18n, zhCN } from "../i18n";
import HelpDrawer from "../components/common/HelpDrawer";

/** 抽屉关闭后内容仍挂载（保留状态、不重复请求），因此以 antd 的 open 类判断开合。 */
function leafKeys(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value as Record<string, unknown>).flatMap(([key, child]) =>
    leafKeys(child, prefix ? `${prefix}.${key}` : key),
  );
}

function isDrawerOpen(): boolean {
  return document.querySelector(".ant-drawer.ant-drawer-open") !== null;
}

function renderHelp(children: React.ReactNode) {
  return render(
    <ConfigProvider locale={zhCNLocale}>
      <I18nextProvider i18n={i18n}>
        <HelpDrawer
          title="业务对象 · 使用帮助"
          triggerTestId="ui02-help-trigger"
          drawerTestId="ui02-help-content"
          width={420}
        >
          {children}
        </HelpDrawer>
      </I18nextProvider>
    </ConfigProvider>,
  );
}

function StatefulChild({ onMount }: { onMount: () => void }) {
  const [value, setValue] = useState("");
  useEffect(() => {
    onMount();
  }, [onMount]);
  return (
    <label>
      备注
      <input
        aria-label="备注"
        value={value}
        onChange={(event) => setValue(event.target.value)}
      />
    </label>
  );
}

describe("UI-02 · HelpDrawer（公共帮助抽屉）", () => {
  it("默认关闭：触发按钮带可访问名称，帮助正文不在 DOM 中", () => {
    renderHelp(<div>帮助正文样本</div>);
    const trigger = screen.getByRole("button", { name: /使用帮助/ });
    expect(trigger).toBeInTheDocument();
    expect(trigger).toHaveAttribute("data-testid", "ui02-help-trigger");
    expect(screen.queryByText("帮助正文样本")).toBeNull();
  });

  it("点击触发按钮按需打开 Drawer，显示标题与原文", async () => {
    const user = userEvent.setup();
    renderHelp(<div>帮助正文样本</div>);
    await user.click(screen.getByRole("button", { name: /使用帮助/ }));
    expect(await screen.findByText("帮助正文样本")).toBeInTheDocument();
    const content = screen.getByTestId("ui02-help-content");
    expect(content).toHaveTextContent("帮助正文样本");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("业务对象 · 使用帮助")).toBeInTheDocument();
  });

  it("键盘可打开；Esc 关闭并把焦点还给触发按钮", async () => {
    const user = userEvent.setup();
    renderHelp(<div>帮助正文样本</div>);
    const trigger = screen.getByRole("button", { name: /使用帮助/ });
    trigger.focus();
    expect(trigger).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(await screen.findByText("帮助正文样本")).toBeInTheDocument();

    await user.keyboard("{Escape}");
    await waitFor(() => expect(isDrawerOpen()).toBe(false));
    expect(trigger).toHaveFocus();
  });

  it("打开 / 关闭不重置调用方状态、不重复挂载或重复请求", async () => {
    const user = userEvent.setup();
    const onMount = vi.fn();
    renderHelp(<StatefulChild onMount={onMount} />);
    await user.click(screen.getByRole("button", { name: /使用帮助/ }));
    const input = await screen.findByLabelText("备注");
    await user.type(input, "保留我");
    expect(onMount).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: /close|关闭/i }));
    await waitFor(() => expect(isDrawerOpen()).toBe(false));

    await user.click(screen.getByRole("button", { name: /使用帮助/ }));
    await waitFor(() => expect(isDrawerOpen()).toBe(true));
    const reopened = await screen.findByLabelText("备注");
    expect(reopened).toHaveValue("保留我");
    expect(onMount).toHaveBeenCalledTimes(1);
  });

  it("UI-02 文案键 zh-CN 与 en-US 完全同步", () => {
    expect(leafKeys(enUS.ui02).sort()).toEqual(leafKeys(zhCN.ui02).sort());
    expect(zhCN.ui02.help.open).toBe("使用帮助");
    expect(enUS.ui02.help.open).toBe("Help");
  });
});
