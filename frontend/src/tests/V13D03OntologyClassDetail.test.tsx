/**
 * D03 · ONT-02 类详情与工作台回归 —— 前端专项（V1.3 任务书 D03.02 / D03.04）。
 *
 * 覆盖：
 * - D03.02：卡片标题**键盘**可打开详情；属性**主键/外键**标记正确；
 *   **非法链接**（不存在的 classId）与**断网**不得退化成永久 loading；
 *   **分组失败**不得显示未核权记录；**刷新**要重拉卡片数据。
 * - D03.04：**浏览器返回 / URL 去掉 classId ⇒ 抽屉必须关闭**（无陈旧 classId）；
 *   关闭抽屉要回抛 ``onDetailChange(null)``；深链直达时责任信息显示**名称**。
 *
 * ⚠️ 本文件不复制 #219 的抽屉实现，只锁**行为**（打开/关闭/失败/一致）。
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { useState } from "react";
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

const purchaseOrder: OntologyClass = {
  id: 1,
  className: "采购订单",
  classAlias: "PO",
  description: "采购订单主表",
  sourceTable: "PURCHASE.PURCHASE_ORDER",
  parentClassId: null,
  objectType: "Transaction",
  objectOwner: "purchase",
  responsibleDepartment: "purchase",
  responsibleUser: "zhangmin",
  createdBy: null,
  createdTime: "2026-08-11T00:00:00Z",
  updatedTime: "2026-08-11T00:00:00Z",
  version: 1,
  validFrom: "2026-08-11T00:00:00Z",
  validTo: null,
};

const grouping: OntologyClassGrouping = {
  dimension: "type",
  total: 1,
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
  classes: [
    {
      id: 1,
      className: "采购订单",
      classAlias: "PO",
      sourceTable: "PURCHASE.PURCHASE_ORDER",
      description: "采购订单主表",
      objectType: "Transaction",
      responsibleDepartment: "purchase",
      responsibleDepartmentName: "采购部",
      responsibleUser: "zhangmin",
      responsibleUserName: "张敏",
      missingFields: [],
    },
  ],
};

const properties = [
  {
    id: 1,
    classId: 1,
    propertyName: "po_no",
    propertyAlias: "订单号",
    dataType: "STRING",
    isPrimaryKey: true,
    isForeignKey: false,
    refClassId: null,
    sourceColumn: "PO_NO",
    createdTime: null,
    updatedTime: null,
    allowedValues: null,
  },
  {
    id: 2,
    classId: 1,
    propertyName: "supplier_id",
    propertyAlias: "供应商",
    dataType: "STRING",
    isPrimaryKey: false,
    isForeignKey: true,
    refClassId: 9,
    sourceColumn: "SUP_ID",
    createdTime: null,
    updatedTime: null,
    allowedValues: null,
  },
];

/**
 * 页面契约的最小复刻：`detailClassId` 由**外部**持有（本体管理页把它写进 URL）。
 * 「浏览器返回」= 外部把 id 置空（URL 里的 classId 消失）。
 */
function DetailHarness({
  initialClassId = null,
  onChange,
}: {
  initialClassId?: number | null;
  onChange?: (id: number | null) => void;
}) {
  const [detailClassId, setDetailClassId] = useState<number | null>(initialClassId);
  return (
    <>
      <button
        type="button"
        data-testid="simulate-browser-back"
        onClick={() => {
          setDetailClassId(null);
          onChange?.(null);
        }}
      >
        back
      </button>
      <ClassTab
        classes={[purchaseOrder]}
        refreshClasses={vi.fn()}
        detailClassId={detailClassId}
        onDetailChange={(id) => {
          setDetailClassId(id);
          onChange?.(id);
        }}
      />
    </>
  );
}

function renderTab(props: { initialClassId?: number | null; onChange?: (id: number | null) => void }) {
  return render(
    <ConfigProvider locale={zhCN}>
      <DetailHarness {...props} />
    </ConfigProvider>,
  );
}

/** 切到卡片视图并等待卡片区渲染（分组失败时是空态，不是卡片区）。 */
async function switchToCardView(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByText("卡片"));
  await waitFor(() => {
    const hasGrid = screen.queryByTestId("ontology-class-card-view") !== null;
    const hasEmpty = screen.queryByText("暂无可见的本体类") !== null;
    expect(hasGrid || hasEmpty).toBe(true);
  });
}

