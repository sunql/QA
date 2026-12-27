/** APP-01 · 低代码应用设计器（八步向导）前端分支测试。
 *
 * 覆盖：八步渲染 / 目录加载 / 失效资源阻断推进 / 推进成功 / 保存草稿 /
 * 恢复已存草稿（步骤恢复）/ 发布冲突提示。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { i18n } from "../../../i18n";
import AiAppDesignerWizard from "../AiAppDesignerWizard";
import type {
  AiAppDesignerCatalog,
  AiApplication,
  AiApplicationVersion,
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
  getAiAppDesignerCatalog: vi.fn(),
  getAiAppDesignerSelections: vi.fn(),
  previewAiAppDesignerManifest: vi.fn(),
  saveAiAppDesignerDraft: vi.fn(),
  validateAiApplicationVersion: vi.fn(),
  getAiApplication: vi.fn(),
  publishAiApplicationVersion: vi.fn(),
  updateAiApplication: vi.fn(),
  aiApplicationErrorIssues: (err: unknown) => {
    const raw = (err as { details?: { errors?: unknown } } | undefined)?.details?.errors;
    return Array.isArray(raw) ? raw : [];
  },
  aiApplicationValidationDetail: (err: unknown) => {
    const raw = (err as { details?: { errors?: unknown } } | undefined)?.details?.errors;
    if (!Array.isArray(raw)) return undefined;
    return raw
      .map((item) => {
        const entry = item as { field?: string; message?: string };
        return `${entry.field ?? ""}: ${entry.message ?? ""}`;
      })
      .join("; ");
  },
}));

vi.mock("../../../api/aiApplications", () => api);

// 负责人 / 组织范围候选项（需求 1）：候选来自 users / organizations，不是自由文本。
vi.mock("../../../api/users", () => ({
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

vi.mock("../../../api/organizations", () => ({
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

const CATALOG: AiAppDesignerCatalog = {
  steps: [
    "BASIC",
    "OBJECTS",
    "KNOWLEDGE_METRICS",
    "MODEL_PROMPT",
    "TOOLS",
    "ROLES",
    "TRIAL_EVAL",
    "PUBLISH",
  ],
  queryKinds: ["OVERDUE_OPEN_LINES", "RATIO_AGGREGATE"],
  semanticReleases: [
    { releaseId: 1, version: "2026.12.1", manifestHash: "h", status: "ACTIVE", label: "2026.12.1" },
  ],
  objects: [
    { objectCode: "PO", name: "采购订单", version: 1, domain: "PROCUREMENT", label: "PO · 采购订单" },
  ],
  metrics: [
    { metricCode: "M1", version: "v1.0", name: "逾期行数", unit: "件", label: "M1@v1.0" },
  ],
  knowledgeSnapshots: [
    { snapshotId: "s1", itemCount: 2, snapshotDigest: "d", expired: false, label: "s1" },
  ],
  modelConfigs: [
    { modelConfigId: 3, modelName: "m", provider: "deepseek", capabilityType: "chat", label: "m" },
  ],
  tools: [{ name: "pending_delivery_query", version: 1, description: null, label: "t@1" }],
  roles: [{ roleCode: "R1", name: "采购查看", label: "R1" }],
  rules: [],
  datasets: [{ datasetKey: "procurement_demo_v1", label: "procurement_demo_v1" }],
};

const VALID_RESULT = {
  manifest: { schemaVersion: "ai-app-manifest/v1" },
  manifestDigest: "a".repeat(64),
  candidateDigest: "b".repeat(64),
  validation: {
    valid: true,
    manifestDigest: "a".repeat(64),
    candidateDigest: "b".repeat(64),
    checkedAt: "2026-12-24T00:00:00+00:00",
    errors: [],
    warnings: [],
  },
};

const INVALID_RESULT = {
  ...VALID_RESULT,
  validation: {
    ...VALID_RESULT.validation,
    valid: false,
    errors: [
      {
        field: "tools.toolNames",
        reason: "TOOL_DISABLED",
        message: "工具 pending_delivery_query 已禁用",
        fixEntry: "启用该工具或从清单移除",
      },
    ],
  },
};

const BASE_APP: AiApplication = {
  appKey: "app01-demo",
  name: "APP-01 演示",
  description: null,
  organizationScope: null,
  owner: "admin",
  status: "ACTIVE",
  disabledReason: null,
  retiredReason: null,
  revision: 1,
  activeVersionNo: null,
  grayVersionNo: null,
  grayAudience: null,
  latestVersionNo: 1,
  latestValidationStatus: "UNVALIDATED",
  createdTime: "2026-12-24T00:00:00+00:00",
  updatedTime: null,
  versions: [],
  grants: [],
};

function renderWizard(app: AiApplication | null = BASE_APP) {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <App>
          <AiAppDesignerWizard
            appKey="app01-demo"
            app={app}
            onClose={() => undefined}
            onSaved={() => undefined}
          />
        </App>
      </ConfigProvider>
    </I18nextProvider>,
  );
}

describe("AiAppDesignerWizard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getAiAppDesignerCatalog.mockResolvedValue(CATALOG);
    api.getAiAppDesignerSelections.mockResolvedValue({
      releaseId: 1,
      objectCodes: ["PO"],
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
    api.previewAiAppDesignerManifest.mockResolvedValue(VALID_RESULT);
    api.saveAiAppDesignerDraft.mockResolvedValue({
      id: 1,
      versionNo: 1,
      parentVersionId: null,
      status: "DRAFT",
      manifest: {},
      manifestDigest: "a".repeat(64),
      validationStatus: "UNVALIDATED",
      revision: 1,
      createdTime: "2026-12-24T00:00:00+00:00",
    } as AiApplicationVersion);
  });

  it("渲染八步向导并加载获准资源目录", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    expect(screen.getByTestId("ai-designer-wizard")).toBeTruthy();
    expect(screen.getByText("基本信息")).toBeTruthy();
    expect(screen.getByText("发布")).toBeTruthy();
  });

  it("目录 / 选择键载荷缺字段或为空时不炸渲染期（2026-12-26 CI 红回归）", async () => {
    // ⚠️ 回归来源：`getAiAppDesignerCatalog()` 返回 undefined 时，此前直接
    // `catalog.semanticReleases.map(...)` ⇒ 渲染期 TypeError ⇒ unhandled error
    // ⇒ vitest 退出码 1 ⇒ CI 红（测试用例本身却「全绿」）。
    api.getAiAppDesignerCatalog.mockResolvedValue(undefined);
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    expect(screen.getByTestId("ai-designer-wizard")).toBeTruthy();

    // 部分载荷（只给一个数组）同样不得崩。
    api.getAiAppDesignerCatalog.mockResolvedValue({ semanticReleases: [] });
    renderWizard();
    await waitFor(() => expect(screen.getAllByTestId("ai-designer-wizard").length).toBeGreaterThan(0));
  });

  // ⚠ 回归（2026-12-26 用户实测）：恢复草稿后回传后端 ⇒
  // 422「selections.appKey / versionNo / selections: Extra inputs are not permitted」
  // ⇒ 后端 `AiAppDesignerSelections` 是 `extra="forbid"` ⇒
  // **请求体里绝不能出现选择键之外的键**（响应信封的三个键就是元凶）。
  it("恢复草稿后回传的 selections 不含任何多余键（后端 extra=forbid）", async () => {
    const draftApp: AiApplication = {
      ...BASE_APP,
      versions: [
        {
          id: 1,
          versionNo: 1,
          status: "DRAFT",
          manifest: {},
          manifestDigest: "a".repeat(64),
          validationStatus: "UNVALIDATED",
          revision: 1,
          createdTime: "2026-12-24T00:00:00+00:00",
        },
      ],
    };
    // ⚠ 故意返回**信封**（后端真实形状）
    api.getAiAppDesignerSelections.mockResolvedValue({
      appKey: "app01-demo",
      versionNo: 1,
      selections: { queryKind: "OVERDUE_OPEN_LINES", objectCodes: ["PO"] },
    } as never);
    api.previewAiAppDesignerManifest.mockResolvedValue(VALID_RESULT);

    renderWizard(draftApp);
    await waitFor(() => {
      expect(api.getAiAppDesignerSelections).toHaveBeenCalled();
    });

    // 点「下一步」⇒ 预览请求体里不得出现 appKey / versionNo / selections
    const nextButton = screen.getByRole("button", { name: /下\s*一\s*步/ });
    fireEvent.click(nextButton);

    await waitFor(() => {
      expect(api.previewAiAppDesignerManifest).toHaveBeenCalled();
    });
    // 预览客户端签名：(appKey, selections) ⇒ 第二个参数就是**选择键本体**
    const sent = api.previewAiAppDesignerManifest.mock.calls[0][1] as Record<
      string,
      unknown
    >;
    expect(sent).toBeTruthy();
    expect(Object.keys(sent).sort()).toEqual(
      [
        "allowedRoles",
        "dataset",
        "defaultAsOfDate",
        "denominatorMetric",
        "evaluationReportId",
        "metrics",
        "modelConfigId",
        "numeratorMetric",
        "objectCodes",
        "promptContent",
        "promptTemplateId",
        "promptVersion",
        "queryKind",
        "queryMetricCode",
        "releaseId",
        "ruleCode",
        "ruleVersion",
        "snapshotIds",
        "step",
        "toolNames",
      ].sort(),
    );
  });

  it("草稿反解的选择键为 undefined / 缺数组时不炸渲染期", async () => {
    // 同类缺陷的另一处：`selections.metrics.map(...)`（见 normalizeSelections 注释）。
    // ⚠️ 必须给一个**含 DRAFT 版本**的应用，否则 restoreDraft 直接早退、根本不会调反解。
    const draftApp: AiApplication = {
      ...BASE_APP,
      versions: [
        {
          id: 1,
          versionNo: 1,
          status: "DRAFT",
          manifest: {},
          manifestDigest: "a".repeat(64),
          validationStatus: "UNVALIDATED",
          revision: 1,
          createdTime: "2026-12-24T00:00:00+00:00",
        },
      ],
    };
    api.getAiAppDesignerSelections.mockResolvedValue(undefined);
    renderWizard(draftApp);
    await waitFor(() => expect(api.getAiAppDesignerSelections).toHaveBeenCalled());
    expect(screen.getByTestId("ai-designer-wizard")).toBeTruthy();
  });

  it("失效资源阻断推进并展示字段级问题", async () => {
    api.previewAiAppDesignerManifest.mockResolvedValue(INVALID_RESULT);
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());

    await userEvent.click(screen.getByTestId("ai-designer-next"));

    await waitFor(() => expect(screen.getByTestId("ai-designer-issues")).toBeTruthy());
    expect(screen.getAllByText(/tools\.toolNames/).length).toBeGreaterThan(0);
    expect(screen.getByText(/TOOL_DISABLED/)).toBeTruthy();
    // 未推进（仍停在第 1 步 ⇒ **第 2 步**的内容不得出现）
    expect(screen.queryByTestId("ai-designer-objects")).toBeNull();
  });

  it("校验通过时可推进到下一步", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    await userEvent.click(screen.getByTestId("ai-designer-next"));
    await waitFor(() => expect(screen.getByTestId("ai-designer-objects")).toBeTruthy());
  });

  it("保存草稿提交选择键与当前步骤", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    await userEvent.click(screen.getByTestId("ai-designer-save"));
    await waitFor(() => expect(api.saveAiAppDesignerDraft).toHaveBeenCalled());
    const [appKey, selections] = api.saveAiAppDesignerDraft.mock.calls[0];
    expect(appKey).toBe("app01-demo");
    expect(selections.step).toBe("BASIC");
  });

  it("恢复已存草稿的选择与步骤", async () => {
    api.getAiAppDesignerSelections.mockResolvedValue({
      releaseId: 1,
      objectCodes: ["PO"],
      metrics: [{ metricCode: "M1", version: "v1.0" }],
      snapshotIds: ["s1"],
      modelConfigId: 3,
      promptTemplateId: "p1",
      promptVersion: 1,
      promptContent: "只读提示",
      toolNames: ["pending_delivery_query"],
      allowedRoles: ["R1"],
      ruleCode: null,
      ruleVersion: null,
      queryKind: "OVERDUE_OPEN_LINES",
      queryMetricCode: null,
      dataset: "procurement_demo_v1",
      defaultAsOfDate: "2026-12-14",
      numeratorMetric: null,
      denominatorMetric: null,
      evaluationReportId: null,
      step: "TOOLS",
    });
    const app: AiApplication = {
      ...BASE_APP,
      versions: [
        {
          id: 1,
          versionNo: 1,
          parentVersionId: null,
          status: "DRAFT",
          manifest: {},
          manifestDigest: "a".repeat(64),
          validationStatus: "UNVALIDATED",
          revision: 1,
          createdTime: "2026-12-24T00:00:00+00:00",
        },
      ],
    };
    renderWizard(app);
    await waitFor(() =>
      expect(api.getAiAppDesignerSelections).toHaveBeenCalledWith(
        "app01-demo",
        1,
      ),
    );
    await waitFor(() => expect(screen.getByTestId("ai-designer-tools")).toBeTruthy());
  });

  it("待维护项（INCOMPLETE）放行并展示清单，硬错误（INVALID）阻断", async () => {
    api.previewAiAppDesignerManifest.mockResolvedValue({
      ...VALID_RESULT,
      validation: {
        ...VALID_RESULT.validation,
        valid: false,
        errors: [
          {
            field: "query.kind",
            reason: "QUERY_INVALID",
            message: "未选择查询口径",
            fixEntry: "在向导第 7 步选择查询类型",
            severity: "INCOMPLETE",
          },
        ],
      },
    });
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());

    await userEvent.click(screen.getByTestId("ai-designer-next"));

    // 待维护 ⇒ **放行**（进入第 2 步），但清单仍然可见
    await waitFor(() => expect(screen.getByTestId("ai-designer-objects")).toBeTruthy());
    expect(screen.getByTestId("ai-designer-issues")).toBeTruthy();
    expect(screen.getByText(/query\.kind/)).toBeTruthy();
    expect(screen.getAllByText("待维护").length).toBeGreaterThan(0);
  });

  it("预览 200 但含硬错误（INVALID）时阻断推进", async () => {
    api.previewAiAppDesignerManifest.mockResolvedValue({
      ...VALID_RESULT,
      validation: {
        ...VALID_RESULT.validation,
        valid: false,
        errors: [
          {
            field: "tools.toolNames",
            reason: "TOOL_DISABLED",
            message: "工具 pending_delivery_query 已禁用",
            fixEntry: "启用该工具或从清单移除",
            severity: "INVALID",
          },
        ],
      },
    });
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());

    await userEvent.click(screen.getByTestId("ai-designer-next"));

    await waitFor(() => expect(screen.getByTestId("ai-designer-issues")).toBeTruthy());
    expect(screen.getAllByText(/tools\.toolNames/).length).toBeGreaterThan(0);
    // **硬错误 ⇒ 阻断**（不得进入第 2 步）
    expect(screen.queryByTestId("ai-designer-objects")).toBeNull();
  });

  it("预览 422 时用 details.errors 展示字段级清单并阻断推进", async () => {
    const failure = Object.assign(new Error("设计器配置不合法"), {
      status: 422,
      details: {
        errors: [
          {
            field: "tools.toolNames",
            reason: "TOOL_DISABLED",
            message: "工具 pending_delivery_query 已禁用",
            fixEntry: "启用该工具或从清单移除",
            severity: "INVALID",
          },
        ],
      },
    });
    api.previewAiAppDesignerManifest.mockRejectedValue(failure);
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());

    await userEvent.click(screen.getByTestId("ai-designer-next"));

    await waitFor(() => expect(screen.getByTestId("ai-designer-issues")).toBeTruthy());
    expect(screen.getAllByText(/tools\.toolNames/).length).toBeGreaterThan(0);
    expect(screen.getByText(/TOOL_DISABLED/)).toBeTruthy();
    // 未推进（仍停在第 1 步）
    expect(screen.queryByTestId("ai-designer-objects")).toBeNull();
  });

  it("第一步维护负责人 / 组织范围（走更新端点，非自由文本）", async () => {
    api.updateAiApplication.mockResolvedValue({
      ...BASE_APP,
      owner: "p108-proc",
      organizationScope: "PLANT",
    });
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());

    expect(screen.getByTestId("ai-designer-owner")).toBeTruthy();
    expect(screen.getByTestId("ai-designer-org-scope")).toBeTruthy();

    await userEvent.click(screen.getByRole("combobox", { name: "负责人" }));
    const option = await screen.findByText("采购A · p108-proc", {
      selector: ".ant-select-item-option-content",
    });
    await userEvent.click(option);

    await waitFor(() =>
      expect(api.updateAiApplication).toHaveBeenCalledWith("app01-demo", {
        owner: "p108-proc",
        // 乐观锁：带上应用当前修订号
        expectedRevision: BASE_APP.revision,
      }),
    );
  });

  it("发布冲突时提示刷新", async () => {
    const conflict = Object.assign(new Error("conflict"), {
      response: { status: 409, data: { details: { code: "REVISION_CONFLICT" } } },
    });
    api.validateAiApplicationVersion.mockResolvedValue({
      ...VALID_RESULT.validation,
    });
    api.getAiApplication.mockResolvedValue({ ...BASE_APP, revision: 7 });
    api.publishAiApplicationVersion.mockRejectedValue(conflict);

    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());

    // 逐步推进到最后一步（校验始终通过）
    for (let index = 0; index < 7; index += 1) {
      const next = screen.getByTestId("ai-designer-next");
      fireEvent.click(next);
      await waitFor(() =>
        expect(api.previewAiAppDesignerManifest).toHaveBeenCalledTimes(index + 1),
      );
    }
    await waitFor(() => expect(screen.getByTestId("ai-designer-publish")).toBeTruthy());

    await userEvent.click(screen.getByTestId("ai-designer-publish"));

    await waitFor(() => expect(api.publishAiApplicationVersion).toHaveBeenCalled());
    await waitFor(() =>
      expect(screen.getByText(/修订号冲突/)).toBeTruthy(),
    );
  });
});
