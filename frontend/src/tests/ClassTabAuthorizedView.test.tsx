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
    vi.mocked(api.listPropertiesByClass).mockResolvedValue([
      {
        id: 1,
        classId: 1,
        propertyName: "supplier_code",
        propertyAlias: "供应商编码",
        dataType: "STRING",
        isPrimaryKey: true,
        isForeignKey: false,
        refClassId: null,
        sourceColumn: "BPSNUM_0",
        createdTime: null,
        updatedTime: null,
        allowedValues: null,
      } as never,
    ]);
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

  it("保存失败：弹窗保持打开，卡片仍是「待维护」", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updateClass).mockRejectedValue(new Error("网络错误"));
    renderTab({ authorizedOnly: true });
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await user.click(screen.getByText("卡片"));
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-card-view")).toBeInTheDocument(),
    );
    // 「去维护」打开编辑弹窗
    await user.click(screen.getByTestId("ontology-class-card-maintain-1"));
    await waitFor(() => expect(api.updateClass).not.toHaveBeenCalled());
    // ⚠️ jsdom 里 Modal 的 afterOpenChange 可能不触发 ⇒ 回填值没落到表单 ⇒
    // 必填项 className 为空 ⇒ 校验拦下提交。这里显式补填，聚焦「API 失败」分支。
    const nameInput = await screen.findByPlaceholderText("如 Customer / Order / Product");
    await user.clear(nameInput);
    await user.type(nameInput, "采购订单");
    const okBtn = await screen.findByRole("button", { name: /确\s*定/ });
    await user.click(okBtn);
    await waitFor(() => expect(api.updateClass).toHaveBeenCalled());
    // 保存失败 ⇒ 弹窗不关闭；卡片仍标待维护（分组计数不变）
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByTestId("ontology-class-card-pending-1")).toBeInTheDocument();
  });

  it("保存成功后：卡片不再显示「待维护」（分组被重新拉取）", async () => {
    const user = userEvent.setup();
    // 第一次（保存前）：有缺项；第二次（保存后）：已补齐
    const cleanGrouping: OntologyClassGrouping = {
      ...grouping,
      pendingCount: 0,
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
      classes: [{ ...grouping.classes[0], missingFields: [] }],
    };
    // 保存前返回「有缺项」的分组；保存后（updateClass 已被调用）返回「已补齐」
    vi.mocked(api.getClassGrouping).mockImplementation(async () =>
      vi.mocked(api.updateClass).mock.calls.length > 0 ? cleanGrouping : grouping,
    );
    vi.mocked(api.updateClass).mockResolvedValue(myClass);

    renderTab({ authorizedOnly: true });
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await user.click(screen.getByText("卡片"));
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-card-pending-1")).toBeInTheDocument(),
    );
    // 「去维护」→ 填责任部门/责任人 → 保存
    await user.click(screen.getByTestId("ontology-class-card-maintain-1"));
    const nameInput = await screen.findByPlaceholderText("如 Customer / Order / Product");
    await user.clear(nameInput);
    await user.type(nameInput, "采购订单");
    const deptSelect = await screen.findByTestId("ontology-class-form-department");
    await user.click(deptSelect);
    const okBtn = await screen.findByRole("button", { name: /确\s*定/ });
    await user.click(okBtn);
    await waitFor(() => expect(api.updateClass).toHaveBeenCalled());
    // 载荷必须带上责任部门/责任人（否则后端收不到 ⇒ 卡片一直待维护）
    const payload = vi.mocked(api.updateClass).mock.calls[0][1] as Record<string, unknown>;
    expect(payload).toHaveProperty("responsibleDepartment");
    expect(payload).toHaveProperty("responsibleUser");
    // 保存后分组重新拉取 ⇒ 「待维护」标记消失
    await waitFor(() =>
      expect(screen.queryByTestId("ontology-class-card-pending-1")).toBeNull(),
    );
  });

  it("「责任部门/人」= ACL 归属：只读不可编辑（与服务端派生一致）", async () => {
    const user = userEvent.setup();
    renderTab({ authorizedOnly: true });
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /编\s*辑/ }));
    const aclOwner = await screen.findByTestId("ontology-class-form-acl-owner");
    expect(aclOwner).toBeDisabled();
  });

  it("点卡片标题进入类详情（抽屉：类字段 + 属性清单）", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getClass).mockResolvedValue({
      ...myClass,
      className: "采购订单",
    });
    renderTab({ authorizedOnly: true });
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await user.click(screen.getByText("卡片"));
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-card-view")).toBeInTheDocument(),
    );
    await user.click(screen.getByTestId("ontology-class-card-open-1"));
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-detail-drawer")).toBeInTheDocument(),
    );
    // 属性清单来自属性 API（服务端做读侧 ACL 复核）
    expect(api.listPropertiesByClass).toHaveBeenCalledWith(1);
    expect(await screen.findByText("supplier_code")).toBeInTheDocument();
    expect(screen.getByText("主键")).toBeInTheDocument();
  });

  it("详情无权（403）时抽屉给出提示、不渲染数据", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getClass).mockRejectedValue({
      response: { status: 403 },
    });
    renderTab({ authorizedOnly: true });
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await user.click(screen.getByText("卡片"));
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-card-view")).toBeInTheDocument(),
    );
    await user.click(screen.getByTestId("ontology-class-card-open-1"));
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-detail-denied")).toBeInTheDocument(),
    );
  });
});
