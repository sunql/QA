/** APP-01 · 设计器向导的**各步表单回调**补测。
 *
 * 既有 `AiAppDesignerWizard.test.tsx` 覆盖的是「渲染 / 目录加载 / 阻断推进 /
 * 保存草稿 / 恢复草稿 / 发布冲突」。本文件补的是**每一步的选择器回调**
 * （对象 / 指标 / 快照 / 模型 / 提示词 / 工具 / 角色 / 规则 / 查询类型 /
 * 数据集 / 基准日期 / 分子分母 / 评测报告）—— 这些回调**只写本地 selections**，
 * 断言落在「选完之后状态被更新」上。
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
  aiApplicationErrorCode: vi.fn(),
  isAiApplicationTimeout: () => false,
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
  rules: [
    { code: "RULE1", version: 3, name: "口径规则", status: "PUBLISHED", label: "RULE1@v3" },
    {
      code: "RULE_OLD",
      version: 2,
      name: "旧口径规则",
      status: "ARCHIVED",
      retired: true,
      label: "RULE_OLD@v2",
    },
    {
      code: "RULE_EXP",
      version: 1,
      name: "过期口径规则",
      status: "PUBLISHED",
      expired: true,
      label: "RULE_EXP@v1",
    },
  ],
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

function renderWizard() {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <App>
          <AiAppDesignerWizard
            appKey="app01-demo"
            app={BASE_APP}
            onClose={() => undefined}
            onSaved={() => undefined}
          />
        </App>
      </ConfigProvider>
    </I18nextProvider>,
  );
}

/** 推进到第 `index` 步（0 = BASIC）。每步推进前服务端校验必须通过。 */
async function goToStep(index: number): Promise<void> {
  for (let i = 0; i < index; i += 1) {
    fireEvent.click(screen.getByTestId("ai-designer-next"));
    await waitFor(() =>
      expect(api.previewAiAppDesignerManifest).toHaveBeenCalledTimes(i + 1),
    );
  }
}


/** 该 Select 已选中的条目数（选中项的 title 会与下拉选项重名 ⇒ 不用 title 断言）。 */
function selectedCount(testId: string): number {
  return screen
    .getByTestId(testId)
    .querySelectorAll(".ant-select-selection-item").length;
}

/** 打开指定 Select 并选中一个选项（按选项 title 精确匹配）。 */
async function pickOption(testId: string, optionTitle: string): Promise<void> {
  const root = screen.getByTestId(testId);
  const selector = root.querySelector(".ant-select-selector");
  if (!selector) throw new Error(`未找到下拉：${testId}`);
  await userEvent.click(selector);
  await userEvent.click(await screen.findByTitle(optionTitle));
}

