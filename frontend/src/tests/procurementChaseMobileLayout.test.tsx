/** NAV-F02 · V07 催货管理 390px 横向溢出：布局回归守卫（TDD）。
 *
 * 背景：390×844 实测工作区 `scrollWidth 823 / clientWidth 390` —— 列表表
 * （ChaseDraft）与详情弹层两表（ChaseLine / ChaseDecision）均未设局部
 * `scroll.x`，表格按内容最小宽度撑开，`overflow-x: visible` 把工作区带出横滚。
 *
 * 判据（结构性 + 渲染态）：
 *   - 三张表都配置局部 `scroll.x`（显式合计宽，不用 `max-content` 撑宽）；
 *   - 渲染后三张表的 `.ant-table-content` 都是局部横滚容器（`overflow-x: auto`）；
 *   - 不允许用根级 `overflow: hidden` 掩盖溢出。
 *
 * 注：jsdom 无布局引擎 ⇒ 真实宽度（823 > 390）由真实浏览器断言
 * `docs/nav/evidence/NAV-F02/measure_navf02.mjs` 度量；本文件守结构口径。
 */

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";

import i18n from "../i18n/i18n";
import ProcurementChasePage from "../pages/ProcurementChasePage";
import { useAuthStore } from "../stores/authStore";
import type { ChaseDraft, ChaseDraftDetail } from "../api/procurementChase";

const chaseApi = vi.hoisted(() => ({
  listChaseDrafts: vi.fn(),
  getChaseDraft: vi.fn(),
  validateChaseDraft: vi.fn(),
  decideChase: vi.fn(),
  sendChaseDraft: vi.fn(),
  downloadChaseDraft: vi.fn(),
  createChaseFromPending: vi.fn(),
}));
vi.mock("../api/procurementChase", () => chaseApi);

const featureApi = vi.hoisted(() => ({ getFeatureAccess: vi.fn() }));
vi.mock("../api/dataPermission", async () => {
  const actual = await vi.importActual<typeof import("../api/dataPermission")>(
    "../api/dataPermission",
  );
  return { ...actual, getFeatureAccess: featureApi.getFeatureAccess };
});

const PAGE_SRC = readFileSync(
  resolve(__dirname, "..", "pages", "ProcurementChasePage.tsx"),
  "utf8",
);

const DRAFT: ChaseDraft = {
  chaseDraftId: "aaaa1111-0000-0000-0000-000000000001",
  version: 1,
  status: "READY_TO_SEND",
  requestId: "R-1",
  chaseNo: "202612280001",
  requestNo: "P20261228120000123",
  supplierEnterpriseKey: 1,
  supplierCode: "B034",
  // 长供应商名称（390 下必须可换行/局部滚动，不撑开工作区）
  supplierName: "浙江省台州名门汽配有限公司超长供应商名称测试分公司",
  expectedReplyDeadline: "2026-12-31T00:00:00Z",
  notes: null,
  lineCount: 1,
  createdBy: "admin",
  createdTime: "2026-12-28T00:00:00Z",
  updatedTime: "2026-12-28T00:00:00Z",
};

const DETAIL: ChaseDraftDetail = {
  draft: DRAFT,
  lines: [
    {
      poNo: "PO-20261228-0001",
      poLine: "1",
      materialCode: "M-001",
      materialDesc: "长物料描述：高精度不锈钢紧固件组件（测试）",
      orderedQty: 100,
      receivedQty: 0,
      openQty: 100,
      expectedDate: "2026-12-20",
      overdueDays: 12,
      isDirty: false,
    },
  ],
  decisions: [
    {
      decision: "SUBMIT",
      actor: "admin",
      note: "提交审批意见测试",
      decidedTime: "2026-12-28T08:00:00Z",
    },
  ],
};

function renderPage() {
  return render(
    <ConfigProvider locale={zhCN}>
      <I18nextProvider i18n={i18n}>
        <MemoryRouter>
          <ProcurementChasePage />
        </MemoryRouter>
      </I18nextProvider>
    </ConfigProvider>,
  );
}

