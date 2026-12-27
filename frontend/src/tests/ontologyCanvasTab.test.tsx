/** ONT-07 · 多视图画布（组件级）。
 *
 * ⚠️ **真浏览器未执行**（本环境无浏览器）⇒ 本文件是**组件级渲染**替代证据。
 *
 * 覆盖：
 * - 四个视图（列表 / 卡片 / 层级树 / 画布）**共用同一把 objectKey**；
 * - 选中对象 ⇒ 读详情 ⇒ 带上基线摘要；
 * - 影响预览（**零写入**）调用校验端点并回显受影响边数；
 * - 写操作走**草稿入口**（只落 INT-02 草稿），非 admin **不显示**提交按钮。
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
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
  getCanvasDraft: vi.fn(),
  validateCanvasEdits: vi.fn(),
  submitCanvasDraft: vi.fn(),
  canvasErrorCode: vi.fn(() => null),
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

const READONLY_USER: AuthMeRead = {
  ...ADMIN_USER,
  username: "viewer",
  roles: ["readonly"],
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
      {
        kind: "type",
        key: "Transaction",
        label: null,
        count: 1,
        nodeKeys: ["class:Order"],
      },
    ],
    nodeCount: 2,
    edgeCount: 1,
    totalNodeCount: 2,
    totalEdgeCount: 1,
  };
}

function detail(): CanvasNodeDetail {
  return {
    objectKey: "class:Supplier",
    code: "Supplier",
    alias: "供应商",
    sourceTable: "T_SUPPLIER",
    objectType: "Master",
    parentCode: null,
    baseDigest: "digest-1",
    properties: [],
    joins: [],
    knowledge: [],
  };
}

/** 打开「新的父类」下拉（antd Select 的点击热区在 .ant-select-selector）。 */
async function openParentSelect(): Promise<void> {
  const root = screen.getByTestId("canvas-parent-select");
  const selector = root.querySelector(".ant-select-selector");
  if (!selector) throw new Error("未找到父类下拉");
  await userEvent.click(selector);
}

function renderTab(): void {
  render(
    <ConfigProvider locale={zhCN}>
      <CanvasTab />
    </ConfigProvider>,
  );
}

describe("CanvasTab", () => {
  beforeEach(() => {
    vi.mocked(canvasApi.getCanvasGraph).mockResolvedValue(graph());
    vi.mocked(canvasApi.getCanvasCards).mockResolvedValue({
      dimension: "type",
      groups: [
        {
          kind: "type",
          key: "Transaction",
          label: null,
          count: 1,
          nodeKeys: ["class:Order"],
        },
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
    vi.mocked(canvasApi.validateCanvasEdits).mockResolvedValue({
      ok: true,
      issues: [],
      affectedClassCodes: ["Supplier", "Order"],
      affectedEdgeKeys: ["relation:Supplier#SUPPLIES#Order"],
    });
    vi.mocked(canvasApi.submitCanvasDraft).mockResolvedValue({
      draftKey: "dk-1",
      status: "DRAFT",
      baseReleaseId: null,
      createdBy: "admin",
      items: [],
    });
    vi.mocked(canvasApi.getCanvasDraft).mockResolvedValue({
      draftKey: "dk-1",
      status: "DRAFT",
      baseReleaseId: null,
      createdBy: "admin",
      items: [
        {
          id: 1,
          itemOrder: 1,
          kind: "SEMANTIC_RELATION",
          operation: "CREATE",
          targetId: null,
          payload: {
            sourceClassName: "Supplier",
            targetClassName: "Order",
            relationType: "SUPPLIES",
          },
          baseDigest: "digest",
          baseReleaseId: null,
          candidateDigest: null,
          status: "DRAFT",
          createdBy: "admin",
          reviewedBy: null,
          publishedAt: null,
        },
      ],
    });
    useAuthStore.setState({ user: ADMIN_USER });
    localStorage.clear();
  });

  it("列表视图渲染节点并按 objectKey 选中", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );
  });

  it("切到卡片 / 层级树 / 画布视图分别取对应端点", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());

    await userEvent.click(screen.getByText("卡片"));
    await waitFor(() => expect(canvasApi.getCanvasCards).toHaveBeenCalled());

    await userEvent.click(screen.getByText("层级树"));
    await waitFor(() => expect(canvasApi.getCanvasTree).toHaveBeenCalled());

    await userEvent.click(screen.getByText("画布"));
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
  });

  it("影响预览走校验端点（零写入）并回显受影响边数", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );

    await openParentSelect();
    await userEvent.click(await screen.findByTitle("Order"));
    await userEvent.click(screen.getByText("预览影响"));

    await waitFor(() =>
      expect(canvasApi.validateCanvasEdits).toHaveBeenCalledWith([
        expect.objectContaining({
          kind: "SET_PARENT",
          sourceCode: "Supplier",
          targetCode: "Order",
          baseDigest: "digest-1",
        }),
      ]),
    );
    expect(await screen.findByText("受影响边数: 1")).toBeTruthy();
  });

  it("非 admin 不显示草稿提交入口", async () => {
    useAuthStore.setState({ user: READONLY_USER });
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );
    expect(screen.queryByText("提交草稿")).toBeNull();
  });

  it("admin 提交草稿走草稿端点（生效版不变）", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );
    await openParentSelect();
    await userEvent.click(await screen.findByTitle("Order"));
    await userEvent.click(screen.getByText("提交草稿"));

    await waitFor(() =>
      expect(canvasApi.submitCanvasDraft).toHaveBeenCalledWith(
        expect.any(String),
        [expect.objectContaining({ kind: "SET_PARENT" })],
      ),
    );
    // 保存成功 ⇒ 显示「前往草稿管理」链接（使用真实返回的 draftKey）
    const link = await screen.findByTestId("ontology-canvas-open-draft-management");
    expect(link.getAttribute("href")).toBe("/ontology?tab=drafts&draftKey=dk-1");
  });
});

