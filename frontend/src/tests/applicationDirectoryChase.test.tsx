/** NAV-06 · 催货确认与取消（隔离测试替身，不向真实 SRM 发单）。
 *
 * 复用现有 `ProcurementChasePage` 业务确认链，不改业务代码；
 * 用模块级测试替身替换 `api/procurementChase`，验证：
 * - 审批确认（approve）调用 decideChase，且不触发 send；
 * - 取消（cancel）走意见弹窗，带意见调用 decideChase，且不触发 send；
 * - 非管理员不显示写动作（既有权限裁剪保持）；
 * - 整个测试过程没有任何真实网络 / SRM 请求。
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConfigProvider, message } from "antd";
import antdZhCN from "antd/locale/zh_CN";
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

const featureApi = vi.hoisted(() => ({
  getFeatureAccess: vi.fn(),
}));
vi.mock("../api/dataPermission", async () => {
  const actual = await vi.importActual<typeof import("../api/dataPermission")>(
    "../api/dataPermission",
  );
  return { ...actual, getFeatureAccess: featureApi.getFeatureAccess };
});

const DRAFT_ID = "dddd1111-0000-0000-0000-000000000001";

function makeDraft(status: string): ChaseDraft {
  return {
    chaseDraftId: DRAFT_ID,
    version: 2,
    status,
    requestId: "R-1",
    chaseNo: "202612280001",
    requestNo: "P20261228120000123",
    supplierEnterpriseKey: 1,
    supplierCode: "F109",
    supplierName: "上海纳特",
    expectedReplyDeadline: "2026-12-31T00:00:00Z",
    notes: null,
    lineCount: 0,
    createdBy: "admin",
    createdTime: "2026-12-28T00:00:00Z",
    updatedTime: "2026-12-28T00:00:00Z",
  };
}

function makeDetail(status: string): ChaseDraftDetail {
  return { draft: makeDraft(status), lines: [], decisions: [] };
}

function setAdmin(isAdmin: boolean): void {
  useAuthStore.setState({
    token: "token-admin",
    user: {
      id: 1,
      username: isAdmin ? "admin" : "operator",
      displayName: isAdmin ? "管理员" : "操作员",
      email: null,
      enabled: true,
      mustChangePassword: false,
      roles: isAdmin ? ["admin"] : ["procurement-operator"],
      organizations: ["A"],
      tenantId: "default",
      lastLoginAt: null,
    } as never,
    mustChangePassword: false,
  });
}

function renderPage() {
  return render(
    <ConfigProvider locale={antdZhCN}>
      <I18nextProvider i18n={i18n}>
        <MemoryRouter>
          <ProcurementChasePage />
        </MemoryRouter>
      </I18nextProvider>
    </ConfigProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  vi.spyOn(message, "success").mockImplementation((() => undefined) as never);
  vi.spyOn(message, "error").mockImplementation((() => undefined) as never);
  setAdmin(true);
  featureApi.getFeatureAccess.mockResolvedValue({
    datasourceId: 1,
    features: [{ code: "procurement_chase", allowed: true }],
  });
  chaseApi.listChaseDrafts.mockResolvedValue([makeDraft("READY_TO_SEND")]);
  chaseApi.getChaseDraft.mockResolvedValue(makeDetail("READY_TO_SEND"));
  chaseApi.decideChase.mockImplementation(async () => makeDetail("CANCELLED"));
  chaseApi.sendChaseDraft.mockResolvedValue(makeDetail("SENT"));
  chaseApi.validateChaseDraft.mockResolvedValue(makeDetail("PENDING_APPROVAL"));
  chaseApi.downloadChaseDraft.mockResolvedValue(undefined);
  chaseApi.createChaseFromPending.mockResolvedValue({
    requestId: "R-1",
    drafts: [],
    unresolvedSuppliers: [],
    skippedLines: [],
  });
});

describe("NAV-06 催货确认与取消（隔离测试替身）", () => {
  it("READY_TO_SEND 取消：走意见弹窗并调用 decideChase(cancel)，不发送催货", async () => {
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByText("202612280001")).toBeInTheDocument();
    await user.click(screen.getByText("详情"));
    expect(
      await screen.findByRole("button", { name: /取\s*消/ }),
    ).toBeInTheDocument();

    // 触发取消（详情弹窗里的「取消」动作，不是弹窗关闭按钮）
    const cancelButtons = screen.getAllByRole("button", { name: /取\s*消/ });
    await user.click(cancelButtons[cancelButtons.length - 1]);
    const noteBox = await screen.findByLabelText("意见");
    await user.type(noteBox, "先暂停");
    await user.click(screen.getByRole("button", { name: /确\s*定/ }));

    await waitFor(() =>
      expect(chaseApi.decideChase).toHaveBeenCalledWith(DRAFT_ID, "cancel", "先暂停"),
    );
    expect(chaseApi.sendChaseDraft).not.toHaveBeenCalled();
    // 动作成功后重新拉取列表：现有页面 runAction 与意见弹窗 onOk 各 reload 一次
    // ⇒ 初始 1 次 + 动作后 2 次 = 3 次（请求次数可核对；未改现有页面行为）。
    await waitFor(() => expect(chaseApi.listChaseDrafts).toHaveBeenCalledTimes(3));
  });

  it("PENDING_APPROVAL 审批确认：调用 decideChase(approve)，不发送催货", async () => {
    const user = userEvent.setup();
    chaseApi.listChaseDrafts.mockResolvedValue([makeDraft("PENDING_APPROVAL")]);
    chaseApi.getChaseDraft.mockResolvedValue(makeDetail("PENDING_APPROVAL"));
    chaseApi.decideChase.mockResolvedValue(makeDetail("READY_TO_SEND"));
    renderPage();

    expect(await screen.findByText("202612280001")).toBeInTheDocument();
    await user.click(screen.getByText("详情"));
    const approve = await screen.findByRole("button", { name: "审批通过" });
    await user.click(approve);

    await waitFor(() =>
      expect(chaseApi.decideChase).toHaveBeenCalledWith(DRAFT_ID, "approve"),
    );
    expect(chaseApi.sendChaseDraft).not.toHaveBeenCalled();
    await waitFor(() => expect(chaseApi.listChaseDrafts).toHaveBeenCalledTimes(2));
    expect(chaseApi.createChaseFromPending).not.toHaveBeenCalled();
    expect(chaseApi.downloadChaseDraft).not.toHaveBeenCalled();
  });

  it("非管理员只有只读：详情不出现审批/取消/发送动作（既有权限裁剪保持）", async () => {
    const user = userEvent.setup();
    setAdmin(false);
    chaseApi.listChaseDrafts.mockResolvedValue([makeDraft("READY_TO_SEND")]);
    chaseApi.getChaseDraft.mockResolvedValue(makeDetail("READY_TO_SEND"));
    renderPage();

    expect(await screen.findByText("202612280001")).toBeInTheDocument();
    await user.click(screen.getByText("详情"));
    expect(await screen.findByText("催货单详情")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "审批通过" })).toBeNull();
    expect(screen.queryByRole("button", { name: "发送催货" })).toBeNull();
    const cancelButtons = screen.queryAllByRole("button", { name: /取\s*消/ });
    // 只剩详情弹窗自身的关闭按钮（aria-label Close 或文字取消由弹窗 footer 控制）
    expect(
      cancelButtons.some((button) => button.closest(".ant-modal-footer") !== null),
    ).toBe(false);
    expect(chaseApi.decideChase).not.toHaveBeenCalled();
    expect(chaseApi.sendChaseDraft).not.toHaveBeenCalled();
  });
});
