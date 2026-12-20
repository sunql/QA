import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import ClassCardGrid from "../components/ontology/ClassCardGrid";
import ClassTab from "../components/ontology/ClassTab";
import type { OntologyClass } from "../types/ontology";
import type { OntologyClassGrouping } from "../types/ontologyClassGrouping";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import * as api from "../api/ontology";

// =============================================================================
// D03 · V1.4 —— 本体卡片与生效绑定（前端组件级）
// =============================================================================
//
// ⚠️ **真浏览器未执行**（本环境无浏览器）⇒ 本文件是**组件级渲染**替代证据；
// 真实浏览器复跑命令见归档 `verification.md` §「未执行项」。
//
// 覆盖：
// - D03.01 同名不同人 / 部门下分组 / 类型缺失 / 责任字段缺失 / 仅待维护 / 去重数量；
// - D03.02 分组异常**不得回落到更宽列表**；
// - D03.04 组徽标 = 该组**总数**（分页总数），不是「当前已渲染几张」。

vi.mock("../api/ontology", () => ({
  listClasses: vi.fn(),
  listClassVersions: vi.fn(),
  createClass: vi.fn(),
  updateClass: vi.fn(),
  deleteClass: vi.fn(),
  restoreClass: vi.fn(),
  syncClassEmbedding: vi.fn(),
  syncMissingEmbeddings: vi.fn(),
  syncMissingGraph: vi.fn(),
  getClassGrouping: vi.fn(),
  listPropertiesByClass: vi.fn(),
  getClass: vi.fn(),
}));

vi.mock("../api/organizations", () => ({
  listOrganizations: vi.fn().mockResolvedValue([]),
}));
vi.mock("../api/users", () => ({ listUsers: vi.fn().mockResolvedValue([]) }));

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

const READONLY_USER: AuthMeRead = { ...ADMIN_USER, username: "viewer", roles: ["readonly"] };

function card(
  id: number,
  className: string,
  extra: Partial<OntologyClassGrouping["classes"][number]> = {},
): OntologyClassGrouping["classes"][number] {
  return {
    id,
    className,
    classAlias: null,
    sourceTable: null,
    description: null,
    objectType: "Transaction",
    responsibleDepartment: "purchase",
    responsibleDepartmentName: "采购部",
    responsibleUser: "zhangmin",
    responsibleUserName: "张敏",
    missingFields: [],
    ...extra,
  };
}

/** 同名不同人：两个用户的**显示名相同**、用户名不同。 */
const sameNameGrouping: OntologyClassGrouping = {
  dimension: "owner",
  total: 2,
  pendingCount: 0,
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
          kind: "user",
          key: "zhangmin2",
          label: "张敏",
          count: 1,
          classIds: [2],
        },
      ],
    },
  ],
  classes: [
    card(1, "采购订单", { responsibleUser: "zhangmin", responsibleUserName: "张敏" }),
    card(2, "采购订单行", { responsibleUser: "zhangmin2", responsibleUserName: "张敏" }),
  ],
};

function renderGrid(overrides: Partial<React.ComponentProps<typeof ClassCardGrid>> = {}) {
  const props = {
    grouping: sameNameGrouping,
    dimension: "owner" as const,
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

describe("D03.01 —— 卡片六种情形（组件级）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("同名不同人 ⇒ 两个责任人格（不合并）", () => {
    renderGrid();
    // 两个子组都渲染（标题文案相同，但各自一组）
    expect(screen.getByTestId("ontology-class-group-department:purchase")).toBeInTheDocument();
    const zhangmin = screen.getByTestId(
      "ontology-class-subgroup-department:purchase::user:zhangmin",
    );
    const zhangmin2 = screen.getByTestId(
      "ontology-class-subgroup-department:purchase::user:zhangmin2",
    );
    expect(zhangmin).toBeInTheDocument();
    expect(zhangmin2).toBeInTheDocument();
    expect(screen.getByTestId("ontology-class-card-1")).toBeInTheDocument();
    expect(screen.getByTestId("ontology-class-card-2")).toBeInTheDocument();
  });

  it("类型缺失 ⇒ 落入「待维护对象类型」组", () => {
    const grouping: OntologyClassGrouping = {
      dimension: "type",
      total: 1,
      pendingCount: 1,
      groups: [
        {
          kind: "pendingType",
          key: null,
          label: null,
          count: 1,
          classIds: [1],
          subgroups: [],
        },
      ],
      classes: [
        card(1, "供应商", {
          objectType: null,
          responsibleDepartment: null,
          responsibleDepartmentName: null,
          responsibleUser: null,
          responsibleUserName: null,
          missingFields: ["objectType", "department", "user"],
        }),
      ],
    };
    renderGrid({ grouping, dimension: "type" });
    expect(screen.getByTestId("ontology-class-group-pendingType:")).toBeInTheDocument();
    // 缺项逐项列出
    expect(screen.getByTestId("ontology-class-card-1")).toHaveTextContent("请维护对象类型");
    expect(screen.getByTestId("ontology-class-card-1")).toHaveTextContent("请维护责任部门");
    expect(screen.getByTestId("ontology-class-card-1")).toHaveTextContent("请维护责任人");
  });

  it("仅看待维护 ⇒ 过滤掉已维护的类", () => {
    const grouping: OntologyClassGrouping = {
      dimension: "type",
      total: 2,
      pendingCount: 1,
      groups: [
        {
          kind: "type",
          key: "Transaction",
          label: null,
          count: 1,
          classIds: [1],
          subgroups: [],
        },
        {
          kind: "pendingType",
          key: null,
          label: null,
          count: 1,
          classIds: [2],
          subgroups: [],
        },
      ],
      classes: [
        card(1, "采购订单"),
        card(2, "供应商", { missingFields: ["user"] }),
      ],
    };
    renderGrid({ grouping, dimension: "type", onlyPending: true });
    expect(screen.queryByTestId("ontology-class-card-1")).toBeNull();
    expect(screen.getByTestId("ontology-class-card-2")).toBeInTheDocument();
  });

  it("去重数量 ⇒ 待维护徽标显示**类数**（同一类缺多项只计一次）", () => {
    const grouping: OntologyClassGrouping = {
      dimension: "type",
      total: 1,
      pendingCount: 1, // 一个类缺 3 项 ⇒ 去重后仍是 1
      groups: [
        {
          kind: "pendingType",
          key: null,
          label: null,
          count: 1,
          classIds: [1],
          subgroups: [],
        },
      ],
      classes: [
        card(1, "供应商", {
          objectType: null,
          responsibleDepartment: null,
          responsibleDepartmentName: null,
          responsibleUser: null,
          responsibleUserName: null,
          missingFields: ["objectType", "department", "user"],
        }),
      ],
    };
    renderGrid({ grouping, dimension: "type" });
    expect(screen.getByTestId("ontology-class-pending-count")).toHaveTextContent("1");
  });
});

