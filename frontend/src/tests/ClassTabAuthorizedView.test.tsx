import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import ClassTab from "../components/ontology/ClassTab";
import type { OntologyClass } from "../types/ontology";
import type { OntologyClassGrouping } from "../types/ontologyClassGrouping";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";
import * as api from "../api/ontology";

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
}));

vi.mock("../api/organizations", () => ({ listOrganizations: vi.fn() }));
vi.mock("../api/users", () => ({ listUsers: vi.fn() }));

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

const otherClass: OntologyClass = {
  ...myClass,
  id: 2,
  className: "别人的类",
  classAlias: null,
  sourceTable: "T_OTHER",
};

/** 服务端分组端点返回的是**授权范围**内的类（这里只有 myClass）。 */
const grouping: OntologyClassGrouping = {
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
  classes: [
    {
      id: 1,
      className: "采购订单",
      classAlias: "PO",
      sourceTable: "T_PO",
      description: null,
      objectType: "Transaction",
      responsibleDepartment: null,
      responsibleDepartmentName: null,
      responsibleUser: null,
      responsibleUserName: null,
      missingFields: ["department", "user"],
    },
  ],
};

function renderTab(props: { authorizedOnly?: boolean } = {}) {
  return render(
    <ConfigProvider locale={zhCN}>
      <ClassTab
        classes={[myClass, otherClass]}
        refreshClasses={vi.fn()}
        authorizedOnly={props.authorizedOnly}
      />
    </ConfigProvider>,
  );
}

describe("ClassTab —— 列表与卡片的可见集合一致（计划 §3.1）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER } as never);
    vi.mocked(api.listClasses).mockResolvedValue([myClass, otherClass]);
    vi.mocked(api.getClassGrouping).mockResolvedValue(grouping);
  });

  it("authorizedOnly：列表只显示授权范围内的类", async () => {
    renderTab({ authorizedOnly: true });
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    // 未授权的类不进列表（不泄露名称）
    expect(screen.queryByText("别人的类")).toBeNull();
  });

  it("未开启 authorizedOnly：列表保持原语义（全部类）", async () => {
    renderTab();
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    expect(screen.getByText("别人的类")).toBeInTheDocument();
  });

  it("切到卡片视图：可见类与列表一致（同一份授权集合）", async () => {
    const user = userEvent.setup();
    renderTab({ authorizedOnly: true });
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await user.click(screen.getByText("卡片"));
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-card-view")).toBeInTheDocument(),
    );
    expect(screen.getByTestId("ontology-class-card-1")).toBeInTheDocument();
    expect(screen.queryByTestId("ontology-class-card-2")).toBeNull();
  });
});
