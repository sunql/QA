/** APP-01 · 低代码应用设计器（八步向导）。
 *
 * 八步：基本信息 → 本体对象 → 知识及指标 → 模型提示词 → 获准工具 → 角色 →
 * 试运行评测 → 发布。
 *
 * 边界（任务书硬约束）：
 * - **只能从获准目录里选**（服务端只列已发布 / 已启用 / 只读白名单资源）；
 * - **不提供连接串 / SQL / 脚本 / 未批准工具的录入位**；
 * - 「下一步」由服务端推导清单并校验，失效项按字段定位并**阻断**推进；
 * - 重复保存幂等（服务端同配置不新建版本）。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Empty,
  Input,
  Select,
  Space,
  Steps,
  Typography,
} from "antd";
import { useTranslation } from "../../i18n";
import {
  aiApplicationErrorCode,
  aiApplicationErrorIssues,
  aiApplicationErrorStatus,
  getAiAppDesignerCatalog,
  getAiAppDesignerSelections,
  getAiApplication,
  isAiApplicationTimeout,
  previewAiAppDesignerManifest,
  publishAiApplicationVersion,
  saveAiAppDesignerDraft,
  updateAiApplication,
  validateAiApplicationVersion,
  aiApplicationValidationDetail,
} from "../../api/aiApplications";
import AiAppDesignerIssueList from "./AiAppDesignerIssueList";
import AiAppOwnerScopeFields from "./AiAppOwnerScopeFields";
import type {
  AiAppDesignerCatalog,
  AiAppDesignerManifest,
  AiAppDesignerSelections,
  AiApplication,
  AiApplicationValidationIssue,
  AiApplicationVersion,
} from "../../types/aiApplications";

const STEPS = [
  "BASIC",
  "OBJECTS",
  "KNOWLEDGE_METRICS",
  "MODEL_PROMPT",
  "TOOLS",
  "ROLES",
  "TRIAL_EVAL",
  "PUBLISH",
] as const;

const EMPTY_SELECTIONS: AiAppDesignerSelections = {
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

export interface AiAppDesignerWizardProps {
  appKey: string;
  app: AiApplication | null;
  onClose: () => void;
  onSaved: (version: AiApplicationVersion) => void;
  /** 负责人 / 组织范围被维护后回调（页面据此刷新详情与卡片）。 */
  onApplicationUpdated?: (app: AiApplication) => void;
}

interface NoticeState {
  type: "success" | "warning" | "error";
  text: string;
}

function stepIndex(step: string | null | undefined): number {
  const index = STEPS.indexOf((step ?? "BASIC") as (typeof STEPS)[number]);
  return index < 0 ? 0 : index;
}

/**
 * 目录载荷的**防御性归一**。
 *
 * ⚠️ 为什么必须归一（2026-12-26 CI 实证）：`getAiAppDesignerCatalog()` 返回
 * `undefined` / 字段缺失时，此前直接 `catalog.semanticReleases.map(...)`
 * ⇒ **渲染期 TypeError ⇒ 整页白屏**（且 vitest 记为 unhandled error ⇒ CI 红）。
 * 归一后：缺字段 ⇒ 空数组 ⇒ 选择项为空、页面其余部分照常可用。
 */
function normalizeCatalog(raw: unknown): AiAppDesignerCatalog | null {
  if (typeof raw !== "object" || raw === null) return null;
  const value = raw as Partial<AiAppDesignerCatalog>;
  return {
    ...(value as AiAppDesignerCatalog),
    steps: value.steps ?? [],
    queryKinds: value.queryKinds ?? [],
    semanticReleases: value.semanticReleases ?? [],
    objects: value.objects ?? [],
    metrics: value.metrics ?? [],
    knowledgeSnapshots: value.knowledgeSnapshots ?? [],
    modelConfigs: value.modelConfigs ?? [],
    tools: value.tools ?? [],
    roles: value.roles ?? [],
    rules: value.rules ?? [],
    datasets: value.datasets ?? [],
  };
}

/**
 * 选择键载荷的**防御性归一**（与 {@link normalizeCatalog} 同理）。
 *
 * ⚠️ 反解草稿返回 `undefined` / 缺数组字段时，此前直接 `selections.metrics.map(...)`
 * ⇒ 同样渲染期 TypeError ⇒ 整页白屏。归一后：缺字段 ⇒ 用空选择键兜底。
 */