describe("D03.04 —— 组徽标 = 该组总数（分页总数）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("组内 15 张卡 ⇒ 徽标显示 15（不是当前渲染的 12）", () => {
    const classes = Array.from({ length: 15 }, (_v, i) =>
      card(i + 1, `类${i + 1}`),
    );
    const grouping: OntologyClassGrouping = {
      dimension: "type",
      total: 15,
      pendingCount: 0,
      groups: [
        {
          kind: "type",
          key: "Transaction",
          label: null,
          count: 15,
          classIds: classes.map((c) => c.id),
          subgroups: [],
        },
      ],
      classes,
    };
    renderGrid({ grouping, dimension: "type" });
    // ⚠️ 分页只控制「渲染多少张」，**不改变**「一共有多少张」
    expect(screen.getByTestId("ontology-class-group-count-type:Transaction")).toHaveTextContent(
      "15",
    );
    // 默认只渲染前 12 张 + 「显示更多」
    expect(screen.getByTestId("ontology-class-card-12")).toBeInTheDocument();
    expect(screen.queryByTestId("ontology-class-card-13")).toBeNull();
    expect(screen.getByTestId("ontology-class-load-more-type:Transaction")).toHaveTextContent("3");
  });
});

describe("D03.02 —— 分组异常不得回落到更宽列表", () => {
  const myClass: OntologyClass = {
    id: 1,
    className: "采购订单",
    classAlias: "PO",
    description: null,
    sourceTable: "T_PO",
    parentClassId: null,
    objectType: "Transaction",
    objectOwner: null,
    responsibleDepartment: null,
    responsibleUser: null,
    createdBy: null,
    createdTime: "2026-08-11T00:00:00Z",
    updatedTime: "2026-08-11T00:00:00Z",
    version: 1,
    validFrom: "2026-08-11T00:00:00Z",
    validTo: null,
  };

  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER } as never);
    vi.mocked(api.listClasses).mockResolvedValue([myClass]);
  });

  it("分组端点失败 ⇒ 卡片区显示空态，**不**渲染更宽的列表", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getClassGrouping).mockRejectedValue(new Error("分组接口 503"));
    render(
      <ConfigProvider locale={zhCN}>
        <ClassTab classes={[myClass]} refreshClasses={vi.fn()} />
      </ConfigProvider>,
    );
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await user.click(screen.getByText("卡片"));
    await waitFor(() => expect(api.getClassGrouping).toHaveBeenCalled());
    // 分组失败 ⇒ 卡片区不渲染任何类（**不**回落到列表的全量）
    expect(screen.queryByTestId("ontology-class-card-1")).toBeNull();
    // 也没有表格（列表视图没有自动切回）
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("非管理员：卡片可见（读开放）但**没有**「去维护」入口", async () => {
    const user = userEvent.setup();
    useAuthStore.setState({ user: READONLY_USER } as never);
    vi.mocked(api.getClassGrouping).mockResolvedValue({
      dimension: "type",
      total: 1,
      pendingCount: 1,
      groups: [
        {
          kind: "type",
          key: "Transaction",
          label: null,
          count: 1,
          classIds: [1],
          subgroups: [],
        },
      ],
      classes: [card(1, "采购订单", { missingFields: ["user"] })],
    });
    render(
      <ConfigProvider locale={zhCN}>
        <ClassTab classes={[myClass]} refreshClasses={vi.fn()} />
      </ConfigProvider>,
    );
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await user.click(screen.getByText("卡片"));
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-card-view")).toBeInTheDocument(),
    );
    // 读开放 ⇒ 类可见
    expect(screen.getByTestId("ontology-class-card-1")).toBeInTheDocument();
    // 写被拒 ⇒ 没有「去维护」入口
    expect(screen.queryByTestId("ontology-class-card-maintain-1")).toBeNull();
  });
});
