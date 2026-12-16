import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import ClassCardGrid from "../components/ontology/ClassCardGrid";
import type { OntologyClassGrouping } from "../types/ontologyClassGrouping";

// =============================================================================
// 本体类卡片视图（V1.2 计划 §3.1）—— 前端单测
// =============================================================================
//
// 覆盖：分组渲染 + 组计数 / 「仅看待维护」筛选 / 缺项提示 / 「去维护」回调

const grouping: OntologyClassGrouping = {
  dimension: "type",
  total: 3,
  pendingCount: 1,
  groups: [
    {
      kind: "type",
      key: "Transaction",
      label: null,
      count: 2,
      classIds: [1, 2],
      subgroups: [],
    },
    {
      kind: "pendingType",
      key: null,
      label: null,
      count: 1,
      classIds: [3],
      subgroups: [],
    },
  ],
  classes: [
    {
      id: 1,
      className: "采购订单",
      classAlias: null,
      sourceTable: "T_PO",
      description: null,
      objectType: "Transaction",
      responsibleDepartment: "purchase",
      responsibleDepartmentName: "采购部",
      responsibleUser: "zhangmin",
      responsibleUserName: "张敏",
      missingFields: [],
    },
    {
      id: 2,
      className: "采购订单行",
      classAlias: null,
      sourceTable: "T_PO",
      description: null,
      objectType: "Transaction",
      responsibleDepartment: "purchase",
      responsibleDepartmentName: "采购部",
      responsibleUser: null,
      responsibleUserName: null,
      missingFields: ["user"],
    },
    {
      id: 3,
      className: "供应商",
      classAlias: null,
      sourceTable: "T_SUP",
      description: null,
      objectType: null,
      responsibleDepartment: null,
      responsibleDepartmentName: null,
      responsibleUser: null,
      responsibleUserName: null,
      missingFields: ["objectType", "department", "user"],
    },
  ],
};

function renderGrid(overrides: Partial<React.ComponentProps<typeof ClassCardGrid>> = {}) {
  const props = {
    grouping,
    dimension: "type" as const,
    onDimensionChange: vi.fn(),
    onlyPending: false,
    onOnlyPendingChange: vi.fn(),
    canEdit: true,
    onMaintain: vi.fn(),
    ...overrides,
  };
  return {
    props,
    ...render(
      <ConfigProvider locale={zhCN}>
        <ClassCardGrid {...props} />
      </ConfigProvider>,
    ),
  };
}

