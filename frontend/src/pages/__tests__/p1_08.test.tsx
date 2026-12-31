/** P1-08 AI 应用管理页行为测试（Vitest + Testing Library）。 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { i18n, enUS, zhCN as zhDict } from "../../i18n";
import AiApplicationsPage from "../AiApplicationsPage";
import type {
  AiApplication,
  AiApplicationSummary,
  AiApplicationVersionDiff,
} from "../../types/aiApplications";

const api = vi.hoisted(() => ({
  listAiApplications: vi.fn(),
  getAiApplication: vi.fn(),
  validateAiApplicationVersion: vi.fn(),
  grayAiApplicationVersion: vi.fn(),
  withdrawAiApplicationGray: vi.fn(),
  publishAiApplicationVersion: vi.fn(),
  retireAiApplicationVersion: vi.fn(),
  disableAiApplication: vi.fn(),
  enableAiApplication: vi.fn(),
  retireAiApplication: vi.fn(),
  rollbackAiApplication: vi.fn(),
  getAiApplicationDiff: vi.fn(),
  getAiApplicationHistory: vi.fn(),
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
  isAiApplicationNotFound: (err: unknown) =>
    (err as { response?: { status?: number } } | undefined)?.response?.status === 404,
  createAiApplication: vi.fn(),
  updateAiApplication: vi.fn(),
  getAiAppDesignerCatalog: vi.fn(),
  getAiAppDesignerSelections: vi.fn(),
  previewAiAppDesignerManifest: vi.fn(),
  saveAiAppDesignerDraft: vi.fn(),
  aiApplicationValidationDetail: vi.fn(() => undefined),
  aiApplicationErrorIssues: vi.fn(() => []),
}));

vi.mock("../../api/aiApplications", () => api);

// 负责人 / 组织范围候选项（需求 1）：来自 users / organizations，不是自由文本。
vi.mock("../../api/users", () => ({
  listUsers: vi.fn(async () => [
    {
      id: 2,
      username: "p108-proc",
      displayName: "采购A",
      email: null,
      enabled: true,
      roleIds: [],
      roleCodes: [],
      organizationIds: [],
      organizationCodes: [],
      createdTime: "2026-12-24",
      updatedTime: null,
    },
  ]),
}));

vi.mock("../../api/organizations", () => ({
  listOrganizations: vi.fn(async () => [
    {
      id: 1,
      code: "PLANT",
      name: "工厂",
      parentId: null,
      description: null,
      sortOrder: 0,
      createdTime: "2026-12-24",
      updatedTime: null,
    },
  ]),
}));

/** 设计器资源目录（**完整形状**）。
 *
 * ⚠️ 必须在 ``beforeEach`` 里给默认值：`getAiAppDesignerCatalog` 未打桩时返回
 * `undefined` ⇒ 向导渲染期 `catalog.semanticReleases.map(...)` 抛 TypeError
 * ⇒ 记为 unhandled error ⇒ **vitest 退出码 1 ⇒ CI 红**（2026-12-26 实证）。
 */
const CATALOG = {
  steps: [],
  queryKinds: [],
  semanticReleases: [],
  objects: [],
  metrics: [],
  knowledgeSnapshots: [],
  modelConfigs: [],
  tools: [],
  roles: [],
  rules: [],
  datasets: [],
};

/** 草稿反解出来的选择键（**完整形状**）—— 同 CATALOG，缺字段会炸渲染期。 */
const SELECTIONS = {
  releaseId: null,
  objectCodes: [],
  metrics: [],
  snapshotIds: [],
  modelConfigId: null,
  promptTemplateId: null,
  promptVersion: 1,
  promptContent: null,
  toolNames: [],
  allowedRoles: [],
  ruleCode: null,
  ruleVersion: null,
  queryKind: null,
  queryMetricCode: null,
  dataset: null,
  defaultAsOfDate: null,
  numeratorMetric: null,
  denominatorMetric: null,
  evaluationReportId: null,
  step: "BASIC",
};

const SUMMARY: AiApplicationSummary = {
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
};