function expectLocalHorizontalScroll(
  wrapper: Element | null,
  label: string,
): void {
  expect(wrapper, `${label}: 未找到 .ant-table-wrapper`).toBeTruthy();
  const content = wrapper!.querySelector(".ant-table-content") as HTMLElement | null;
  expect(content, `${label}: 未找到 .ant-table-content`).toBeTruthy();
  expect(
    content!.style.overflowX,
    `${label}: 未配置局部横向滚动（.ant-table-content overflow-x=${content!.style.overflowX || "空"}）`,
  ).toBe("auto");
  const table = wrapper!.querySelector("table") as HTMLElement | null;
  expect(table, `${label}: 未找到 table`).toBeTruthy();
  expect(
    table!.style.width || table!.style.minWidth,
    `${label}: 未设置显式表宽（scroll.x）`,
  ).toBeTruthy();
}

beforeEach(() => {
  vi.clearAllMocks();
  useAuthStore.setState({
    token: "t",
    user: {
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
    },
    mustChangePassword: false,
  });
  featureApi.getFeatureAccess.mockResolvedValue({
    datasourceId: 1,
    features: [{ code: "procurement_chase", allowed: true }],
  });
  chaseApi.listChaseDrafts.mockResolvedValue([DRAFT]);
  chaseApi.getChaseDraft.mockResolvedValue(DETAIL);
  chaseApi.downloadChaseDraft.mockResolvedValue(undefined);
});

describe("NAV-F02 · V07 催货管理三表局部横滚（390px 不撑开工作区）", () => {
  it("源码口径：三张表都配置显式 scroll.x，且未用根级 overflow:hidden 掩盖", () => {
    const scrollMatches = PAGE_SRC.match(/scroll=\{\{\s*x:\s*[^}]+\}\}/g) ?? [];
    expect(
      scrollMatches.length,
      `ProcurementChasePage.tsx 仅有 ${scrollMatches.length} 处显式 scroll.x（期望 ≥3：ChaseDraft / ChaseLine / ChaseDecision）`,
    ).toBeGreaterThanOrEqual(3);
    // 不得用 max-content 撑宽（会永远按内容撑出横向滚动）
    expect(PAGE_SRC).not.toMatch(/scroll=\{\{\s*x:\s*["']max-content["']/);
    // 不得用根级 overflow hidden 掩盖
    expect(PAGE_SRC).not.toMatch(/overflow\s*:\s*["']hidden["']/);
  });

  it("渲染口径：列表 ChaseDraft 与详情 ChaseLine / ChaseDecision 均为局部横滚容器", async () => {
    const user = userEvent.setup();
    const { container } = renderPage();

    await screen.findByText("202612280001");
    const listWrapper = container.querySelector(".ant-table-wrapper");
    expectLocalHorizontalScroll(listWrapper, "ChaseDraft");

    await user.click(screen.getByText("详情"));
    const modal = await screen.findByRole("dialog");
    await waitFor(() => {
      expect(within(modal).getByText("PO-20261228-0001")).toBeInTheDocument();
      expect(within(modal).getByText("SUBMIT")).toBeInTheDocument();
    });
    const modalWrappers = Array.from(modal.querySelectorAll(".ant-table-wrapper"));
    expect(
      modalWrappers.length,
      `详情弹层应含 ChaseLine / ChaseDecision 两表（实际 ${modalWrappers.length}）`,
    ).toBe(2);
    expectLocalHorizontalScroll(modalWrappers[0], "ChaseLine");
    expectLocalHorizontalScroll(modalWrappers[1], "ChaseDecision");
  });

  it("详情弹层在窄屏为 Descriptions 使用响应式列数、底部按钮区可换行", () => {
    // 结构守卫：Descriptions 列数必须响应式（xs:1），footer Space 必须 wrap
    expect(PAGE_SRC).toMatch(/column=\{\{\s*xs:\s*1/);
    expect(PAGE_SRC).toMatch(/wrap/);
  });
});