describe("D03 · ONT-02 类详情抽屉回归", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN_USER } as never);
    vi.mocked(api.listClasses).mockResolvedValue([purchaseOrder]);
    vi.mocked(api.getClassGrouping).mockResolvedValue(grouping);
    vi.mocked(api.getClass).mockResolvedValue(purchaseOrder);
    vi.mocked(api.listPropertiesByClass).mockResolvedValue(properties as never);
  });

  // ── D03.02：键盘可达 ──────────────────────────────────────────────
  it("卡片标题可用键盘（Enter）打开类详情", async () => {
    const user = userEvent.setup();
    renderTab({});
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await switchToCardView(user);

    const openButton = screen.getByTestId("ontology-class-card-open-1");
    openButton.focus();
    expect(document.activeElement).toBe(openButton);
    await user.keyboard("{Enter}");

    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-detail-drawer")).toBeInTheDocument(),
    );
    expect(api.getClass).toHaveBeenCalledWith(1);
  });

  // ── D03.02：属性主外键 ────────────────────────────────────────────
  it("详情里的属性清单标注主键与外键，且只取目标类的属性", async () => {
    const user = userEvent.setup();
    renderTab({});
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await switchToCardView(user);
    await user.click(screen.getByTestId("ontology-class-card-open-1"));

    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-detail-drawer")).toBeInTheDocument(),
    );
    expect(await screen.findByText("po_no")).toBeInTheDocument();
    expect(screen.getByText("supplier_id")).toBeInTheDocument();
    expect(screen.getByText("主键")).toBeInTheDocument();
    expect(screen.getByText("外键")).toBeInTheDocument();
    expect(api.listPropertiesByClass).toHaveBeenCalledWith(1);
  });

  // ── D03.02：非法链接（404）不得退化成永久 loading ─────────────────
  it("非法 classId（404）：抽屉给出提示，不永久 loading、不渲染数据", async () => {
    vi.mocked(api.getClass).mockRejectedValue({ response: { status: 404 } });
    renderTab({ initialClassId: 999 });
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-detail-drawer")).toBeInTheDocument(),
    );
    expect(await screen.findByTestId("ontology-class-detail-error")).toBeInTheDocument();
    expect(screen.queryByTestId("ontology-class-detail-denied")).toBeNull();
    // 不得停留在 loading、也不得渲染类数据（断言只针对抽屉内）
    const drawer = within(screen.getByTestId("ontology-class-detail-drawer"));
    expect(drawer.queryByText("采购订单主表")).toBeNull();
    expect(drawer.queryByText("采购订单")).toBeNull();
  });

  // ── D03.04 / V13-02：断网保留原状态并提示 ─────────────────────────
  it("断网（无 HTTP 状态码）：抽屉提示失败，不渲染数据", async () => {
    vi.mocked(api.getClass).mockRejectedValue(new Error("network down"));
    renderTab({ initialClassId: 1 });
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-detail-drawer")).toBeInTheDocument(),
    );
    expect(await screen.findByTestId("ontology-class-detail-error")).toBeInTheDocument();
  });

  // ── D03.02：分组失败不得显示未核权记录 ────────────────────────────
  it("分组端点失败：卡片区为空，不显示任何类记录", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getClassGrouping).mockRejectedValue(new Error("grouping 500"));
    renderTab({});
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await switchToCardView(user);

    // 没有任何卡片被渲染（宁可空，不可显示未核权的记录）
    expect(screen.queryByTestId("ontology-class-card-1")).toBeNull();
    expect(screen.queryByText("采购部")).toBeNull();
    expect(screen.queryByText("采购订单")).toBeNull();
  });

  // ── D03.02：刷新要重拉卡片数据 ────────────────────────────────────
  it("卡片视图下点「刷新」会重新拉取分组数据", async () => {
    const user = userEvent.setup();
    renderTab({});
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await switchToCardView(user);
    const before = vi.mocked(api.getClassGrouping).mock.calls.length;

    await user.click(screen.getByRole("button", { name: /刷\s*新/ }));
    await waitFor(() =>
      expect(vi.mocked(api.getClassGrouping).mock.calls.length).toBeGreaterThan(before),
    );
  });

  // ── D03.04 / V13-02：浏览器返回 ⇒ 抽屉关闭（无陈旧 classId） ──────
  it("URL 去掉 classId（浏览器返回）⇒ 抽屉关闭，不留陈旧 classId", async () => {
    const user = userEvent.setup();
    renderTab({ initialClassId: 1 });
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-detail-drawer")).toBeInTheDocument(),
    );
    // 模拟浏览器返回：URL 上的 classId 消失
    await user.click(screen.getByTestId("simulate-browser-back"));
    await waitFor(() =>
      expect(screen.queryByTestId("ontology-class-detail-drawer")).toBeNull(),
    );
  });

  it("关闭抽屉 ⇒ 回抛 onDetailChange(null)（页面据此清 URL 参数）", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    renderTab({ onChange });
    await waitFor(() => expect(screen.getByText("采购订单")).toBeInTheDocument());
    await switchToCardView(user);
    await user.click(screen.getByTestId("ontology-class-card-open-1"));
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-detail-drawer")).toBeInTheDocument(),
    );
    expect(onChange).toHaveBeenCalledWith(1);

    await user.click(screen.getByRole("button", { name: /Close|关闭/ }));
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(null));
    await waitFor(() =>
      expect(screen.queryByTestId("ontology-class-detail-drawer")).toBeNull(),
    );
  });

  // ── D03.04：深链直达时责任信息显示名称（与卡片一致） ──────────────
  it("深链直达（无卡片上下文）：责任部门/责任人显示解析后的名称", async () => {
    renderTab({ initialClassId: 1 });
    await waitFor(() =>
      expect(screen.getByTestId("ontology-class-detail-drawer")).toBeInTheDocument(),
    );
    const drawer = within(screen.getByTestId("ontology-class-detail-drawer"));
    expect(await drawer.findByText("采购部")).toBeInTheDocument();
    expect(drawer.getByText("张敏")).toBeInTheDocument();
    // 不应把编码直接当展示名（抽屉内不得出现裸编码）
    expect(drawer.queryByText("purchase")).toBeNull();
    expect(drawer.queryByText("zhangmin")).toBeNull();
  });
});
