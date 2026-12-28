import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { MenuGrantModal, isGrantSelectionDirty } from "../components/rbac/MenuGrantModal";
import type { MenuRow } from "../types/menuConfig";

const menuApi = vi.hoisted(() => ({
  listMenuRows: vi.fn(),
}));
vi.mock("../api/menuConfig", () => menuApi);

const ROWS: MenuRow[] = [
  {
    id: 1, code: "center.c1", path: null, parentId: null, parentCode: null,
    labelKey: "中心一", iconCode: null, sortOrder: 1, permissionCode: null,
    visible: true, hasChildren: true,
  },
  {
    id: 2, code: "item.p1", path: "/p1", parentId: 1, parentCode: "center.c1",
    labelKey: "页面一", iconCode: null, sortOrder: 10, permissionCode: null,
    visible: true, hasChildren: false,
  },
  {
    id: 3, code: "item.p2", path: "/p2", parentId: 1, parentCode: "center.c1",
    labelKey: "页面二", iconCode: null, sortOrder: 20, permissionCode: null,
    visible: true, hasChildren: false,
  },
  {
    id: 4, code: "item.hidden", path: "/hidden", parentId: 1, parentCode: "center.c1",
    labelKey: "隐藏页面", iconCode: null, sortOrder: 30, permissionCode: null,
    visible: false, hasChildren: false,
  },
];

function renderModal(props: Partial<Parameters<typeof MenuGrantModal>[0]> = {}) {
  const onCancel = vi.fn();
  const onSave = vi.fn();
  render(
    <ConfigProvider locale={zhCN}>
      <MenuGrantModal
        open
        title="菜单授权：测试角色"
        value={["item.p1"]}
        onSave={onSave}
        onCancel={onCancel}
        {...props}
      />
    </ConfigProvider>,
  );
  return { onCancel, onSave };
}

function checkboxOf(label: string): HTMLElement {
  const title = screen.getByText(label);
  const node = title.closest(".ant-tree-treenode");
  const checkbox = node?.querySelector(".ant-tree-checkbox") as HTMLElement | null;
  if (!checkbox) throw new Error(`checkbox not found for ${label}`);
  return checkbox;
}

describe("MenuGrantModal — UI-05 交互与语义不回归", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    menuApi.listMenuRows.mockResolvedValue(ROWS);
  });

  it("isGrantSelectionDirty 按集合比较勾选与初始可见授权", () => {
    expect(isGrantSelectionDirty(["item.p1"], null)).toBe(false);
    expect(isGrantSelectionDirty(["item.p1"], ["item.p1"])).toBe(false);
    expect(isGrantSelectionDirty(["item.p1"], ["item.p1", "item.p2"])).toBe(true);
    expect(isGrantSelectionDirty(["item.p1"], [])).toBe(true);
  });

  it("渲染半选/全选统计与隐藏授权保留提示", async () => {
    renderModal({ value: ["item.p1", "item.hidden"] });
    await waitFor(() => expect(screen.getByText("页面一")).toBeInTheDocument());
    expect(screen.getByText(/隐藏菜单项/)).toBeInTheDocument();
    expect(screen.getByText("已保留 1 项隐藏授权")).toBeInTheDocument();
    // 已选 1 项；中心与单个叶子均半选 ⇒ 半选 1
    expect(screen.getByText(/已选 1 项（父级全选 0 · 半选 1）/)).toBeInTheDocument();
    // 隐藏叶子不在可勾选树中
    expect(screen.queryByText("隐藏页面")).not.toBeInTheDocument();
  });

  it("有未保存勾选时取消需确认；继续编辑保留，放弃后才调用 onCancel", async () => {
    const { onCancel } = renderModal();
    await waitFor(() => expect(screen.getByText("页面一")).toBeInTheDocument());

    fireEvent.click(checkboxOf("页面二"));
    await waitFor(() => expect(screen.getByText(/已选 2 项/)).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /取\s?消/ }));
    expect(await screen.findByText("放弃未保存的授权变更？")).toBeInTheDocument();
    expect(onCancel).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "继续编辑" }));
    await waitFor(() => expect(screen.queryByText("放弃未保存的授权变更？")).not.toBeInTheDocument());
    expect(onCancel).not.toHaveBeenCalled();
    expect(screen.getByText("页面二")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /取\s?消/ }));
    fireEvent.click(await screen.findByRole("button", { name: "放弃变更" }));
    await waitFor(() => expect(onCancel).toHaveBeenCalledTimes(1));
  });

  it("未改动时取消直接关闭，不弹确认", async () => {
    const { onCancel } = renderModal();
    await waitFor(() => expect(screen.getByText("页面一")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /取\s?消/ }));
    await waitFor(() => expect(onCancel).toHaveBeenCalledTimes(1));
    expect(screen.queryByText("放弃未保存的授权变更？")).not.toBeInTheDocument();
  });

  it("保存时合并可见勾选与隐藏保留项，且不静默授权/撤权隐藏项", async () => {
    const { onSave } = renderModal({ value: ["item.p1", "item.hidden"] });
    await waitFor(() => expect(screen.getByText("页面一")).toBeInTheDocument());

    fireEvent.click(checkboxOf("页面二"));
    await waitFor(() => expect(screen.getByText(/已选 2 项/)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /保\s?存/ }));

    await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
    const saved = onSave.mock.calls[0][0] as string[];
    expect(saved).toContain("item.p1");
    expect(saved).toContain("item.p2");
    expect(saved).toContain("item.hidden");
  });

  it("readOnly 模式隐藏保存按钮且不可勾选", async () => {
    renderModal({ readOnly: true, onSave: undefined });
    await waitFor(() => expect(screen.getByText("页面一")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /保\s?存/ })).not.toBeInTheDocument();
    expect(document.querySelector(".ant-tree-checkbox-disabled")).toBeTruthy();
  });

  it("UI-05 源码守卫：弹窗宽度响应式、树区域内部滚动、文案走 token", async () => {
    const { readFileSync } = await import("node:fs");
    const { resolve } = await import("node:path");
    const src = readFileSync(resolve(__dirname, "../components/rbac/MenuGrantModal.tsx"), "utf8");
    expect(src).toContain('width="min(560px, calc(100vw - 32px))"');
    expect(src).toContain("overflow");
    expect(src).not.toContain('"#666"');
  });
});