function normalizeSelections(raw: unknown): AiAppDesignerSelections {
  const value = (
    typeof raw === "object" && raw !== null ? raw : {}
  ) as Partial<AiAppDesignerSelections>;
  // ⚠️ **逐字段白名单**（不是展开）：后端 `AiAppDesignerSelections` 是
  // `extra="forbid"` ⇒ **多一个键就是 422**（2026-12-26 用户实测：
  // 「selections.appKey / versionNo / selections: Extra inputs are not permitted」
  // —— 那是响应信封的三个键被当成了选择键）。
  // ⇒ 只取已知字段 ⇒ 任何多余键都不可能漏进后续请求体。
  return {
    releaseId: value.releaseId ?? null,
    objectCodes: Array.isArray(value.objectCodes) ? value.objectCodes : [],
    metrics: Array.isArray(value.metrics) ? value.metrics : [],
    snapshotIds: Array.isArray(value.snapshotIds) ? value.snapshotIds : [],
    modelConfigId: value.modelConfigId ?? null,
    promptTemplateId: value.promptTemplateId ?? null,
    promptVersion: value.promptVersion ?? 1,
    promptContent: value.promptContent ?? null,
    toolNames: Array.isArray(value.toolNames) ? value.toolNames : [],
    allowedRoles: Array.isArray(value.allowedRoles) ? value.allowedRoles : [],
    ruleCode: value.ruleCode ?? null,
    ruleVersion: value.ruleVersion ?? null,
    queryKind: value.queryKind ?? null,
    queryMetricCode: value.queryMetricCode ?? null,
    dataset: value.dataset ?? null,
    defaultAsOfDate: value.defaultAsOfDate ?? null,
    numeratorMetric: value.numeratorMetric ?? null,
    denominatorMetric: value.denominatorMetric ?? null,
    evaluationReportId: value.evaluationReportId ?? null,
    step: value.step ?? "BASIC",
  };
}

/** 问题严重度：``INCOMPLETE`` = 待维护（还没填，不阻断推进）；其余 = 硬错误。 */
const SEVERITY_INCOMPLETE = "INCOMPLETE";

function isPendingIssue(issue: AiApplicationValidationIssue): boolean {
  return (issue.severity ?? "INVALID") === SEVERITY_INCOMPLETE;
}

