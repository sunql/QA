/**
 * AI 应用管理 · **可用性**行为测试（规范《界面可用性与可理解性规范》）。
 *
 * 逐条核对交付前自检清单里**能用断言覆盖**的条目：
 * - ① 界面上没有一个裸英文枚举 / 状态码；
 * - ② 契约标识符旁有中文解释（内部键不直接示人）；
 * - ③ 页面顶部有中文说明（干什么 / 几步 / 副作用边界）；
 * - ④ 每个动作按钮有一句话说明（悬浮提示）；
 * - ⑤ 表格每列有说明（表头 tooltip）；
 * - ⑥ 每个输入项标了归属模块；
 * - ⑦ 前端禁用条件覆盖后端拒绝前提（禁用时给出「为什么」）；
 * - ⑧ 错误信息中文 + 可操作。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { i18n } from "../../../i18n";
import AiApplicationsPage from "../../../pages/AiApplicationsPage";
import type { AiApplication, AiApplicationSummary } from "../../../types/aiApplications";

const api = vi.hoisted(() => ({
  listAiApplications: vi.fn(),
  getAiApplication: vi.fn(),
  createAiApplication: vi.fn(),
  updateAiApplication: vi.fn(),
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
  getAiAppDesignerCatalog: vi.fn(),
  getAiAppDesignerSelections: vi.fn(),
  previewAiAppDesignerManifest: vi.fn(),
  saveAiAppDesignerDraft: vi.fn(),
  aiApplicationErrorStatus: (err: unknown) =>
    (err as { response?: { status?: number }; status?: number } | undefined)
      ?.response?.status ??
    (err as { status?: number } | undefined)?.status,
  aiApplicationErrorCode: (err: unknown) =>
    (err as { response?: { data?: { details?: { code?: string } } } } | undefined)
      ?.response?.data?.details?.code,
  isAiApplicationTimeout: () => false,
  aiApplicationValidationDetail: () => undefined,
  aiApplicationErrorIssues: () => [],
}));

vi.mock("../../../api/aiApplications", () => api);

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

const DIGEST_A = "a".repeat(64);
const DIGEST_C = "c".repeat(64);

const SUMMARY: AiApplicationSummary = {
  appKey: "procurement-readonly",
  name: "采购只读问答",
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
      manifestDigest: DIGEST_A,
      validationStatus: "VALID",
      validatedDigest: DIGEST_A,
      changeReason: "初始",
      createdTime: "2026-12-20T00:00:00+00:00",
      revision: 1,
    },
    {
      id: 2,
      versionNo: 2,
      status: "DRAFT",
      manifest: {},
      manifestDigest: DIGEST_C,
      validationStatus: "UNVALIDATED",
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

const CATALOG = {
  steps: [],
  queryKinds: ["OVERDUE_OPEN_LINES", "RATIO_AGGREGATE"],
  semanticReleases: [
    {
      releaseId: 1,
      version: "2026.12.1",
      manifestHash: "h",
      status: "ACTIVE",
      label: "2026.12.1（ACTIVE）",
    },
  ],
  objects: [],
  metrics: [],
  knowledgeSnapshots: [
    {
      snapshotId: "snap-abc123",
      itemCount: 12,
      snapshotDigest: "d",
      expired: false,
      label: "snap-abc123（12 条）",
    },
  ],
  modelConfigs: [
    {
      modelConfigId: 3,
      modelName: "deepseek-chat",
      provider: "deepseek",
      capabilityType: "chat",
      label: "deepseek-chat（chat）",
    },
  ],
  tools: [],
  roles: [],
  rules: [],
  datasets: [{ datasetKey: "procurement_demo_v1", label: "procurement_demo_v1" }],
};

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

describe("AI 应用管理 · 可用性", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listAiApplications.mockResolvedValue([SUMMARY]);
    api.getAiApplication.mockResolvedValue(DETAIL);
    api.getAiAppDesignerCatalog.mockResolvedValue(CATALOG);
    api.getAiAppDesignerSelections.mockResolvedValue(SELECTIONS);
    api.getAiApplicationHistory.mockResolvedValue([
      {
        id: 9,
        eventType: "ai_application_published",
        action: "published",
        actor: "p108-admin",
        createdAt: "2026-12-20T01:00:00+00:00",
        payload: {},
      },
    ]);
    api.previewAiAppDesignerManifest.mockResolvedValue({
      manifest: {},
      manifestDigest: DIGEST_A,
      candidateDigest: DIGEST_C,
      validation: {
        valid: true,
        manifestDigest: DIGEST_A,
        candidateDigest: DIGEST_C,
        checkedAt: "2026-12-20",
        errors: [],
        warnings: [],
      },
    });
    api.getAiApplicationDiff.mockResolvedValue({
      fromVersionNo: 1,
      toVersionNo: 2,
      fromDigest: DIGEST_A,
      toDigest: DIGEST_C,
      changes: [
        { path: "query.kind", before: "OLD", after: "RATIO_AGGREGATE" },
      ],
    });
  });

  // -------------------------------------------------------------------------
  // ③ 页面顶部中文说明
  // -------------------------------------------------------------------------
  it("副作用边界默认可见；用途与几步工作流收进「使用帮助」", async () => {
    renderPage();
    const intro = screen.getByTestId("ai-app-page-intro");
    expect(within(intro).getByText(/副作用边界/)).toBeInTheDocument();
    // 副作用边界必须说清「发布前只生成草稿、生效本体不变」
    expect(within(intro).getByText(/生效本体一个字都不变/)).toBeInTheDocument();
    // 长篇教程默认收起
    expect(screen.queryByText("这页是干什么的")).toBeNull();
    await userEvent.click(screen.getByTestId("ui02-ai-applications-help-trigger"));
    const help = await screen.findByTestId("ui02-ai-applications-help-content");
    expect(within(help).getByText("这页是干什么的")).toBeInTheDocument();
    expect(within(help).getByText(/几步工作流/)).toBeInTheDocument();
    expect(within(help).getByText(/「AI 应用」是一个容器/)).toBeInTheDocument();
  });

  // -------------------------------------------------------------------------
  // ① 界面上没有裸英文枚举
  // -------------------------------------------------------------------------
  it("卡片与详情里的状态 / 校验 / 授权主体都是中文标签", async () => {
    renderPage();
    await selectDetail();
    const detail = screen.getByTestId("ai-app-detail");
    // 版本状态：PUBLISHED / DRAFT ⇒ 已发布 / 草稿
    expect(within(detail).getByText("已发布")).toBeInTheDocument();
    expect(within(detail).getByText("草稿")).toBeInTheDocument();
    // 授权主体：ROLE ⇒ 角色（不再显示裸英文 ROLE）
    expect(within(detail).getByText(/角色 · P108_PROC_VIEWER/)).toBeInTheDocument();
    expect(within(detail).queryByText(/^ROLE/)).toBeNull();
    // 契约标识符仍保留原键（可反查接口）
    expect(within(detail).getByText("procurement-readonly")).toBeInTheDocument();
  });

  it("操作历史里的审计动作走中文标签", async () => {
    renderPage();
    await selectDetail();
    await userEvent.click(screen.getByTestId("ai-app-history-open"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getAllByText("发布").length).toBeGreaterThan(0);
    expect(within(dialog).queryByText("published")).toBeNull();
  });

  it("版本差异给出字段路径的中文解释并保留原键", async () => {
    renderPage();
    await selectDetail();
    await userEvent.click(screen.getByTestId("ai-app-diff-open"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/查询口径/)).toBeInTheDocument();
    expect(within(dialog).getByText(/query\.kind/)).toBeInTheDocument();
  });

  // -------------------------------------------------------------------------
  // ④⑤ 动作说明与列说明
  // -------------------------------------------------------------------------
  it("动作按钮带一句话说明（做什么 / 不可逆后果 / 冲突怎么办）", async () => {
    renderPage();
    await selectDetail();
    const validateHint = screen
      .getByTestId("ai-action-validate-2-wrap")
      .getAttribute("data-hint");
    expect(validateHint).toContain("校验");
    expect(validateHint).toContain("不改变线上流量");
    const retireHint = screen
      .getByTestId("ai-action-retire-2-wrap")
      .getAttribute("data-hint");
    expect(retireHint).toContain("退役");
  });

  it("版本列表每一列都有「这一列是什么」的说明", async () => {
    renderPage();
    await selectDetail();
    const detail = screen.getByTestId("ai-app-detail");
    const hints = Array.from(
      detail.querySelectorAll("[data-hint]"),
    ).map((node) => node.getAttribute("data-hint") ?? "");
    expect(hints.some((hint) => hint.includes("版本号"))).toBe(true);
    expect(hints.some((hint) => hint.includes("版本状态"))).toBe(true);
    expect(hints.some((hint) => hint.includes("校验状态"))).toBe(true);
    expect(hints.some((hint) => hint.includes("内容指纹"))).toBe(true);
    expect(hints.some((hint) => hint.includes("变更原因"))).toBe(true);
  });

  // -------------------------------------------------------------------------
  // ⑦ 前置禁用
  // -------------------------------------------------------------------------
  it("版本未通过校验时发布 / 灰度按钮前置禁用并说明原因", async () => {
    renderPage();
    await selectDetail();
    const publish = screen.getByTestId("ai-action-publish-2");
    expect(publish).toBeDisabled();
    // 禁用时必须说明「为什么」（= 后端的拒绝前提）
    expect(
      screen.getByTestId("ai-action-publish-2-wrap").getAttribute("data-hint"),
    ).toContain("校验");
  });

  it("应用非启用态时回退按钮前置禁用", async () => {
    api.getAiApplication.mockResolvedValue({ ...DETAIL, status: "DISABLED" });
    renderPage();
    await selectDetail();
    expect(screen.getByTestId("ai-action-rollback-1")).toBeDisabled();
  });

  // -------------------------------------------------------------------------
  // ⑥ 字段归属模块 + 留空的含义
  // -------------------------------------------------------------------------
  it("设计器每个输入项标了归属模块，且写明留空的含义", async () => {
    renderPage();
    await waitFor(() => expect(api.listAiApplications).toHaveBeenCalled());
    await userEvent.click(
      screen.getByTestId("ai-app-open-designer-procurement-readonly"),
    );
    await waitFor(() =>
      expect(screen.getByTestId("ai-designer-wizard")).toBeInTheDocument(),
    );
    // 顶部说明
    expect(screen.getByTestId("ai-designer-intro")).toBeInTheDocument();
    // 动作说明（保存草稿：做什么 / 幂等 / 不影响线上）
    const saveHint = screen
      .getByTestId("ai-designer-save")
      .getAttribute("data-hint");
    expect(saveHint).toContain("草稿");
    expect(saveHint).toContain("幂等");
    // 归属模块标注（第一步：应用元信息）
    const metaBlocks = document.querySelectorAll('[data-module="meta"]');
    expect(metaBlocks.length).toBeGreaterThan(0);
    expect(screen.getByText(/应用元信息 · 决定谁可见、谁负责/)).toBeInTheDocument();
    // 留空的含义写在字段旁
    expect(screen.getByTestId("ai-designer-owner-hint")).toHaveTextContent(
      "留空＝没人负责",
    );
    expect(screen.getByTestId("ai-designer-org-scope-hint")).toHaveTextContent(
      "留空＝全部组织",
    );
  });

  // -------------------------------------------------------------------------
  // ② 目录里的内部键不直接示人（可读描述 + 悬浮提示保留原键）
  // -------------------------------------------------------------------------
  it("知识快照等内部键不直接示人（原键留在悬浮提示里）", async () => {
    renderPage();
    await waitFor(() => expect(api.listAiApplications).toHaveBeenCalled());
    await userEvent.click(
      screen.getByTestId("ai-app-open-designer-procurement-readonly"),
    );
    await waitFor(() =>
      expect(screen.getByTestId("ai-designer-wizard")).toBeInTheDocument(),
    );
    // 推进到「知识及指标」步（BASIC → OBJECTS → KNOWLEDGE_METRICS）
    await userEvent.click(screen.getByTestId("ai-designer-next"));
    await waitFor(() =>
      expect(screen.getByTestId("ai-designer-objects")).toBeInTheDocument(),
    );
    await userEvent.click(screen.getByTestId("ai-designer-next"));
    await waitFor(() =>
      expect(screen.getByTestId("ai-designer-snapshots")).toBeInTheDocument(),
    );
    const selector = screen
      .getByTestId("ai-designer-snapshots")
      .querySelector(".ant-select-selector");
    await userEvent.click(selector as HTMLElement);
    await waitFor(() =>
      expect(document.querySelectorAll(".ant-select-item-option").length).toBeGreaterThan(0),
    );
    const options = Array.from(
      document.querySelectorAll(".ant-select-item-option"),
    );
    const texts = options.map((node) => node.textContent ?? "");
    // 可见文案是可读描述（内部键不示人）
    expect(texts.some((text) => text.includes("知识快照（12 条）"))).toBe(true);
    expect(texts.some((text) => text.includes("snap-abc123"))).toBe(false);
    // 原键留在悬浮提示里（可反查接口）
    expect(
      options.some((node) => (node.getAttribute("title") ?? "").includes("snap-abc123")),
    ).toBe(true);
  });

  // -------------------------------------------------------------------------
  // ⑦ 应用稳定键：格式非法时**前置禁用**（不点完才吃 422）
  // -------------------------------------------------------------------------
  it("新建应用时稳定键格式非法 ⇒ 提示并禁用创建按钮", async () => {
    renderPage();
    await waitFor(() => expect(api.listAiApplications).toHaveBeenCalled());
    await userEvent.click(screen.getByTestId("ai-app-designer-open"));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(
      within(dialog).getByTestId("ai-app-create-key"),
      "Bad-Key",
    );
    await userEvent.type(
      within(dialog).getByTestId("ai-app-create-name"),
      "新应用",
    );
    expect(
      within(dialog).getByTestId("ai-app-create-key-invalid"),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "创建并进入向导" }),
    ).toBeDisabled();
  });

  // -------------------------------------------------------------------------
  // ⑧ 错误信息中文 + 可操作
  // -------------------------------------------------------------------------
  it("业务错误码给出中文可操作说明", async () => {
    api.listAiApplications.mockRejectedValueOnce(
      Object.assign(new Error("boom"), {
        response: { status: 409, data: { details: { code: "REVISION_CONFLICT" } } },
      }),
    );
    renderPage();
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("修订号冲突"),
    );
    expect(screen.getByRole("alert")).toHaveTextContent("刷新");
  });
});