const DETAIL: AiApplication = {
  ...SUMMARY,
  versions: [
    {
      id: 1,
      versionNo: 1,
      status: "PUBLISHED",
      manifest: {},
      manifestDigest: "a".repeat(64),
      validationStatus: "VALID",
      validatedDigest: "a".repeat(64),
      validationResult: {
        valid: true,
        manifestDigest: "a".repeat(64),
        candidateDigest: "b".repeat(64),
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
      status: "DRAFT",
      manifest: {},
      manifestDigest: "c".repeat(64),
      validationStatus: "INVALID",
      validationResult: {
        valid: false,
        manifestDigest: "c".repeat(64),
        candidateDigest: "d".repeat(64),
        checkedAt: "2026-12-20T00:00:00+00:00",
        errors: [
          {
            field: "semanticRelease.items[0].releaseId",
            reason: "SEMANTIC_RELEASE_NOT_FOUND",
            message: "语义发布不存在",
            fixEntry: "选择已发布语义版本",
          },
        ],
        warnings: [],
      },
      changeReason: "候选",
      createdTime: "2026-12-20T00:00:00+00:00",
      revision: 1,
    },
  ],
  grants: [
    { id: 1, subjectType: "ROLE", subjectKey: "P108_PROC_VIEWER", permission: "READ", createdTime: "2026-12-20" },
  ],
};

const READY_DETAIL: AiApplication = {
  ...DETAIL,
  versions: [
    DETAIL.versions[0],
    {
      ...DETAIL.versions[1],
      status: "VALIDATED",
      validationStatus: "VALID",
      // ⚠️ 后端校验通过时一定写 validated_digest ⇒ 灰度 / 发布要求它与清单摘要一致。
      validatedDigest: "c".repeat(64),
      validationResult: {
        valid: true,
        manifestDigest: "c".repeat(64),
        candidateDigest: "d".repeat(64),
        checkedAt: "2026-12-20T00:00:00+00:00",
        errors: [],
        warnings: [],
      },
    },
  ],
};

function renderPage() {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <App>
          <AiApplicationsPage />
        </App>
      </ConfigProvider>
    </I18nextProvider>,
  );
}

async function selectDetail(): Promise<void> {
  await waitFor(() => expect(api.listAiApplications).toHaveBeenCalled());
  await userEvent.click(screen.getByRole("button", { name: "查看详情" }));
  await waitFor(() => expect(screen.getByTestId("ai-app-detail")).toBeInTheDocument());
}

