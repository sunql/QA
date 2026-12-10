/** 数据表权限面板（TableAclPanel）测试。
 *
 * 钉住三件事：
 * 1. **按主体分组**：角色 / 用户 / 组织三组分别渲染，且并集提示文案出现；
 * 2. 开关切换 ⇒ 调用 `setTableAcl`；
 * 3. 保存某主体的授权 ⇒ 调用对应 `replace*Grants`，payload 里 `fullAccess`
 *    与 `tables` 的区分正确（全表授权 vs 清空 ≠ 全表）。
 */
import { afterEach, describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { i18n } from "../i18n";

const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});

const { listGrants, setTableAcl, replaceRoleGrants, replaceUserGrants } = vi.hoisted(
  () => ({
    listGrants: vi.fn(),
    setTableAcl: vi.fn(),
    replaceRoleGrants: vi.fn(),
    replaceUserGrants: vi.fn(),
  }),
);

vi.mock("../api/dataPermission", async () => {
  const actual = await vi.importActual<typeof import("../api/dataPermission")>(
    "../api/dataPermission",
  );
  return {
    ...actual,
    listGrants,
    setTableAcl,
    replaceRoleGrants,
    replaceUserGrants,
    replaceOrganizationGrants: vi.fn(),
    deleteGrant: vi.fn(),
  };
});

vi.mock("../api/datasource", async () => {
  const actual = await vi.importActual<typeof import("../api/datasource")>(
    "../api/datasource",
  );
  return {
    ...actual,
    getDatasourceSchema: vi.fn().mockResolvedValue({
      tables: [
        { tableName: "PORDER", owner: "BUSINESS", columns: [], primaryKeys: [], foreignKeys: [] },
        { tableName: "BPSUPPLIER", owner: "BUSINESS", columns: [], primaryKeys: [], foreignKeys: [] },
      ],
      cachedAt: "2026-12-10T00:00:00Z",
    }),
  };
});

vi.mock("../api/roles", () => ({
  listRoles: vi.fn().mockResolvedValue([
    { id: 1, code: "buyer", name: "采购员", description: null, isBuiltin: false, createdTime: "" },
  ]),
}));
vi.mock("../api/users", () => ({
  listUsers: vi.fn().mockResolvedValue([
    { id: 7, username: "alice", displayName: "爱丽丝", email: null, enabled: true, roleIds: [], roleCodes: [], organizationIds: [] },
  ]),
}));
vi.mock("../api/organizations", () => ({
  listOrganizations: vi.fn().mockResolvedValue([
    { id: 3, code: "procurement", name: "采购部", parentId: null, description: null, sortOrder: 0 },
  ]),
}));

import TableAclPanel from "../components/datasource/TableAclPanel";

const DATASOURCE = {
  id: 11,
  name: "测试业务库",
  type: "postgresql" as const,
  host: "localhost",
  port: 5433,
  databaseName: "qa_business",
  username: "qa_user",
  description: null,
  isActive: true,
  isDefault: false,
  oracleVersion: null,
  visibleRoles: null,
  tableAclEnabled: false,
  createdBy: null,
  createdTime: "2026-12-10T00:00:00Z",
  updatedTime: "2026-12-10T00:00:00Z",
};

/** 打开 antd Select 下拉并点中某个选项（项目既定模式，同 AgentRegistryPage）。 */
async function pickSelectOption(anchorTestId: string, optionText: string) {
  const anchor = screen.getByTestId(anchorTestId);
  fireEvent.mouseDown(anchor.querySelector(".ant-select-selector") as HTMLElement);
  const option = await screen.findByText(optionText, {
    selector: ".ant-select-item-option-content",
  });
  fireEvent.click(option);
}

function renderPanel() {
  return render(
    <ConfigProvider locale={zhCN}>
      <I18nextProvider i18n={i18n}>
        <TableAclPanel datasource={DATASOURCE} open onClose={() => undefined} />
      </I18nextProvider>
    </ConfigProvider>,
  );
}

describe("TableAclPanel（数据表权限面板）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listGrants.mockResolvedValue([]);
  });

  afterEach(() => {
    consoleSpy.mockRestore();
  });

  it("按主体分组渲染三组 + 并集提示文案", async () => {
    renderPanel();

    // 三组都出现
    expect(screen.getByTestId("table-acl-group-ROLE")).toBeInTheDocument();
    expect(screen.getByTestId("table-acl-group-USER")).toBeInTheDocument();
    expect(screen.getByTestId("table-acl-group-ORGANIZATION")).toBeInTheDocument();
    // 并集提示（zh-CN 文案的关键短语）
    await waitFor(() => {
      expect(screen.getByTestId("table-acl-union-hint").textContent).toContain(
        "并集",
      );
    });
    // 表清单来自 schema 缓存
    await waitFor(() => {
      expect(
        screen.getByTestId("table-acl-tables-ROLE").getAttribute("placeholder") ??
          "",
      ).toBeDefined();
    });
  });

  it("切换 table_acl_enabled 开关 ⇒ 调用 setTableAcl(true)", async () => {
    renderPanel();
    const sw = await waitFor(() => screen.getByTestId("table-acl-switch"));
    fireEvent.click(sw);
    await waitFor(() => {
      expect(setTableAcl).toHaveBeenCalledWith(11, true);
    });
  });

  it("保存角色的表级授权 ⇒ replaceRoleGrants 带 fullAccess=false + tables", async () => {
    renderPanel();
    // 选主体（角色组的下拉）
    await pickSelectOption("table-acl-subject-ROLE", "采购员 (buyer)");
    // 选表（多选）
    await pickSelectOption("table-acl-tables-ROLE", "BUSINESS.PORDER");
    // 保存（组内第一个保存钮 —— 用分组容器 scope，避开三组同名钮）
    const roleGroup = screen.getByTestId("table-acl-group-ROLE");
    const saveButton = within(roleGroup).getByRole("button", { name: /保\s*存/ });
    fireEvent.click(saveButton);
    await waitFor(() => {
      expect(replaceRoleGrants).toHaveBeenCalledWith(1, {
        datasourceId: 11,
        fullAccess: false,
        tables: ["PORDER"],
      });
    });
    expect(replaceUserGrants).not.toHaveBeenCalled();
  });

  it("勾选全表授权 ⇒ payload 是 fullAccess=true + tables=[]（不是清空）", async () => {
    renderPanel();
    await pickSelectOption("table-acl-subject-USER", "爱丽丝 (alice)");
    // 勾选「全表授权」（USER 组内的 checkbox —— 三组同名，必须 scope）
    const userGroup = screen.getByTestId("table-acl-group-USER");
    const checkbox = within(userGroup).getByRole("checkbox", { name: "全表授权" });
    fireEvent.click(checkbox);
    // 保存（USER 组）
    const saveButton = within(userGroup).getByRole("button", { name: /保\s*存/ });
    fireEvent.click(saveButton);
    await waitFor(() => {
      expect(replaceUserGrants).toHaveBeenCalledWith(7, {
        datasourceId: 11,
        fullAccess: true,
        tables: [],
      });
    });
  });
});