describe("AiAppDesignerWizard · 各步表单回调", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getAiAppDesignerCatalog.mockResolvedValue(CATALOG);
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

  it("对象步：选中本体对象", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    await goToStep(1);

    await pickOption("ai-designer-objects", "PO · 采购订单");

    await waitFor(() =>
      expect(selectedCount("ai-designer-objects")).toBeGreaterThan(0),
    );
  });

  it("知识指标步：选中指标与知识快照", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    await goToStep(2);

    await pickOption("ai-designer-metrics", "M1@v1.0");
    await pickOption("ai-designer-snapshots", "s1");

    await waitFor(() =>
      expect(selectedCount("ai-designer-metrics")).toBeGreaterThan(0),
    );
    expect(selectedCount("ai-designer-snapshots")).toBeGreaterThan(0);
  });

  it("模型提示词步：选模型、填提示词模板 id 与提示词正文", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    await goToStep(3);

    await pickOption("ai-designer-model", "m");
    fireEvent.change(screen.getByTestId("ai-designer-prompt-id"), {
      target: { value: "p-1" },
    });
    fireEvent.change(screen.getByTestId("ai-designer-prompt"), {
      target: { value: "只读提示" },
    });

    await waitFor(() =>
      expect(
        (screen.getByTestId("ai-designer-prompt-id") as HTMLInputElement).value,
      ).toBe("p-1"),
    );
    expect(
      (screen.getByTestId("ai-designer-prompt") as HTMLTextAreaElement).value,
    ).toBe("只读提示");
  });

  it("工具步：选中获准工具", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    await goToStep(4);

    await pickOption("ai-designer-tools", "t@1");

    await waitFor(() =>
      expect(selectedCount("ai-designer-tools")).toBeGreaterThan(0),
    );
  });

  it("角色步：选角色并选规则；规则清空时回落为 null", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    await goToStep(5);

    await pickOption("ai-designer-roles", "R1");
    await pickOption("ai-designer-rules", "RULE1@v3");

    await waitFor(() =>
      expect(selectedCount("ai-designer-roles")).toBeGreaterThan(0),
    );
    expect(selectedCount("ai-designer-rules")).toBeGreaterThan(0);

    // 清空规则 ⇒ ruleCode / ruleVersion 回落为 null（分支覆盖）
    const clear = screen
      .getByTestId("ai-designer-rules")
      .querySelector(".ant-select-clear");
    expect(clear).toBeTruthy();
    fireEvent.mouseDown(clear as Element);

    await waitFor(() =>
      expect(selectedCount("ai-designer-rules")).toBe(0),
    );
  });

  it("角色步：退役 / 过期规则**不可选**（前端先禁用，不许填完才炸）", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    await goToStep(5);

    const selector = screen
      .getByTestId("ai-designer-rules")
      .querySelector(".ant-select-selector");
    if (!selector) throw new Error("未找到规则下拉");
    await userEvent.click(selector);

    // 退役项：保留原键（反查用）+ 中文说明（已退役 · 不可选）+ 禁用
    const retired = await screen.findByTitle("RULE_OLD@v2");
    expect(retired.textContent).toContain("已退役");
    expect(retired.textContent).toContain("不可选");
    expect(retired.className).toContain("ant-select-item-option-disabled");

    // 过期项：同理
    const expired = await screen.findByTitle("RULE_EXP@v1");
    expect(expired.textContent).toContain("已过期");
    expect(expired.textContent).toContain("不可选");
    expect(expired.className).toContain("ant-select-item-option-disabled");

    // 已发布的规则仍可选
    const live = await screen.findByTitle("RULE1@v3");
    expect(live.className).not.toContain("ant-select-item-option-disabled");
  });

  it("试运行评测步：选查询类型 / 数据集、填基准日期与评测报告", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    await goToStep(6);

    await pickOption("ai-designer-query-kind", "逾期未交行");
    await pickOption("ai-designer-dataset", "procurement_demo_v1");
    fireEvent.change(screen.getByTestId("ai-designer-as-of"), {
      target: { value: "2026-12-14" },
    });
    fireEvent.change(screen.getByTestId("ai-designer-eval-report"), {
      target: { value: "report-1" },
    });

    await waitFor(() =>
      expect(
        (screen.getByTestId("ai-designer-as-of") as HTMLInputElement).value,
      ).toBe("2026-12-14"),
    );
    expect(
      (screen.getByTestId("ai-designer-eval-report") as HTMLInputElement).value,
    ).toBe("report-1");
  });

  it("查询类型为比例聚合时才出现分子 / 分母输入框", async () => {
    renderWizard();
    await waitFor(() => expect(api.getAiAppDesignerCatalog).toHaveBeenCalled());
    await goToStep(6);

    // 非比例聚合 ⇒ 分子 / 分母不渲染
    expect(screen.queryByTestId("ai-designer-numerator")).toBeNull();

    await pickOption("ai-designer-query-kind", "比例聚合");

    await waitFor(() =>
      expect(screen.getByTestId("ai-designer-numerator")).toBeTruthy(),
    );
    fireEvent.change(screen.getByTestId("ai-designer-numerator"), {
      target: { value: "M_NUM" },
    });
    fireEvent.change(screen.getByTestId("ai-designer-denominator"), {
      target: { value: "M_DEN" },
    });

    await waitFor(() =>
      expect(
        (screen.getByTestId("ai-designer-numerator") as HTMLInputElement).value,
      ).toBe("M_NUM"),
    );
    expect(
      (screen.getByTestId("ai-designer-denominator") as HTMLInputElement).value,
    ).toBe("M_DEN");
  });
});