describe("ClassCardGrid — 分组渲染", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("按类型分组渲染组标题与计数", () => {
    renderGrid();
    expect(screen.getByTestId("ontology-class-group-type:Transaction")).toBeInTheDocument();
    expect(screen.getByTestId("ontology-class-group-pendingType:")).toBeInTheDocument();
    // 组计数徽标
    expect(screen.getByTestId("ontology-class-group-count-type:Transaction")).toBeInTheDocument();
    // 三张卡片
    expect(screen.getByTestId("ontology-class-card-1")).toBeInTheDocument();
    expect(screen.getByTestId("ontology-class-card-3")).toBeInTheDocument();
  });

  it("显示待维护数与缺项提示", () => {
    renderGrid();
    expect(screen.getByTestId("ontology-class-pending-count")).toHaveTextContent("1");
    // 缺项提示逐项列出
    expect(screen.getByTestId("ontology-class-card-3")).toHaveTextContent("请维护对象类型");
    expect(screen.getByTestId("ontology-class-card-3")).toHaveTextContent("请维护责任部门");
    expect(screen.getByTestId("ontology-class-card-3")).toHaveTextContent("请维护责任人");
  });

  it("「去维护」回调带上首个缺项", () => {
    const { props } = renderGrid();
    fireEvent.click(screen.getByTestId("ontology-class-card-maintain-3"));
    expect(props.onMaintain).toHaveBeenCalledWith(
      expect.objectContaining({ id: 3 }),
      "objectType",
    );
  });

  it("无写权限时不显示「去维护」", () => {
    renderGrid({ canEdit: false });
    expect(screen.queryByTestId("ontology-class-card-maintain-3")).toBeNull();
  });

  it("「仅看待维护」过滤掉已维护的类", () => {
    renderGrid({ onlyPending: true });
    expect(screen.queryByTestId("ontology-class-card-1")).toBeNull();
    expect(screen.getByTestId("ontology-class-card-2")).toBeInTheDocument();
    expect(screen.getByTestId("ontology-class-card-3")).toBeInTheDocument();
  });

  it("维度切换回调透传", () => {
    const { props } = renderGrid();
    fireEvent.click(screen.getByText("按责任部门/人"));
    expect(props.onDimensionChange).toHaveBeenCalledWith("owner");
  });

  it("责任维度按部门内责任人二级分组", () => {
    const ownerGrouping: OntologyClassGrouping = {
      dimension: "owner",
      total: 2,
      pendingCount: 1,
      groups: [
        {
          kind: "department",
          key: "purchase",
          label: "采购部",
          count: 2,
          classIds: [1, 2],
          subgroups: [
            {
              kind: "user",
              key: "zhangmin",
              label: "张敏",
              count: 1,
              classIds: [1],
            },
            {
              kind: "pendingUser",
              key: null,
              label: null,
              count: 1,
              classIds: [2],
            },
          ],
        },
      ],
      classes: grouping.classes.slice(0, 2),
    };
    renderGrid({ grouping: ownerGrouping, dimension: "owner" });
    expect(screen.getByTestId("ontology-class-group-department:purchase")).toBeInTheDocument();
    expect(screen.getByText("张敏")).toBeInTheDocument();
    expect(screen.getByText("待维护责任人")).toBeInTheDocument();
  });

  it("沿用当前筛选条件（切换视图不丢筛选）", () => {
    renderGrid({ filters: { className: "采购订单行" } });
    // 只剩命中「采购订单行」的卡片
    expect(screen.queryByTestId("ontology-class-card-1")).toBeNull();
    expect(screen.getByTestId("ontology-class-card-2")).toBeInTheDocument();
    // 过滤后为空的组不渲染
    expect(screen.queryByTestId("ontology-class-group-pendingType:")).toBeNull();
  });

  it("组标题可展开 / 收起", () => {
    renderGrid();
    const toggle = screen.getByTestId("ontology-class-group-toggle-type:Transaction");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByTestId("ontology-class-card-1")).toBeNull();
  });

  it("组内卡片过多时按「显示更多」增量展开", () => {
    const manyCards = Array.from({ length: 15 }, (_, i) => ({
      id: 100 + i,
      className: `类${i}`,
      classAlias: null,
      sourceTable: null,
      description: null,
      objectType: "Transaction",
      responsibleDepartment: null,
      responsibleDepartmentName: null,
      responsibleUser: null,
      responsibleUserName: null,
      missingFields: [],
    }));
    const manyGrouping: OntologyClassGrouping = {
      dimension: "type",
      total: 15,
      pendingCount: 0,
      groups: [
        {
          kind: "type",
          key: "Transaction",
          label: null,
          count: 15,
          classIds: manyCards.map((c) => c.id),
          subgroups: [],
        },
      ],
      classes: manyCards,
    };
    renderGrid({ grouping: manyGrouping });
    // 默认只渲染前 12 张
    expect(screen.getByTestId("ontology-class-card-100")).toBeInTheDocument();
    expect(screen.queryByTestId("ontology-class-card-112")).toBeNull();
    // 「显示更多」按钮带剩余数
    const more = screen.getByTestId("ontology-class-load-more-type:Transaction");
    expect(more).toHaveTextContent("3");
    fireEvent.click(more);
    expect(screen.getByTestId("ontology-class-card-112")).toBeInTheDocument();
  });

  it("类型组标题用枚举中文名（与表单「对象类型」下拉一致）", () => {
    const typedGrouping: OntologyClassGrouping = {
      ...grouping,
      groups: [
        {
          kind: "type",
          key: "Master",
          label: null,
          count: 1,
          classIds: [1],
          subgroups: [],
        },
        ...grouping.groups.slice(1),
      ],
    };
    renderGrid({ grouping: typedGrouping });
    // 服务端只给 key（枚举值）⇒ 前端解析成中文名，不显示「未命名类型」
    expect(screen.getByText("主数据 Master")).toBeInTheDocument();
    expect(screen.queryByText("未命名类型")).toBeNull();
  });

  it("组顺序：已维护的组在上、待维护的组在下", () => {
    renderGrid();
    const view = screen.getByTestId("ontology-class-card-view");
    const typeGroup = screen.getByTestId("ontology-class-group-type:Transaction");
    const pendingGroup = screen.getByTestId("ontology-class-group-pendingType:");
    // DOM 顺序：type 组在前，pendingType 组在后
    expect(
      view.compareDocumentPosition(typeGroup) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    expect(
      view.compareDocumentPosition(pendingGroup) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    expect(
      typeGroup.compareDocumentPosition(pendingGroup) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });
});
