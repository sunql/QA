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
}));

vi.mock("../../../api/aiApplications", () => api);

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

  it("失效资源阻断推进并展示字段级问题", async () => {
    api.previewAiAppDesignerManifest.mockResolvedValue(INVALID_RESULT);
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());

    await userEvent.click(screen.getByTestId("ai-designer-next"));

    await waitFor(() => expect(screen.getByTestId("ai-designer-issues")).toBeTruthy());
    expect(screen.getByText("tools.toolNames")).toBeTruthy();
    expect(screen.getByText("TOOL_DISABLED")).toBeTruthy();
    // 未推进（仍停在第 1 步）
    expect(screen.queryByTestId("ai-designer-tools")).toBeNull();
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
