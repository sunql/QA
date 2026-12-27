/**
 * P1-08 · AI 应用详情面板分支覆盖测试（AiApplicationDetailPanel）。
 *
 * 背景：src/pages/__tests__/p1_08.test.tsx 只走了详情面板的少数路径，
 * 导致 16 个内部函数（onValidate / errorText / 各弹窗 onCancel / 各 Input
 * 与 Select 的 onChange / 版本退役与撤灰按钮的 onClick 等）从未被执行。
 * 本文件直接渲染面板，用受控 props 构造不同状态的应用，逐条触达这些分支。
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { i18n } from "../../../i18n";
import AiApplicationDetailPanel from "../AiApplicationDetailPanel";
import type {
  AiApplication,
  AiApplicationVersionDiff,
} from "../../../types/aiApplications";

const api = vi.hoisted(() => ({
  aiApplicationErrorStatus: (err: unknown) =>
    (err as { response?: { status?: number }; status?: number } | undefined)
      ?.response?.status ??
    (err as { status?: number } | undefined)?.status,
  aiApplicationErrorCode: (err: unknown) =>
    (
      err as
        | { detail?: { code?: string }; response?: { data?: { details?: { code?: string } } } }
        | undefined
    )?.response?.data?.details?.code,
  isAiApplicationTimeout: (err: unknown) =>
    (err as { code?: string } | undefined)?.code === "ECONNABORTED",
  disableAiApplication: vi.fn(),
  enableAiApplication: vi.fn(),
  getAiApplicationDiff: vi.fn(),
  getAiApplicationHistory: vi.fn(),
  grayAiApplicationVersion: vi.fn(),
  publishAiApplicationVersion: vi.fn(),
  retireAiApplication: vi.fn(),
  retireAiApplicationVersion: vi.fn(),
  rollbackAiApplication: vi.fn(),
  validateAiApplicationVersion: vi.fn(),
  withdrawAiApplicationGray: vi.fn(),
}));

vi.mock("../../../api/aiApplications", () => api);

const DIGEST_A = "a".repeat(64);
const DIGEST_C = "c".repeat(64);

const BASE_APP: AiApplication = {
  appKey: "procurement-readonly",
  name: "采购只读问答",
  description: "采购只读演示",
  organizationScope: null,
  owner: "p108-admin",
  status: "ACTIVE",
  revision: 3,
  activeVersionNo: 1,
  grayVersionNo: null,
  latestVersionNo: 2,
  latestValidationStatus: "VALID",
  createdTime: "2026-12-20T00:00:00+00:00",
  versions: [
    {
      id: 1,
      versionNo: 1,
      status: "PUBLISHED",
      manifest: {},
      manifestDigest: DIGEST_A,
      validationStatus: "VALID",
      validatedDigest: DIGEST_A,
      validationResult: {
        valid: true,
        manifestDigest: DIGEST_A,
        candidateDigest: DIGEST_A,
        checkedAt: "2026-12-20T00:00:00+00:00",
        errors: [],
        warnings: [],
      },
      changeReason: "初始",
      createdTime: "2026-12-20T00:00:00+00:00",
      revision: 1,
    },
    {
      id: 2,
      versionNo: 2,
      status: "VALIDATED",
      manifest: {},
      manifestDigest: DIGEST_C,
      validationStatus: "VALID",
      validatedDigest: DIGEST_C,
      validationResult: {
        valid: true,
        manifestDigest: DIGEST_C,
        candidateDigest: DIGEST_C,
        checkedAt: "2026-12-20T00:00:00+00:00",
        errors: [],
        warnings: [],
      },
      changeReason: "候选",
      createdTime: "2026-12-20T00:00:00+00:00",
      revision: 1,
    },
  ],
  grants: [
    {
      id: 1,
      subjectType: "ROLE",
      subjectKey: "P108_PROC_VIEWER",
      permission: "READ",
      createdTime: "2026-12-20",
    },
  ],
};

const DIFF: AiApplicationVersionDiff = {
  fromVersionNo: 1,
  toVersionNo: 2,
  fromDigest: DIGEST_A,
  toDigest: DIGEST_C,
  changes: [{ path: "promptTemplates.items", before: [{ version: 1 }], after: [{ version: 2 }] }],
};

/**
 * antd 会给「两个汉字」的按钮文案中间插空格（"取消" → "取 消"），
 * 所以按可访问名查询时统一用容忍空白的正则。
 */
const REFRESH_BTN = /刷\s*新/;
const CANCEL_BTN = /取\s*消/;
const COMPARE_BTN = /比\s*较\s*版\s*本/;