describe("P1-08 AI 应用管理页", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listAiApplications.mockResolvedValue([SUMMARY]);
    api.getAiApplication.mockResolvedValue(DETAIL);
    // 设计器目录必须有完整形状（见 CATALOG 注释）⇒ 打开向导不炸渲染期。
    api.getAiAppDesignerCatalog.mockResolvedValue(CATALOG);
    // 同理：反解草稿的选择键也必须有完整形状（否则 `selections.metrics.map` 炸渲染期）。
    api.getAiAppDesignerSelections.mockResolvedValue(SELECTIONS);
    api.validateAiApplicationVersion.mockResolvedValue({
      valid: true,
      manifestDigest: "c".repeat(64),
      candidateDigest: "d".repeat(64),
      checkedAt: "2026-12-20",
      errors: [],
      warnings: [],
    });
    api.publishAiApplicationVersion.mockResolvedValue({ ...DETAIL, revision: 4 });
    api.grayAiApplicationVersion.mockResolvedValue({ ...DETAIL, revision: 4, grayVersionNo: 2 });
    api.withdrawAiApplicationGray.mockResolvedValue(DETAIL);
    api.disableAiApplication.mockResolvedValue({ ...DETAIL, status: "DISABLED", revision: 4 });
    api.enableAiApplication.mockResolvedValue({ ...DETAIL, revision: 4 });
    api.retireAiApplication.mockResolvedValue({ ...DETAIL, status: "RETIRED", revision: 4 });
    api.retireAiApplicationVersion.mockResolvedValue({ ...DETAIL, revision: 4 });
    api.rollbackAiApplication.mockResolvedValue({ ...DETAIL, revision: 4, activeVersionNo: 1 });
    api.getAiApplicationDiff.mockResolvedValue({
      fromVersionNo: 1,
      toVersionNo: 2,
      fromDigest: "a".repeat(64),
      toDigest: "c".repeat(64),
      changes: [{ path: "promptTemplates.items", before: [{ version: 1 }], after: [{ version: 2 }] }],
    } satisfies AiApplicationVersionDiff);
    api.getAiApplicationHistory.mockResolvedValue([
      { id: 9, eventType: "ai_application_updated", action: "published", actor: "p108-admin", createdAt: "2026-12-20T01:00:00+00:00", payload: {} },
    ]);
  });

  it("renders app cards with current version, owner and validation status", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("采购只读问答")).toBeInTheDocument());
    expect(screen.getByText(/p108-admin/)).toBeInTheDocument();
    expect(screen.getByText(/当前版本：1/)).toBeInTheDocument();
    expect(screen.getByText("通过")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "AI 应用管理" })).toBeInTheDocument();
  });

  it("renders empty state when no apps", async () => {
    api.listAiApplications.mockResolvedValue([]);
    renderPage();
    await waitFor(() => expect(screen.getByText("暂无 AI 应用")).toBeInTheDocument());
  });

  it("shows auth failure and timeout states", async () => {
    api.listAiApplications.mockRejectedValueOnce(
      Object.assign(new Error("forbidden"), { response: { status: 403 } }),
    );
    const { unmount } = renderPage();
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("无权访问应用管理"),
    );
    unmount();
    api.listAiApplications.mockRejectedValueOnce(
      Object.assign(new Error("timeout"), { code: "ECONNABORTED" }),
    );
    renderPage();
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("请求超时"),
    );
  });

  it("Q4-C04：403 时隐藏设计面入口（无新建按钮 / 模态 / 设计器），只显示拒绝与标题", async () => {
    api.listAiApplications.mockRejectedValueOnce(
      Object.assign(new Error("forbidden"), { response: { status: 403 } }),
    );
    renderPage();
    await waitFor(() =>
      expect(screen.getByTestId("ai-app-auth-denied")).toBeInTheDocument(),
    );
    expect(screen.queryByTestId("ai-app-designer-open")).toBeNull();
    expect(screen.queryByTestId("ai-app-designer")).toBeNull();
    expect(screen.queryByTestId("ai-app-page-intro")).toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "AI 应用管理" })).toBeInTheDocument();
  });

  it("shows validation errors with field path and fix entry in detail", async () => {
    renderPage();
    await selectDetail();
    // 默认选中 v1 校验通过；切换到 v2（校验失败）查看字段定位
    await userEvent.click(screen.getByTestId("ai-action-view-2"));
    await waitFor(() =>
      expect(
        within(screen.getByTestId("ai-validation-result")).getByText(
          /semanticRelease\.items\[0\]\.releaseId/,
        ),
      ).toBeInTheDocument(),
    );
    expect(
      within(screen.getByTestId("ai-validation-result")).getByText(
        /选择已发布语义版本/,
      ),
    ).toBeInTheDocument();
  });

  it("starts canary with audience and expectedRevision", async () => {
    api.getAiApplication.mockResolvedValue(READY_DETAIL);
    renderPage();
    await selectDetail();
    const detail = screen.getByTestId("ai-app-detail");
    const v2Row = within(detail).getByText("v2").closest("tr") as HTMLElement;
    await userEvent.click(within(v2Row).getByRole("button", { name: /灰\s*度/ }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(
      within(dialog).getByPlaceholderText("用户（逗号分隔）"),
      "p108-proc",
    );
    await userEvent.click(within(dialog).getByRole("button", { name: "确认灰度" }));
    await waitFor(() =>
      expect(api.grayAiApplicationVersion).toHaveBeenCalledWith(
        "procurement-readonly",
        2,
        { roles: [], userIds: ["p108-proc"], organizations: [] },
        3,
      ),
    );
  });

  it("publish conflict (409) shows conflict hint and refreshes", async () => {
    api.getAiApplication.mockResolvedValue(READY_DETAIL);
    api.publishAiApplicationVersion.mockRejectedValueOnce(
      Object.assign(new Error("conflict"), {
        response: { status: 409, data: { details: { code: "REVISION_CONFLICT" } } },
      }),
    );
    renderPage();
    await selectDetail();
    const detail = screen.getByTestId("ai-app-detail");
    const v2Row = within(detail).getByText("v2").closest("tr") as HTMLElement;
    await userEvent.click(within(v2Row).getByRole("button", { name: /发\s*布/ }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("修订号冲突"),
    );
    expect(screen.getByRole("alert")).toHaveTextContent("REVISION_CONFLICT");
    expect(api.getAiApplication.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("compares versions and lists field diffs", async () => {
    renderPage();
    await selectDetail();
    await userEvent.click(screen.getByTestId("ai-app-diff-open"));
    const dialog = await screen.findByRole("dialog");
    await waitFor(() =>
      expect(within(dialog).getByText(/promptTemplates\.items/)).toBeInTheDocument(),
    );
    expect(api.getAiApplicationDiff).toHaveBeenCalledWith("procurement-readonly", 1, 2);
  });

  it("loads operation history", async () => {
    renderPage();
    await selectDetail();
    await userEvent.click(screen.getByTestId("ai-app-history-open"));
    const dialog = await screen.findByRole("dialog");
    await waitFor(() => expect(within(dialog).getByText("发布")).toBeInTheDocument());
    expect(within(dialog).getByText("p108-admin")).toBeInTheDocument();
  });

  it("disables and retires application with expectedRevision", async () => {
    api.disableAiApplication.mockResolvedValue({ ...DETAIL, status: "DISABLED", revision: 4 });
    api.getAiApplication
      .mockResolvedValueOnce(DETAIL)
      .mockResolvedValue({ ...DETAIL, status: "DISABLED", revision: 4 });
    renderPage();
    await selectDetail();
    await userEvent.click(screen.getByTestId("ai-app-disable"));
    await waitFor(() =>
      expect(api.disableAiApplication).toHaveBeenCalledWith("procurement-readonly", 3),
    );
    await waitFor(() => expect(screen.getByTestId("ai-app-retire")).toBeInTheDocument());
    await userEvent.click(screen.getByTestId("ai-app-retire"));
    await waitFor(() =>
      expect(api.retireAiApplication).toHaveBeenCalledWith("procurement-readonly", 4),
    );
  });

  it("enables a disabled application", async () => {
    const disabledDetail: AiApplication = {
      ...DETAIL,
      status: "DISABLED",
      revision: 5,
      activeVersionNo: 2,
      versions: [
        DETAIL.versions[0],
        {
          ...DETAIL.versions[1],
          status: "PUBLISHED",
          validationStatus: "VALID",
          validatedDigest: "c".repeat(64),
        },
      ],
    };
    api.getAiApplication.mockResolvedValue(disabledDetail);
    api.enableAiApplication.mockResolvedValue({ ...disabledDetail, status: "ACTIVE", revision: 6 });
    renderPage();
    await selectDetail();
    await userEvent.click(screen.getByTestId("ai-app-enable"));
    await waitFor(() =>
      expect(api.enableAiApplication).toHaveBeenCalledWith("procurement-readonly", 5),
    );
  });

  it("应用非启用态时回退按钮前置禁用（后端必然 APP_NOT_ACTIVE）", async () => {
    const disabledDetail: AiApplication = {
      ...DETAIL,
      status: "DISABLED",
      revision: 5,
      activeVersionNo: 2,
      versions: [
        DETAIL.versions[0],
        {
          ...DETAIL.versions[1],
          status: "PUBLISHED",
          validationStatus: "VALID",
          validatedDigest: "c".repeat(64),
        },
      ],
    };
    api.getAiApplication.mockResolvedValue(disabledDetail);
    renderPage();
    await selectDetail();
    expect(screen.getByTestId("ai-action-rollback-1")).toBeDisabled();
  });

  it("rolls back to a published non-active version while the app is active", async () => {
    const activeDetail: AiApplication = {
      ...DETAIL,
      status: "ACTIVE",
      revision: 5,
      activeVersionNo: 2,
      versions: [
        DETAIL.versions[0],
        {
          ...DETAIL.versions[1],
          status: "PUBLISHED",
          validationStatus: "VALID",
          validatedDigest: "c".repeat(64),
        },
      ],
    };
    api.getAiApplication.mockResolvedValue(activeDetail);
    renderPage();
    await selectDetail();
    await userEvent.click(screen.getByTestId("ai-action-rollback-1"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "确认回退" }));
    await waitFor(() =>
      expect(api.rollbackAiApplication).toHaveBeenCalledWith("procurement-readonly", 1, 5),
    );
  });

  it("refresh button reloads both list and detail", async () => {
    renderPage();
    await selectDetail();
    const listCallsBefore = api.listAiApplications.mock.calls.length;
    const detailCallsBefore = api.getAiApplication.mock.calls.length;
    await userEvent.click(screen.getByTestId("ai-app-refresh"));
    await waitFor(() =>
      expect(api.listAiApplications.mock.calls.length).toBeGreaterThan(listCallsBefore),
    );
    await waitFor(() =>
      expect(api.getAiApplication.mock.calls.length).toBeGreaterThan(detailCallsBefore),
    );
  });

  it("keyboard accessible detail button activates via Enter", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByRole("button", { name: "查看详情" })).toBeInTheDocument());
    const button = screen.getByRole("button", { name: "查看详情" });
    button.focus();
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(screen.getByTestId("ai-app-detail")).toBeInTheDocument());
  });

  it("新建应用时一并维护负责人 / 组织范围（创建即写库）", async () => {
    api.createAiApplication.mockResolvedValue({ ...DETAIL, appKey: "new-app" });
    renderPage();
    await waitFor(() => expect(api.listAiApplications).toHaveBeenCalled());

    await userEvent.click(screen.getByTestId("ai-app-designer-open"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(
      within(dialog).getByTestId("ai-app-create-key"),
      "new-app",
    );
    await userEvent.type(
      within(dialog).getByTestId("ai-app-create-name"),
      "新应用",
    );

    // 负责人 / 组织范围是**选择项**（候选来自 users / organizations）
    await userEvent.click(
      within(dialog).getByRole("combobox", { name: "负责人" }),
    );
    await userEvent.click(
      await screen.findByText("采购A · p108-proc", {
        selector: ".ant-select-item-option-content",
      }),
    );

    await userEvent.click(
      within(dialog).getByRole("button", { name: "创建并进入向导" }),
    );

    await waitFor(() =>
      expect(api.createAiApplication).toHaveBeenCalledWith({
        appKey: "new-app",
        name: "新应用",
        owner: "p108-proc",
        organizationScope: null,
      }),
    );
  });

  it("卡片可打开设计器（已创建的应用也要能补维护负责人 / 组织范围）", async () => {
    api.getAiAppDesignerSelections.mockResolvedValue({
      releaseId: null,
      objectCodes: [],
      metrics: [],
      snapshotIds: [],
      modelConfigId: null,
      promptTemplateId: null,
      promptVersion: 1,
      promptContent: null,
      toolNames: [],
      allowedRoles: [],
      ruleCode: null,
      ruleVersion: null,
      queryKind: null,
      queryMetricCode: null,
      dataset: null,
      defaultAsOfDate: null,
      numeratorMetric: null,
      denominatorMetric: null,
      evaluationReportId: null,
      step: "BASIC",
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("采购只读问答")).toBeInTheDocument());

    await userEvent.click(
      screen.getByTestId("ai-app-open-designer-procurement-readonly"),
    );

    await waitFor(() =>
      expect(screen.getByTestId("ai-app-designer")).toBeInTheDocument(),
    );
  });

  it("zh-CN and en-US aiApplications dictionaries share identical keys", () => {
    const collect = (value: unknown, prefix = ""): string[] => {
      if (typeof value !== "object" || value === null) return [prefix];
      return Object.keys(value as Record<string, unknown>).flatMap((key) =>
        collect((value as Record<string, unknown>)[key], prefix ? `${prefix}.${key}` : key),
      );
    };
    expect(collect(enUS.aiApplications).sort()).toEqual(
      collect(zhDict.aiApplications).sort(),
    );
  });
});