describe("CanvasTab · 关系草稿 / 撤销重做 / 重开", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(canvasApi.getCanvasGraph).mockResolvedValue(graph());
    vi.mocked(canvasApi.getCanvasClassDetail).mockResolvedValue(detail());
    vi.mocked(canvasApi.validateCanvasEdits).mockResolvedValue({
      ok: true,
      issues: [],
      affectedClassCodes: ["Supplier", "Order"],
      affectedEdgeKeys: [],
    });
    vi.mocked(canvasApi.submitCanvasDraft).mockResolvedValue({
      draftKey: "dk-rel",
      status: "DRAFT",
      baseReleaseId: null,
      createdBy: "admin",
      items: [],
    });
    vi.mocked(canvasApi.getCanvasDraft).mockResolvedValue({
      draftKey: "dk-rel",
      status: "DRAFT",
      baseReleaseId: null,
      createdBy: "admin",
      items: [
        {
          id: 1,
          itemOrder: 1,
          kind: "SEMANTIC_RELATION",
          operation: "CREATE",
          targetId: null,
          payload: {
            sourceClassName: "Supplier",
            targetClassName: "Order",
            relationType: "SUPPLIES",
          },
          baseDigest: "digest",
          baseReleaseId: null,
          candidateDigest: null,
          status: "DRAFT",
          createdBy: "admin",
          reviewedBy: null,
          publishedAt: null,
        },
      ],
    });
    useAuthStore.setState({ user: ADMIN_USER });
    localStorage.clear();
  });

  /** 依次选关系类型与目标类（antd Select）。 */
  async function pickRelation(testId: string, optionTitle: string): Promise<void> {
    const root = screen.getByTestId(testId);
    const selector = root.querySelector(".ant-select-selector");
    if (!selector) throw new Error(`未找到下拉 ${testId}`);
    await userEvent.click(selector);
    const options = await screen.findAllByTitle(optionTitle);
    await userEvent.click(options[options.length - 1]);
  }

  it("新增语义关系 → 加入待保存编辑 → 提交草稿并重开", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );

    await pickRelation("canvas-relation-type-select", "供货 SUPPLIES");
    await pickRelation("canvas-relation-target-select", "Order");
    await userEvent.click(screen.getByText("添加关系草稿"));

    expect(await screen.findByText(/CREATE_RELATION Supplier/)).toBeTruthy();

    await userEvent.click(screen.getByText("提交草稿"));
    await waitFor(() =>
      expect(canvasApi.submitCanvasDraft).toHaveBeenCalledWith(
        expect.any(String),
        [
          expect.objectContaining({
            kind: "CREATE_RELATION",
            sourceCode: "Supplier",
            targetCode: "Order",
            relationType: "SUPPLIES",
          }),
        ],
      ),
    );

    await waitFor(() => expect(screen.getByText("重新打开草稿")).toBeTruthy());
    await userEvent.click(screen.getByText("重新打开草稿"));
    await waitFor(() => expect(canvasApi.getCanvasDraft).toHaveBeenCalledWith("dk-rel"));
    expect(await screen.findByText("SEMANTIC_RELATION/CREATE")).toBeTruthy();
  });

  it("撤销 / 重做只作用于待保存编辑队列", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );

    await pickRelation("canvas-relation-type-select", "供货 SUPPLIES");
    await pickRelation("canvas-relation-target-select", "Order");
    await userEvent.click(screen.getByText("添加关系草稿"));
    expect(await screen.findByText("待保存编辑（1）")).toBeTruthy();

    await userEvent.click(screen.getByText(/^撤\s*销$/));
    expect(await screen.findByText("待保存编辑（0）")).toBeTruthy();

    await userEvent.click(screen.getByText(/^重\s*做$/));
    expect(await screen.findByText("待保存编辑（1）")).toBeTruthy();
    expect(canvasApi.submitCanvasDraft).not.toHaveBeenCalled();
  });

  it("父类编辑与关系队列一起提交；提交成功后表单复位（不重复提交）", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );
    await openParentSelect();
    await userEvent.click(await screen.findByTitle("Order"));
    await pickRelation("canvas-relation-type-select", "供货 SUPPLIES");
    await pickRelation("canvas-relation-target-select", "Order");
    await userEvent.click(screen.getByText("添加关系草稿"));
    await userEvent.click(screen.getByText("提交草稿"));

    await waitFor(() =>
      expect(canvasApi.submitCanvasDraft).toHaveBeenCalledWith(
        expect.any(String),
        [
          expect.objectContaining({ kind: "SET_PARENT", targetCode: "Order" }),
          expect.objectContaining({ kind: "CREATE_RELATION", targetCode: "Order" }),
        ],
      ),
    );
    // 提交成功后表单清空 ⇒ 没有新的可提交编辑（按钮禁用）。
    await waitFor(() =>
      expect(
        (screen.getByText("提交草稿").closest("button") as HTMLButtonElement)
          .disabled,
      ).toBe(true),
    );
  });

  it("提交被拒时把 details.issues 回显到影响预览", async () => {
    vi.mocked(canvasApi.canvasErrorCode).mockReturnValue("ONT07_EDIT_REJECTED");
    vi.mocked(canvasApi.submitCanvasDraft).mockRejectedValue(
      Object.assign(new Error("ONT07_EDIT_REJECTED:TARGET_NOT_FOUND"), {
        details: {
          code: "ONT07_EDIT_REJECTED",
          issues: [
            {
              code: "TARGET_NOT_FOUND",
              message: "语义关系 Supplier → Order（SUPPLIES）不存在",
              field: "relationType",
            },
          ],
        },
      }),
    );
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );

    await userEvent.click(await screen.findByText("撤销连线"));
    await userEvent.click(screen.getByText("提交草稿"));

    expect(await screen.findByText("TARGET_NOT_FOUND")).toBeTruthy();
    expect(
      screen.getByText(/语义关系 Supplier → Order（SUPPLIES）不存在/),
    ).toBeTruthy();
  });

  it("只读用户看不到任何写按钮（提交 / 添加关系 / 撤销重做）", async () => {
    useAuthStore.setState({ user: READONLY_USER });
    renderTab();
    await waitFor(() => expect(screen.getByText("Supplier")).toBeTruthy());
    await userEvent.click(screen.getByText("Supplier"));
    await waitFor(() =>
      expect(canvasApi.getCanvasClassDetail).toHaveBeenCalledWith("Supplier"),
    );

    expect(screen.queryByText("提交草稿")).toBeNull();
    expect(screen.queryByText("添加关系草稿")).toBeNull();
    expect(screen.queryByText(/^撤\s*销$/)).toBeNull();
    expect(screen.queryByText(/^重\s*做$/)).toBeNull();
    expect(screen.queryByText("撤销连线")).toBeNull();
  });
});