/** 打开第 index 个 antd Select 并选中指定文案选项（rc-select 用 mousedown 打开）。 */
async function pickSelectOption(index: number, label: string): Promise<void> {
  const dialog = screen.getByRole("dialog");
  const combos = within(dialog).getAllByRole("combobox");
  fireEvent.mouseDown(combos[index]);
  const dropdowns = Array.from(
    document.querySelectorAll<HTMLElement>(".ant-select-dropdown"),
  ).filter((node) => !node.className.includes("ant-select-dropdown-hidden"));
  const options = Array.from(
    dropdowns[0]?.querySelectorAll<HTMLElement>(".ant-select-item-option") ?? [],
  );
  const target = options.find((option) => option.textContent?.trim() === label);
  expect(target).toBeDefined();
  fireEvent.click(target as HTMLElement);
}

function renderPanel(app: AiApplication = BASE_APP) {
  const onUpdated = vi.fn();
  const onRefresh = vi.fn().mockResolvedValue(undefined);
  const utils = render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <App>
          <AiApplicationDetailPanel
            app={app}
            onUpdated={onUpdated}
            onRefresh={onRefresh}
          />
        </App>
      </ConfigProvider>
    </I18nextProvider>,
  );
  return { ...utils, onUpdated, onRefresh };
}

