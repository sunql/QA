/** ONT-07 · 多视图画布的**交互分支**补测。
 *
 * 既有 `ontologyCanvasTab.test.tsx` 覆盖的是「四视图取对应端点 / 影响预览 /
 * 草稿提交」。本文件补的是**控件回调**分支：
 * - 搜索框（onSearch ⇒ 关键字进查询）、维度下拉（onChange）、「仅看待维护」开关；
 * - 卡片视图里点标签、层级树里选节点、画布里点节点 ⇒ **同一把 objectKey**；
 * - 详情区「关闭」⇒ 取消选中；
 * - 属性表的名称列 / 引用类列渲染（空值 ⇒ 「—」）。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import CanvasTab from "../components/ontology/CanvasTab";
import type { AuthMeRead } from "../types/auth";
import { useAuthStore } from "../stores/authStore";
import * as canvasApi from "../api/ontologyCanvas";
import type { CanvasGraph, CanvasNodeDetail } from "../types/ontologyCanvas";

vi.mock("../api/ontologyCanvas", () => ({
  getCanvasGraph: vi.fn(),
  getCanvasList: vi.fn(),
  getCanvasCards: vi.fn(),
  getCanvasTree: vi.fn(),
  getCanvasClassDetail: vi.fn(),
  validateCanvasEdits: vi.fn(),
  submitCanvasDraft: vi.fn(),
}));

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

function graph(): CanvasGraph {
  return {
    dimension: "type",
    nodes: [
      {
        objectKey: "class:Supplier",
        kind: "CLASS",
        code: "Supplier",
        name: "供应商",
        sourceTable: "T_SUPPLIER",
        objectType: "Master",
        parentCode: null,
        propertyCount: 2,
        referenceCount: 0,
        relationCount: 1,
        missingFields: [],
        pendingMaintenance: false,
        canWrite: true,
      },
      {
        objectKey: "class:Order",
        kind: "CLASS",
        code: "Order",
        name: "订单",
        sourceTable: "T_ORDER",
        objectType: "Transaction",
        parentCode: null,
        propertyCount: 1,
        referenceCount: 1,
        relationCount: 0,
        missingFields: ["user"],
        pendingMaintenance: true,
        canWrite: true,
      },
    ],
    edges: [
      {
        objectKey: "relation:Supplier#SUPPLIES#Order",
        kind: "RELATION",
        sourceKey: "class:Supplier",
        targetKey: "class:Order",
        label: "SUPPLIES",
        relationType: "SUPPLIES",
      },
    ],
    groups: [
      { kind: "type", key: "Transaction", label: null, count: 1, nodeKeys: ["class:Order"] },
    ],
    nodeCount: 2,
    edgeCount: 1,
    totalNodeCount: 2,
    totalEdgeCount: 1,
  };
}

/** 属性表：有别名 / 无别名、引用类有值 / 无值 ⇒ 两列的两种渲染都要走到。 */
function detail(): CanvasNodeDetail {
  return {
    objectKey: "class:Supplier",
    code: "Supplier",
    alias: "供应商",
    sourceTable: "T_SUPPLIER",
    objectType: "Master",
    parentCode: null,
    baseDigest: "digest-1",
    properties: [
      {
        objectKey: "class:Supplier#code",
        code: "code",
        alias: "供应商编码",
        dataType: "string",
        isPrimaryKey: true,
        isForeignKey: false,
        sourceColumn: "CODE",
        refClassCode: "RefClass",
        description: null,
        baseDigest: null,
      },
      {
        objectKey: "class:Supplier#memo",
        code: "memo",
        alias: null,
        dataType: "text",
        isPrimaryKey: false,
        isForeignKey: false,
        sourceColumn: "MEMO",
        refClassCode: null,
        description: null,
        baseDigest: null,
      },
    ],
    joins: [],
    knowledge: [],
  };
}

function renderTab() {
  return render(
    <ConfigProvider locale={zhCN}>
      <CanvasTab />
    </ConfigProvider>,
  );
}

