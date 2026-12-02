/**
 * DictionaryConfigPage tests（2026-12-02 字典配置页）。
 *
 * 覆盖：
 * - 渲染字典项表格（itemCode / itemName，CamelModel camelCase 字段）
 * - 表格接入通用分页模板（showTotal 「共 N 条」）
 * - 非 admin 只读：不渲染新增按钮
 * - 删除走确认（Popconfirm 确认后才调 deleteDictionaryItem）
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { ConfigProvider } from "antd";
import DictionaryConfigPage from "../pages/DictionaryConfigPage";
import {
  listDictionaryItems,
  createDictionaryItem,
  updateDictionaryItem,
  deleteDictionaryItem,
} from "../api/dictionaries";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";

vi.mock("../api/dictionaries", () => ({
  listDictionaryItems: vi.fn(),
  createDictionaryItem: vi.fn(),
  updateDictionaryItem: vi.fn(),
  deleteDictionaryItem: vi.fn(),
}));

const adminUser: AuthMeRead = {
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

const viewerUser: AuthMeRead = { ...adminUser, username: "viewer", roles: ["viewer"] };

const renderPage = () => render(<ConfigProvider><DictionaryConfigPage /></ConfigProvider>);

describe("字典配置页", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ token: "t", user: adminUser });
    vi.mocked(listDictionaryItems).mockResolvedValue([
      { id: 1, dictType: "DOCUMENT_TYPE", itemCode: "CONTRACT", itemName: "合同", sortOrder: 10, enabled: true, remark: null },
      { id: 2, dictType: "DOCUMENT_TYPE", itemCode: "OTHER", itemName: "其他", sortOrder: 20, enabled: true, remark: null },
    ]);
  });

  it("渲染字典项表格", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("CONTRACT")).toBeInTheDocument());
    expect(screen.getByText("合同")).toBeInTheDocument();
  });

  it("表格接入通用分页模板（有共 N 条）", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("CONTRACT")).toBeInTheDocument());
    expect(screen.getByText(/共 \d+ 条/)).toBeInTheDocument();
  });

  it("非 admin 不渲染新增按钮", async () => {
    useAuthStore.setState({ token: "t", user: viewerUser });
    renderPage();
    await waitFor(() => expect(screen.getByText("CONTRACT")).toBeInTheDocument());
    const buttons = screen
      .getAllByRole("button")
      .map((b) => (b.textContent || "").replace(/\s+/g, ""));
    expect(buttons).not.toContain("新增");
  });

  it("admin 删除走确认（Popconfirm 确认后才调 deleteDictionaryItem）", async () => {
    const { fireEvent } = await import("@testing-library/react");
    renderPage();
    await waitFor(() => expect(screen.getByText("CONTRACT")).toBeInTheDocument());
    const deleteButtons = screen.getAllByRole("button", { name: /删\s*除/ });
    fireEvent.click(deleteButtons[0] as HTMLElement);
    expect(deleteDictionaryItem).not.toHaveBeenCalled();
    const okBtn = await waitFor(() => {
      const el = document.querySelector(
        ".ant-popconfirm .ant-btn-primary",
      ) as HTMLButtonElement | null;
      if (!el) throw new Error("popconfirm not shown yet");
      return el;
    });
    fireEvent.click(okBtn);
    await waitFor(() => expect(deleteDictionaryItem).toHaveBeenCalledWith(1));
  });

  it("编辑弹窗回填（destroyOnHidden 下经 afterOpenChange 写值，不丢回填）", async () => {
    const { fireEvent } = await import("@testing-library/react");
    renderPage();
    await waitFor(() => expect(screen.getByText("CONTRACT")).toBeInTheDocument());
    const editButtons = screen.getAllByRole("button", { name: /编\s*辑/ });
    fireEvent.click(editButtons[0] as HTMLElement);
    // 预填在 afterOpenChange（弹窗动画结束）时写入 —— 异步，需 waitFor
    // （OntologyPage.test.tsx / DataQualityPage.test.tsx 同款等待方式）
    expect(await screen.findByDisplayValue("合同")).toBeInTheDocument();
  });

  it("编辑取消后再新增，表单不被上一条编辑值污染（pendingFormValues 清理）", async () => {
    const { fireEvent } = await import("@testing-library/react");
    renderPage();
    await waitFor(() => expect(screen.getByText("CONTRACT")).toBeInTheDocument());
    // 点编辑后立即取消：模拟开启动画完成前取消（afterOpenChange(true) 尚未消费 ref）。
    // Modal footer 按钮文案走 antd 内置 locale（测试 env 无 zhCN ⇒ "Cancel"/"OK"），
    // 与 Popconfirm 用例同款用 CSS 选择器定位。
    fireEvent.click(screen.getAllByRole("button", { name: /编\s*辑/ })[0] as HTMLElement);
    const cancelBtn = document.querySelector(
      ".ant-modal-footer .ant-btn:not(.ant-btn-primary)",
    ) as HTMLButtonElement | null;
    expect(cancelBtn).not.toBeNull();
    fireEvent.click(cancelBtn as HTMLButtonElement);
    // 等弹窗彻底关闭再开新建，避免撞上关闭动画中残留的表单节点
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: /新\s*增/ }));
    // 等新建表单挂载，再给 afterOpenChange 的（污染）写值留出时间窗
    const codeInput = (await screen.findByLabelText("编码")) as HTMLInputElement;
    await new Promise((resolve) => setTimeout(resolve, 300));
    expect(codeInput.value).toBe("");
    const nameInput = (await screen.findByLabelText("名称")) as HTMLInputElement;
    expect(nameInput.value).toBe("");
  });

  it("admin 新增提交：调 createDictionaryItem（终审 M1 缺口补测）", async () => {
    const { fireEvent } = await import("@testing-library/react");
    renderPage();
    await waitFor(() => expect(screen.getByText("CONTRACT")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /新\s*增/ }));
    const codeInput = (await screen.findByLabelText("编码")) as HTMLInputElement;
    fireEvent.change(codeInput, { target: { value: "NEW_TYPE" } });
    const nameInput = (await screen.findByLabelText("名称")) as HTMLInputElement;
    fireEvent.change(nameInput, { target: { value: "新类型" } });
    const okBtn = document.querySelector(
      ".ant-modal-footer .ant-btn-primary",
    ) as HTMLButtonElement | null;
    expect(okBtn).not.toBeNull();
    fireEvent.click(okBtn as HTMLButtonElement);
    await waitFor(() =>
      expect(createDictionaryItem).toHaveBeenCalledWith("DOCUMENT_TYPE", {
        itemCode: "NEW_TYPE",
        itemName: "新类型",
        sortOrder: 0,
        remark: null,
      }),
    );
    // 提交成功后刷新列表
    await waitFor(() => expect(listDictionaryItems).toHaveBeenCalledTimes(2));
  });

  it("admin 改名提交：调 updateDictionaryItem（code 不可改）", async () => {
    const { fireEvent } = await import("@testing-library/react");
    renderPage();
    await waitFor(() => expect(screen.getByText("CONTRACT")).toBeInTheDocument());
    fireEvent.click(screen.getAllByRole("button", { name: /编\s*辑/ })[0] as HTMLElement);
    const nameInput = (await screen.findByDisplayValue("合同")) as HTMLInputElement;
    fireEvent.change(nameInput, { target: { value: "合同改名" } });
    const okBtn = document.querySelector(
      ".ant-modal-footer .ant-btn-primary",
    ) as HTMLButtonElement | null;
    fireEvent.click(okBtn as HTMLButtonElement);
    await waitFor(() =>
      expect(updateDictionaryItem).toHaveBeenCalledWith(
        1,
        expect.objectContaining({ itemName: "合同改名" }),
      ),
    );
  });

  it("启停切换：配置页拿全量（includeDisabled），禁用后行仍在列表、可重新启用（终审 I1）", async () => {
    const { fireEvent } = await import("@testing-library/react");
    const fullList = [
      { id: 1, dictType: "DOCUMENT_TYPE", itemCode: "CONTRACT", itemName: "合同", sortOrder: 10, enabled: true, remark: null },
      { id: 2, dictType: "DOCUMENT_TYPE", itemCode: "OTHER", itemName: "其他", sortOrder: 20, enabled: true, remark: null },
      { id: 3, dictType: "DOCUMENT_TYPE", itemCode: "SOP", itemName: "标准作业", sortOrder: 30, enabled: false, remark: null },
    ];
    vi.mocked(listDictionaryItems).mockResolvedValue(fullList);
    renderPage();
    // 配置页请求全量（含禁用项）——否则禁用后无法再启用
    await waitFor(() =>
      expect(listDictionaryItems).toHaveBeenCalledWith("DOCUMENT_TYPE", {
        includeDisabled: true,
      }),
    );
    await waitFor(() => expect(screen.getByText("SOP")).toBeInTheDocument());
    const switches = screen.getAllByRole("switch");
    expect(switches).toHaveLength(3);
    expect(switches[2]).not.toBeChecked();
    // 点禁用行的开关重新启用 → updateDictionaryItem(3, { enabled: true })
    vi.mocked(listDictionaryItems).mockResolvedValue(
      fullList.map((r) => (r.id === 3 ? { ...r, enabled: true } : r)),
    );
    fireEvent.click(switches[2] as HTMLElement);
    await waitFor(() =>
      expect(updateDictionaryItem).toHaveBeenCalledWith(3, { enabled: true }),
    );
    // 刷新后行仍在列表里（enabled=true）——重查开关节点避免重渲染后引用过期
    await waitFor(() => {
      const sws = screen.getAllByRole("switch");
      expect(sws).toHaveLength(3);
      expect(sws[2]).toBeChecked();
    });
    expect(screen.getByText("SOP")).toBeInTheDocument();
  });
});