export default function AiAppDesignerWizard({
  appKey,
  app,
  onClose,
  onSaved,
  onApplicationUpdated,
}: AiAppDesignerWizardProps) {
  const { t } = useTranslation();
  const [catalog, setCatalog] = useState<AiAppDesignerCatalog | null>(null);
  const [selections, setSelections] = useState<AiAppDesignerSelections>(EMPTY_SELECTIONS);
  const [step, setStep] = useState(0);
  const [manifest, setManifest] = useState<AiAppDesignerManifest | null>(null);
  const [draftVersionNo, setDraftVersionNo] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<NoticeState | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  // 问题清单：**预览 200** 用 validation.errors；**预览 422** 用 details.errors
  // ⇒ 「见下方问题清单」在任何一种失败形态下都不再空白。
  const [issues, setIssues] = useState<AiApplicationValidationIssue[]>([]);
  const [owner, setOwner] = useState<string | null>(null);
  const [organizationScope, setOrganizationScope] = useState<string | null>(null);

  const describeError = useCallback(
    (err: unknown): string => {
      if (isAiApplicationTimeout(err)) return t("aiApplications.timeout");
      if (aiApplicationErrorStatus(err) === 403) return t("aiApplications.authFailed");
      const status = aiApplicationErrorStatus(err);
      // ⚠️ 422 必须**带出校验详情**（哪个字段、为什么）：只显示「HTTP 422」
      // ⇒ 用户无从定位（此前线上表现就是「Failed to load resource」）。
      if (status === 422) {
        const validation = aiApplicationValidationDetail(err);
        // ⚠️ 兜底用错误文案（``normalizeError`` 已把响应体顶层 error 放进 message）
        const fallback = err instanceof Error && err.message ? err.message : "";
        return t("aiApplications.loadFailed", {
          detail: validation
            ? `HTTP 422 ${validation}`
            : fallback
              ? `HTTP 422 ${fallback}`
              : "HTTP 422",
        });
      }
      return t("aiApplications.loadFailed", {
        detail: status !== undefined ? `HTTP ${status}` : String(err),
      });
    },
    [t],
  );

  const loadCatalog = useCallback(async (): Promise<void> => {
    setLoadError(null);
    try {
      setCatalog(normalizeCatalog(await getAiAppDesignerCatalog()));
    } catch (err: unknown) {
      setLoadError(describeError(err));
    }
  }, [describeError]);

  const restoreDraft = useCallback(async (): Promise<void> => {
    const draft = app?.versions.find((item) => item.status === "DRAFT");
    if (!draft) return;
    try {
      const restored = await getAiAppDesignerSelections(appKey, draft.versionNo);
      setSelections(normalizeSelections(restored));
      setStep(stepIndex(restored.step));
      setDraftVersionNo(draft.versionNo);
    } catch (err: unknown) {
      setLoadError(describeError(err));
    }
  }, [app, appKey, describeError]);

  useEffect(() => {
    void loadCatalog();
    void restoreDraft();
  }, [loadCatalog, restoreDraft]);

  // 负责人 / 组织范围初值取自应用记录（向导是**编辑草稿**，不是新建应用）。
  useEffect(() => {
    if (app === null) return;
    setOwner(app.owner ?? null);
    setOrganizationScope(app.organizationScope ?? null);
  }, [app]);

  const patch = useCallback(
    (changes: Partial<AiAppDesignerSelections>): void => {
      setSelections((prev) => ({ ...prev, ...changes }));
    },
    [],
  );

  const currentStepCode = STEPS[step];

  const withStep = useCallback(
    (next: AiAppDesignerSelections): AiAppDesignerSelections => ({
      ...next,
      step: currentStepCode,
    }),
    [currentStepCode],
  );

  // ⚠️ **四态返回**（此前是 boolean）：只有**服务端校验不通过**才算「资源失效」；
  // 请求失败（422/网络/鉴权）必须让调用方**不要**覆盖真实错误提示
  // —— 此前 422 被 catch 后返回 false，再被 handleNext 覆盖成「存在失效资源」
  // ⇒ **真实原因（哪个字段、为什么）被完全掩盖**，且 manifest 为 null
  // ⇒ 下方问题清单区块也不渲染 ⇒ 用户只看到一句误导提示。
  //
  // APP-01 需求 2 再分两档：**待维护（INCOMPLETE）放行**（只提示），
  // **硬错误（INVALID）阻断**（展示清单）。
  type PreviewOutcome = "ok" | "pending" | "invalid" | "failed";
  interface PreviewResult {
    outcome: PreviewOutcome;
    pendingCount: number;
  }

  const runPreview = useCallback(async (): Promise<PreviewResult> => {
    setBusy(true);
    setNotice(null);
    setConflict(null);
    // ⚠️ 先清空上一轮清单：否则本轮失败时屏幕上留的是**过期**问题（与真实原因矛盾）
    setIssues([]);
    try {
      const result = await previewAiAppDesignerManifest(
        appKey,
        withStep(selections),
      );
      setManifest(result);
      const found = result.validation.errors ?? [];
      setIssues(found);
      const hardErrors = found.filter((issue) => !isPendingIssue(issue));
      if (hardErrors.length > 0) return { outcome: "invalid", pendingCount: 0 };
      const pendingCount = found.length;
      return { outcome: pendingCount > 0 ? "pending" : "ok", pendingCount };
    } catch (err: unknown) {
      if (aiApplicationErrorStatus(err) === 409) {
        setConflict(
          `${t("aiApplications.conflictTitle")}：${t("aiApplications.conflictHint")}`,
        );
        return { outcome: "failed", pendingCount: 0 };
      }
      // 422 等失败：把字段级清单取出来展示（否则用户只看到一句「HTTP 422」）
      const found = aiApplicationErrorIssues(err);
      if (found.length > 0) setIssues(found);
      setNotice({ type: "error", text: describeError(err) });
      return { outcome: "failed", pendingCount: 0 };
    } finally {
      setBusy(false);
    }
  }, [appKey, describeError, selections, t, withStep]);

  const handleNext = useCallback(async (): Promise<void> => {
    if (step >= STEPS.length - 1) return;
    const { outcome, pendingCount } = await runPreview();
    if (outcome === "invalid") {
      setNotice({
        type: "warning",
        text: t("aiApplications.designer.blockedByInvalidResource"),
      });
      return;
    }
    if (outcome === "failed") {
      // 请求失败（422 / 网络 / 鉴权）：**不推进**（真实原因已在提示里给出）
      return;
    }
    if (outcome === "pending") {
      setNotice({
        type: "warning",
        text: t("aiApplications.designer.pendingItems", { count: pendingCount }),
      });
    }
    setStep((prev) => prev + 1);
  }, [runPreview, step, t]);

  /** 负责人 / 组织范围维护（APP-01 需求 1）：落库走更新端点（组织必须已登记）。
   *
   * ⚠️ **并发改动**：用户连续改两次时，先发的请求可能后回 ⇒ 用请求序号
   * 丢弃过期响应（否则界面会显示第一次改动的值，而库里已是第二次的）。
   */
  const scopeRequestId = useRef(0);
  const handleScopeChange = useCallback(
    async (changes: {
      owner?: string | null;
      organizationScope?: string | null;
    }): Promise<void> => {
      scopeRequestId.current += 1;
      const requestId = scopeRequestId.current;
      setBusy(true);
      setNotice(null);
      try {
        const updated = await updateAiApplication(appKey, {
          ...changes,
          // 乐观锁（拿不到应用修订号时不带 ⇒ 服务端按「无期望修订号」处理）
          expectedRevision: app?.revision ?? null,
        });
        if (scopeRequestId.current !== requestId) return;
        setOwner(updated.owner ?? null);
        setOrganizationScope(updated.organizationScope ?? null);
        setNotice({
          type: "success",
          text: t("aiApplications.designer.scopeSaved"),
        });
        onApplicationUpdated?.(updated);
      } catch (err: unknown) {
        if (scopeRequestId.current !== requestId) return;
        if (aiApplicationErrorStatus(err) === 409) {
          setConflict(
            `${t("aiApplications.conflictTitle")}：${t("aiApplications.conflictHint")}`,
          );
          return;
        }
        setNotice({ type: "error", text: describeError(err) });
      } finally {
        if (scopeRequestId.current === requestId) setBusy(false);
      }
    },
    [app, appKey, describeError, onApplicationUpdated, t],
  );

  const handleSave = useCallback(async (): Promise<void> => {
    setBusy(true);
    setNotice(null);
    setConflict(null);
    try {
      const version = await saveAiAppDesignerDraft(
        appKey,
        withStep(selections),
        t("aiApplications.designer.saveReason"),
      );
      setDraftVersionNo(version.versionNo);
      setNotice({ type: "success", text: t("aiApplications.designer.saved") });
      onSaved(version);
    } catch (err: unknown) {
      if (aiApplicationErrorStatus(err) === 409) {
        const code = aiApplicationErrorCode(err);
        setConflict(
          `${t("aiApplications.conflictTitle")}：${t("aiApplications.conflictHint")}${
            code ? ` (${code})` : ""
          }`,
        );
        return;
      }
      setNotice({ type: "error", text: describeError(err) });
    } finally {
      setBusy(false);
    }
  }, [appKey, describeError, onSaved, selections, t, withStep]);

  const handlePublish = useCallback(async (): Promise<void> => {
    setBusy(true);
    setNotice(null);
    setConflict(null);
    try {
      let versionNo = draftVersionNo;
      if (versionNo === null) {
        const version = await saveAiAppDesignerDraft(
          appKey,
          withStep(selections),
          t("aiApplications.designer.publishReason"),
        );
        versionNo = version.versionNo;
        setDraftVersionNo(version.versionNo);
        onSaved(version);
      }
      const validated = await validateAiApplicationVersion(appKey, versionNo);
      if (!validated.valid) {
        setNotice({ type: "warning", text: t("aiApplications.validationErrors") });
        setIssues(validated.errors ?? []);
        setManifest((prev) =>
          prev === null
            ? null
            : { ...prev, validation: validated },
        );
        return;
      }
      const latest = await getAiApplication(appKey);
      const published = await publishAiApplicationVersion(
        appKey,
        versionNo,
        latest.revision,
      );
      setNotice({ type: "success", text: t("aiApplications.designer.published") });
      onSaved(published.versions[published.versions.length - 1]);
    } catch (err: unknown) {
      if (aiApplicationErrorStatus(err) === 409) {
        const code = aiApplicationErrorCode(err);
        setConflict(
          `${t("aiApplications.conflictTitle")}：${t("aiApplications.conflictHint")}${
            code ? ` (${code})` : ""
          }`,
        );
        return;
      }
      setNotice({ type: "error", text: describeError(err) });
    } finally {
      setBusy(false);
    }
  }, [appKey, describeError, draftVersionNo, onSaved, selections, t, withStep]);

  const options = useMemo(() => {
    if (!catalog) return {};
    return {
      releases: catalog.semanticReleases.map((item) => ({
        value: item.releaseId,
        label: item.label,
      })),
      objects: catalog.objects.map((item) => ({
        value: item.objectCode,
        label: item.label,
      })),
      metrics: catalog.metrics.map((item) => ({
        value: `${item.metricCode}@${item.version}`,
        label: item.label,
      })),
      snapshots: catalog.knowledgeSnapshots.map((item) => ({
        value: item.snapshotId,
        label: item.label,
      })),
      models: catalog.modelConfigs.map((item) => ({
        value: item.modelConfigId,
        label: item.label,
      })),
      tools: catalog.tools.map((item) => ({ value: item.name, label: item.label })),
      roles: catalog.roles.map((item) => ({
        value: item.roleCode,
        label: item.label,
      })),
      rules: catalog.rules.map((item) => ({
        value: `${item.code}@${item.version}`,
        label: item.label,
      })),
      datasets: catalog.datasets.map((item) => ({
        value: item.datasetKey,
        label: item.label,
      })),
      queryKinds: (catalog.queryKinds ?? []).map((kind) => ({
        value: kind,
        label: t(`aiApplications.designer.queryKinds.${kind}`),
      })),
    };
  }, [catalog, t]);

  const metricValue = selections.metrics.map(
    (item) => `${item.metricCode}@${item.version ?? ""}`,
  );

  const ruleValue =
    selections.ruleCode && selections.ruleVersion
      ? `${selections.ruleCode}@${selections.ruleVersion}`
      : undefined;

  const renderStep = (): JSX.Element => {
    switch (currentStepCode) {
      case "BASIC":
        return (
          <Space direction="vertical" size={8} style={{ width: "100%" }}>
            <Descriptions size="small" column={{ xs: 1, sm: 2 }}>
              <Descriptions.Item label={t("aiApplications.appKey")}>
                {appKey}
              </Descriptions.Item>
              <Descriptions.Item label={t("aiApplications.designer.draftVersion")}>
                {draftVersionNo ?? t("aiApplications.designer.noDraft")}
              </Descriptions.Item>
            </Descriptions>
            <AiAppOwnerScopeFields
              owner={owner}
              organizationScope={organizationScope}
              disabled={busy}
              onOwnerChange={(next) => void handleScopeChange({ owner: next })}
              onOrganizationScopeChange={(next) =>
                void handleScopeChange({ organizationScope: next })
              }
            />
          </Space>
        );
      case "OBJECTS":
        return (
          <Space direction="vertical" size={4} style={{ width: "100%" }}>
            <Typography.Text strong>
              {t("aiApplications.designer.objectsHint")}
            </Typography.Text>
            <Select
              mode="multiple"
              data-testid="ai-designer-objects"
              aria-label={t("aiApplications.designer.objects")}
              style={{ width: "100%" }}
              options={options.objects}
              value={selections.objectCodes}
              onChange={(value: string[]) => patch({ objectCodes: value })}
            />
          </Space>
        );
      case "KNOWLEDGE_METRICS":
        return (
          <Space direction="vertical" size={8} style={{ width: "100%" }}>
            <Typography.Text strong>
              {t("aiApplications.designer.metricsHint")}
            </Typography.Text>
            <Select
              mode="multiple"
              data-testid="ai-designer-metrics"
              aria-label={t("aiApplications.designer.metrics")}
              style={{ width: "100%" }}
              options={options.metrics}
              value={metricValue}
              onChange={(value: string[]) =>
                patch({
                  metrics: value.map((entry) => {
                    const [metricCode, version] = entry.split("@");
                    return { metricCode, version: version || null };
                  }),
                })
              }
            />
            <Typography.Text strong>
              {t("aiApplications.designer.snapshotsHint")}
            </Typography.Text>
            <Select
              mode="multiple"
              data-testid="ai-designer-snapshots"
              aria-label={t("aiApplications.designer.snapshots")}
              style={{ width: "100%" }}
              options={options.snapshots}
              value={selections.snapshotIds}
              onChange={(value: string[]) => patch({ snapshotIds: value })}
            />
          </Space>
        );
      case "MODEL_PROMPT":
        return (
          <Space direction="vertical" size={8} style={{ width: "100%" }}>
            <Select
              data-testid="ai-designer-model"
              aria-label={t("aiApplications.designer.model")}
              style={{ width: "100%" }}
              options={options.models}
              value={selections.modelConfigId ?? undefined}
              onChange={(value: number) => patch({ modelConfigId: value })}
            />
            <Input
              data-testid="ai-designer-prompt-id"
              aria-label={t("aiApplications.designer.promptId")}
              placeholder={t("aiApplications.designer.promptId")}
              value={selections.promptTemplateId ?? ""}
              onChange={(event) =>
                patch({ promptTemplateId: event.target.value || null })
              }
            />
            <Input.TextArea
              data-testid="ai-designer-prompt"
              aria-label={t("aiApplications.designer.prompt")}
              rows={4}
              placeholder={t("aiApplications.designer.prompt")}
              value={selections.promptContent ?? ""}
              onChange={(event) =>
                patch({ promptContent: event.target.value || null })
              }
            />
          </Space>
        );
      case "TOOLS":
        return (
          <Space direction="vertical" size={4} style={{ width: "100%" }}>
            <Typography.Text strong>
              {t("aiApplications.designer.toolsHint")}
            </Typography.Text>
            <Select
              mode="multiple"
              data-testid="ai-designer-tools"
              aria-label={t("aiApplications.designer.tools")}
              style={{ width: "100%" }}
              options={options.tools}
              value={selections.toolNames}
              onChange={(value: string[]) => patch({ toolNames: value })}
            />
          </Space>
        );
      case "ROLES":
        return (
          <Space direction="vertical" size={8} style={{ width: "100%" }}>
            <Select
              mode="multiple"
              data-testid="ai-designer-roles"
              aria-label={t("aiApplications.designer.roles")}
              style={{ width: "100%" }}
              options={options.roles}
              value={selections.allowedRoles}
              onChange={(value: string[]) => patch({ allowedRoles: value })}
            />
            <Select
              allowClear
              data-testid="ai-designer-rules"
              aria-label={t("aiApplications.designer.rules")}
              style={{ width: "100%" }}
              options={options.rules}
              value={ruleValue}
              onChange={(value: string | undefined) => {
                if (value === undefined) {
                  patch({ ruleCode: null, ruleVersion: null });
                  return;
                }
                const [code, version] = value.split("@");
                patch({ ruleCode: code, ruleVersion: Number(version) });
              }}
            />
          </Space>
        );
      case "TRIAL_EVAL":
        return (
          <Space direction="vertical" size={8} style={{ width: "100%" }}>
            <Select
              data-testid="ai-designer-query-kind"
              aria-label={t("aiApplications.designer.queryKind")}
              style={{ width: "100%" }}
              options={options.queryKinds}
              value={selections.queryKind ?? undefined}
              onChange={(value: string) => patch({ queryKind: value })}
            />
            <Select
              data-testid="ai-designer-dataset"
              aria-label={t("aiApplications.designer.dataset")}
              style={{ width: "100%" }}
              options={options.datasets}
              value={selections.dataset ?? undefined}
              onChange={(value: string) => patch({ dataset: value })}
            />
            <Input
              data-testid="ai-designer-as-of"
              aria-label={t("aiApplications.designer.asOfDate")}
              placeholder="YYYY-MM-DD"
              value={selections.defaultAsOfDate ?? ""}
              onChange={(event) =>
                patch({ defaultAsOfDate: event.target.value || null })
              }
            />
            {selections.queryKind === "RATIO_AGGREGATE" ? (
              <Space wrap>
                <Input
                  data-testid="ai-designer-numerator"
                  aria-label={t("aiApplications.designer.numerator")}
                  placeholder={t("aiApplications.designer.numerator")}
                  value={selections.numeratorMetric ?? ""}
                  onChange={(event) =>
                    patch({ numeratorMetric: event.target.value || null })
                  }
                />
                <Input
                  data-testid="ai-designer-denominator"
                  aria-label={t("aiApplications.designer.denominator")}
                  placeholder={t("aiApplications.designer.denominator")}
                  value={selections.denominatorMetric ?? ""}
                  onChange={(event) =>
                    patch({ denominatorMetric: event.target.value || null })
                  }
                />
              </Space>
            ) : null}
            <Input
              data-testid="ai-designer-eval-report"
              aria-label={t("aiApplications.designer.evalReport")}
              placeholder={t("aiApplications.designer.evalReport")}
              value={selections.evaluationReportId ?? ""}
              onChange={(event) =>
                patch({ evaluationReportId: event.target.value || null })
              }
            />
          </Space>
        );
      default:
        return (
          <Space direction="vertical" size={8} style={{ width: "100%" }}>
            <Typography.Text strong>
              {t("aiApplications.designer.publishHint")}
            </Typography.Text>
            {manifest === null ? (
              <Empty description={t("aiApplications.designer.noPreview")} />
            ) : (
              <Descriptions size="small" column={{ xs: 1, sm: 2 }}>
                <Descriptions.Item label={t("aiApplications.digest")}>
                  <Typography.Text code>
                    {manifest.manifestDigest.slice(0, 12)}
                  </Typography.Text>
                </Descriptions.Item>
                <Descriptions.Item label={t("aiApplications.designer.candidate")}>
                  <Typography.Text code>
                    {manifest.candidateDigest.slice(0, 12)}
                  </Typography.Text>
                </Descriptions.Item>
              </Descriptions>
            )}
          </Space>
        );
    }
  };

  return (
    <Card
      size="small"
      data-testid="ai-designer-wizard"
      title={t("aiApplications.designer.title")}
      extra={
        <Space wrap size={6}>
          <Button size="small" disabled={busy} onClick={onClose}>
            {t("aiApplications.cancel")}
          </Button>
          <Button
            size="small"
            disabled={busy}
            data-testid="ai-designer-save"
            onClick={() => void handleSave()}
          >
            {t("aiApplications.designer.save")}
          </Button>
          {step < STEPS.length - 1 ? (
            <Button
              size="small"
              type="primary"
              loading={busy}
              data-testid="ai-designer-next"
              onClick={() => void handleNext()}
            >
              {t("aiApplications.designer.next")}
            </Button>
          ) : (
            <Button
              size="small"
              type="primary"
              loading={busy}
              data-testid="ai-designer-publish"
              onClick={() => void handlePublish()}
            >
              {t("aiApplications.publish")}
            </Button>
          )}
        </Space>
      }
    >
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        <Steps
          size="small"
          current={step}
          data-testid="ai-designer-steps"
          items={STEPS.map((code) => ({ title: t(`aiApplications.designer.steps.${code}`) }))}
        />

        {loadError ? <Alert type="error" showIcon role="alert" message={loadError} /> : null}
        {conflict ? (
          <Alert type="warning" showIcon role="alert" message={conflict} />
        ) : null}
        {notice ? (
          <Alert type={notice.type} showIcon role="alert" message={notice.text} />
        ) : null}

        {catalog === null && loadError === null ? (
          <Typography.Text type="secondary">
            {t("aiApplications.loading")}
          </Typography.Text>
        ) : (
          renderStep()
        )}

        <AiAppDesignerIssueList issues={issues} />

        {manifest !== null && manifest.validation.warnings.length > 0 ? (
          <AiAppDesignerIssueList
            issues={manifest.validation.warnings}
            showSeverity={false}
            title={t("aiApplications.validationWarnings")}
            testId="ai-designer-warnings"
          />
        ) : null}
      </Space>
    </Card>
  );
}