describe("AiApplicationDetailPanel 分支覆盖", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.validateAiApplicationVersion.mockResolvedValue({
      valid: true,
      manifestDigest: DIGEST_C,
      candidateDigest: DIGEST_C,
      checkedAt: "2026-12-20",
      errors: [],
      warnings: [],
    });
    api.publishAiApplicationVersion.mockResolvedValue(BASE_APP);
    api.grayAiApplicationVersion.mockResolvedValue(BASE_APP);
    api.retireAiApplicationVersion.mockResolvedValue(BASE_APP);
    api.retireAiApplication.mockResolvedValue(BASE_APP);
    api.disableAiApplication.mockResolvedValue(BASE_APP);
    api.enableAiApplication.mockResolvedValue(BASE_APP);
    api.rollbackAiApplication.mockResolvedValue(BASE_APP);
    api.withdrawAiApplicationGray.mockResolvedValue(BASE_APP);
    api.getAiApplicationDiff.mockResolvedValue(DIFF);
    api.getAiApplicationHistory.mockResolvedValue([
      {
        id: 9,
        eventType: "ai_application_updated",
        action: "published",
        actor: "p108-admin",
        createdAt: "2026-12-20T01:00:00+00:00",
        payload: {},
      },
    ]);
  });

  // -------------------------------------------------------------------------
  // 校验（onValidate）
  // -------------------------------------------------------------------------
  it("点击版本校验按钮会调用校验接口并提示校验通过", async () => {
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-action-validate-2"));
    await waitFor(() =>
      expect(api.validateAiApplicationVersion).toHaveBeenCalledWith(
        "procurement-readonly",
        2,
      ),
    );
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("校验通过"),
    );
    expect(screen.getAllByText("校验通过").length).toBeGreaterThan(0);
  });

  it("校验不通过时提示校验失败项", async () => {
    api.validateAiApplicationVersion.mockResolvedValue({
      valid: false,
      manifestDigest: DIGEST_C,
      candidateDigest: DIGEST_C,
      checkedAt: "2026-12-20",
      errors: [],
      warnings: [],
    });
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-action-validate-2"));
    await waitFor(() =>
      expect(screen.getAllByText("校验失败项").length).toBeGreaterThan(0),
    );
  });

  // -------------------------------------------------------------------------
  // 版本退役 / 撤灰 / 头部刷新
  // -------------------------------------------------------------------------
  it("点击退役版本按钮会调用版本退役接口", async () => {
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-action-retire-2"));
    await waitFor(() =>
      expect(api.retireAiApplicationVersion).toHaveBeenCalledWith(
        "procurement-readonly",
        2,
        3,
      ),
    );
  });

  it("存在灰度版本时展示撤灰按钮并调用撤灰接口", async () => {
    renderPanel({ ...BASE_APP, grayVersionNo: 2 });
    await userEvent.click(screen.getByTestId("ai-app-withdraw-gray"));
    await waitFor(() =>
      expect(api.withdrawAiApplicationGray).toHaveBeenCalledWith(
        "procurement-readonly",
        3,
      ),
    );
  });

  it("头部刷新按钮触发 onRefresh", async () => {
    const { onRefresh } = renderPanel();
    await userEvent.click(screen.getByRole("button", { name: REFRESH_BTN }));
    await waitFor(() => expect(onRefresh).toHaveBeenCalled());
  });

  // -------------------------------------------------------------------------
  // 错误文案（errorText）
  // -------------------------------------------------------------------------
  it("普通错误展示操作失败与错误详情", async () => {
    api.disableAiApplication.mockRejectedValue(new Error("后端炸了"));
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-app-disable"));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("操作失败：后端炸了"),
    );
  });

  it("超时错误展示请求超时提示", async () => {
    api.disableAiApplication.mockRejectedValue(
      Object.assign(new Error("timeout"), { code: "ECONNABORTED" }),
    );
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-app-disable"));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("请求超时"),
    );
  });

  it("403 错误展示无权访问提示", async () => {
    api.disableAiApplication.mockRejectedValue(
      Object.assign(new Error("forbidden"), { response: { status: 403 } }),
    );
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-app-disable"));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("无权访问应用管理"),
    );
  });

  it("非 Error 对象的异常按字符串展示", async () => {
    api.disableAiApplication.mockRejectedValue("字符串异常");
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-app-disable"));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("操作失败：字符串异常"),
    );
  });

  it("409 冲突但没有业务码时仍提示冲突并刷新", async () => {
    api.disableAiApplication.mockRejectedValue(
      Object.assign(new Error("conflict"), { response: { status: 409 } }),
    );
    const { onRefresh } = renderPanel();
    await userEvent.click(screen.getByTestId("ai-app-disable"));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("修订号冲突"),
    );
    await waitFor(() => expect(onRefresh).toHaveBeenCalled());
  });

  // -------------------------------------------------------------------------
  // 灰度弹窗
  // -------------------------------------------------------------------------
  it("灰度弹窗：填写角色与组织后提交，取消可关闭弹窗", async () => {
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-action-gray-2"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(
      within(dialog).getByPlaceholderText("角色（逗号分隔）"),
      "R1, R2 ,R1",
    );
    await userEvent.type(
      within(dialog).getByPlaceholderText("组织（逗号分隔）"),
      "ORG-A",
    );
    await userEvent.click(within(dialog).getByRole("button", { name: "确认灰度" }));
    await waitFor(() =>
      expect(api.grayAiApplicationVersion).toHaveBeenCalledWith(
        "procurement-readonly",
        2,
        { roles: ["R1", "R2"], userIds: [], organizations: ["ORG-A"] },
        3,
      ),
    );
  });

  it("灰度弹窗：受众为空时确认按钮禁用并给出提示；取消按钮关闭弹窗", async () => {
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-action-gray-2"));
    const dialog = await screen.findByRole("dialog");
    // ⚠️ 受众为空 ⇒ **前置禁用**（后端必然 422）⇒ 不让用户点完才炸。
    expect(within(dialog).getByRole("button", { name: "确认灰度" })).toBeDisabled();
    expect(
      within(dialog).getByText(/灰度受众至少填写一项/),
    ).toBeInTheDocument();
    expect(api.grayAiApplicationVersion).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: CANCEL_BTN }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  it("灰度弹窗：填了受众后确认按钮放行", async () => {
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-action-gray-2"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(
      within(dialog).getByPlaceholderText("角色（逗号分隔）"),
      "R1",
    );
    expect(within(dialog).getByRole("button", { name: "确认灰度" })).toBeEnabled();
  });

  // -------------------------------------------------------------------------
  // 回退弹窗
  // -------------------------------------------------------------------------
  it("回退弹窗：目标只能从「已发布且非当前活动版本」里选；确认后调用回退接口", async () => {
    // 回退目标只能是「已发布且非当前活动版本」⇒ 活动版本需指向 v2。
    renderPanel({ ...BASE_APP, activeVersionNo: 2 });
    await userEvent.click(screen.getByTestId("ai-action-rollback-1"));
    const dialog = await screen.findByRole("dialog");
    // ⚠️ 目标由后端状态决定 ⇒ 用**下拉**列出可回退版本（不再让用户手填编号）。
    expect(within(dialog).getByRole("combobox", { name: "回退目标版本号" })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "确认回退" })).toBeEnabled();
    await userEvent.click(within(dialog).getByRole("button", { name: "确认回退" }));
    await waitFor(() =>
      expect(api.rollbackAiApplication).toHaveBeenCalledWith(
        "procurement-readonly",
        1,
        3,
      ),
    );
  });

  it("回退弹窗：取消可关闭弹窗且不调用接口", async () => {
    renderPanel({ ...BASE_APP, activeVersionNo: 2 });
    await userEvent.click(screen.getByTestId("ai-action-rollback-1"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: CANCEL_BTN }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(api.rollbackAiApplication).not.toHaveBeenCalled();
  });

  // -------------------------------------------------------------------------
  // 差异弹窗
  // -------------------------------------------------------------------------
  it("差异弹窗：可切换起始/目标版本并重新比较，取消可关闭", async () => {
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-app-diff-open"));
    const dialog = await screen.findByRole("dialog");
    await waitFor(() =>
      expect(api.getAiApplicationDiff).toHaveBeenCalledWith(
        "procurement-readonly",
        1,
        2,
      ),
    );

    await pickSelectOption(0, "v2");
    await pickSelectOption(1, "v1");

    await userEvent.click(within(dialog).getByRole("button", { name: COMPARE_BTN }));
    await waitFor(() =>
      expect(api.getAiApplicationDiff).toHaveBeenLastCalledWith(
        "procurement-readonly",
        2,
        1,
      ),
    );

    await userEvent.click(within(dialog).getByRole("button", { name: /close/i }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  it("差异为空时展示空态", async () => {
    api.getAiApplicationDiff.mockResolvedValue({ ...DIFF, changes: [] });
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-app-diff-open"));
    const dialog = await screen.findByRole("dialog");
    await waitFor(() =>
      expect(within(dialog).getByText("两个版本清单无差异")).toBeInTheDocument(),
    );
  });

  // -------------------------------------------------------------------------
  // 历史弹窗
  // -------------------------------------------------------------------------
  it("历史弹窗：展示审计记录，空态与取消按钮可用", async () => {
    api.getAiApplicationHistory.mockResolvedValue([]);
    renderPanel();
    await userEvent.click(screen.getByTestId("ai-app-history-open"));
    const dialog = await screen.findByRole("dialog");
    await waitFor(() =>
      expect(within(dialog).getByText("暂无操作历史")).toBeInTheDocument(),
    );
    await userEvent.click(within(dialog).getByRole("button", { name: /close/i }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  // -------------------------------------------------------------------------
  // 空态与缺省字段
  // -------------------------------------------------------------------------
  it("无版本无授权时展示空态与缺省占位", () => {
    renderPanel({
      ...BASE_APP,
      status: "RETIRED",
      owner: null,
      organizationScope: null,
      activeVersionNo: null,
      grayVersionNo: null,
      latestVersionNo: null,
      disabledReason: "已下线",
      versions: [],
      grants: [],
    });
    expect(screen.getByText("暂无版本")).toBeInTheDocument();
    expect(screen.getByText("暂无授权")).toBeInTheDocument();
    expect(screen.getByText("该版本尚未校验")).toBeInTheDocument();
    expect(screen.getByText("未发布")).toBeInTheDocument();
    expect(screen.getByText("无灰度")).toBeInTheDocument();
    expect(screen.getByText("全部组织")).toBeInTheDocument();
    expect(screen.getByText("已下线")).toBeInTheDocument();
    // RETIRED 应用不再展示停用/恢复/退役按钮
    expect(screen.queryByTestId("ai-app-disable")).not.toBeInTheDocument();
    expect(screen.queryByTestId("ai-app-enable")).not.toBeInTheDocument();
    expect(screen.queryByTestId("ai-app-retire")).not.toBeInTheDocument();
  });

  it("停用状态展示恢复按钮并调用启用接口", async () => {
    renderPanel({ ...BASE_APP, status: "DISABLED" });
    await userEvent.click(screen.getByTestId("ai-app-enable"));
    await waitFor(() =>
      expect(api.enableAiApplication).toHaveBeenCalledWith("procurement-readonly", 3),
    );
    expect(screen.queryByTestId("ai-app-disable")).not.toBeInTheDocument();
  });

  it("校验提示项与警告项都渲染", () => {
    renderPanel({
      ...BASE_APP,
      versions: [
        {
          ...BASE_APP.versions[1],
          validationStatus: "INVALID",
          validationResult: {
            valid: false,
            manifestDigest: DIGEST_C,
            candidateDigest: DIGEST_C,
            checkedAt: "2026-12-20",
            errors: [
              {
                field: "semanticRelease.items[0].releaseId",
                reason: "SEMANTIC_RELEASE_NOT_FOUND",
                message: "语义发布不存在",
                fixEntry: "选择已发布语义版本",
              },
            ],
            warnings: [
              {
                field: "promptTemplates[0]",
                reason: "PROMPT_TOO_LONG",
                message: "提示词偏长",
                fixEntry: "精简提示词",
              },
            ],
          },
        },
      ],
      activeVersionNo: null,
      latestVersionNo: 2,
    });
    expect(
      screen.getByText(/semanticRelease\.items\[0\]\.releaseId/),
    ).toBeInTheDocument();
    expect(screen.getByText(/promptTemplates\[0\]/)).toBeInTheDocument();
  });
});