describe("CanvasTab · 交互分支", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(canvasApi.getCanvasGraph).mockResolvedValue(graph());
    vi.mocked(canvasApi.getCanvasCards).mockResolvedValue({
      dimension: "type",
      groups: [
        { kind: "type", key: "Transaction", label: null, count: 1, nodeKeys: ["class:Order"] },
      ],
      total: 2,
      pendingCount: 1,
    });
    vi.mocked(canvasApi.getCanvasTree).mockResolvedValue({
      roots: [
        {
          objectKey: "class:Supplier",
          code: "Supplier",
          name: "供应商",
          pendingMaintenance: false,
          children: [],
        },
      ],
      total: 2,
    });
    vi.mocked(canvasApi.getCanvasClassDetail).mockResolvedValue(detail());
    useAuthStore.setState({ user: ADMIN_USER });
  });

  it("搜索框回车 ⇒ 关键字进入图查询", async () => {
    renderTab();
    await waitFor(() => expect(canvasApi.getCanvasGraph).toHaveBeenCalled());

    const input = screen.getByPlaceholderText("搜索编码 / 名称");
    await userEvent.type(input, "Sup{enter}");

    await waitFor(() =>
      expect(canvasApi.getCanvasGraph).toHaveBeenLastCalledWith(
        expect.objectContaining({ query: "Sup" }),
      ),
    );
  });

  it("维度下拉切换 ⇒ 图查询按新维度重取", async () => {
    renderTab();
    await waitFor(() => expect(canvasApi.getCanvasGraph).toHaveBeenCalled());

    const selectors = document.querySelectorAll(".ant-select-selector");
    const dimensionSelector = selectors[0];
    expect(dimensionSelector).toBeTruthy();
    await userEvent.click(dimensionSelector as Element);
    await userEvent.click(await screen.findByTitle("按责任部门"));

    await waitFor(() =>
      expect(canvasApi.getCanvasGraph).toHaveBeenLastCalledWith(
        expect.objectContaining({ dimension: "department" }),
      ),
    );
  });

  it("「仅看待维护」开关 ⇒ 查询带上 onlyPending", async () => {
    renderTab();
    await waitFor(() => expect(canvasApi.getCanvasGraph).toHaveBeenCalled());

    await userEvent.click(screen.getByText("仅看待维护"));

    await waitFor(() =>
      expect(canvasApi.getCanvasGraph).toHaveBeenLastCalledWith(
        expect.objectContaining({ onlyPending: true }),
      ),
    );
  });

  it("卡片视图里点标签 ⇒ 按同一把 objectKey 读详情", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());

    await userEvent.click(screen.getByText("卡片"));
    await waitFor(() => expect(canvasApi.getCanvasCards).toHaveBeenCalled());
    await userEvent.click(await screen.findByText("Order"));

    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Order"),
    );
  });

  it("层级树里选节点 ⇒ 按同一把 objectKey 读详情", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());

    await userEvent.click(screen.getByText("层级树"));
    await waitFor(() => expect(canvasApi.getCanvasTree).toHaveBeenCalled());
    const title = await screen.findByTitle("Supplier");
    fireEvent.click(title);

    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );
  });

  it("画布视图里点节点 ⇒ 按同一把 objectKey 读详情", async () => {
    const { container } = renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());

    await userEvent.click(screen.getByText("画布"));
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    const node = container.querySelector("svg g");
    expect(node).toBeTruthy();
    fireEvent.click(node as Element);

    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );
  });

  it("详情区「关闭」⇒ 取消选中", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );

    await userEvent.click(screen.getByText(/关\s*闭/));

    await waitFor(() =>
      expect(screen.queryByText("对象详情：Supplier")).toBeNull(),
    );
  });

  it("属性表：名称列为空 ⇒ 「-」；引用类有值 ⇒ 渲染引用标签", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );

    expect(await screen.findByText("供应商编码")).toBeTruthy();
    expect(screen.getByText("RefClass")).toBeTruthy();
    // memo 行：别名为空 ⇒ 「-」；引用类为空 ⇒ 也是「-」
    const dashes = screen.getAllByText("-");
    expect(dashes.length).toBeGreaterThanOrEqual(2);
  });
});
