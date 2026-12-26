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
 *
 * 可用性（规范 §2.1 / §2.2 / §2.4）：
 * - 顶部有中文说明（这页干什么 / 几步 / 副作用边界）；
 * - 每个动作按钮有一句话说明（做什么 / 不可逆后果 / 冲突怎么办）；
 * - 「发布」**前置禁用**（应用非启用态 ⇒ 后端必然 409）。
 *
 * ⚠️ 各步的**输入项**已抽到 `AiAppDesignerStepFields.tsx`
 * （本文件已接近 800 行上限 ⇒ 新增内容不再往里塞）。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Alert, Button, Card, Space, Steps, Tooltip, Typography } from "antd";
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
import { canPublishFromDesigner } from "./aiAppGuards";
import { buildCatalogOptions } from "./aiAppCatalogOptions";
import { errorCodeHint } from "./aiAppLabels";
import AiAppDesignerIssueList from "./AiAppDesignerIssueList";
import AiAppDesignerStepFields from "./AiAppDesignerStepFields";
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
      if (aiApplicationErrorStatus(err) === 403) {
        return t("aiApplications.authFailed");
      }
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
      // 业务错误码 ⇒ **中文 + 可操作**（规范 §1.4）：保留原码便于反查。
      const code = aiApplicationErrorCode(err);
      const hint = code ? errorCodeHint(t, code) : "";
      return t("aiApplications.loadFailed", {
        detail: hint
          ? `${code} —— ${hint}`
          : status !== undefined
            ? `HTTP ${status}`
            : String(err),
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
    // ⚠️ **前置禁用**（规范 §2.4）：应用非启用态时后端必然 409 ⇒ 别让用户点完才炸。
    const guard = canPublishFromDesigner(app);
    if (!guard.allowed) {
      setNotice({
        type: "warning",
        text: guard.reasonKey ? t(guard.reasonKey) : "",
      });
      return;
    }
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
  }, [app, appKey, describeError, draftVersionNo, onSaved, selections, t, withStep]);

  const options = useMemo(() => buildCatalogOptions(catalog, t), [catalog, t]);

  const publishGuard = canPublishFromDesigner(app);

  return (
    <Card
      size="small"
      data-testid="ai-designer-wizard"
      title={t("aiApplications.designer.title")}
      extra={
        <Space wrap size={6}>
          <Tooltip title={t("aiApplications.actionHints.refresh")}>
            <Button
              size="small"
              disabled={busy}
              data-hint={t("aiApplications.actionHints.refresh")}
              onClick={onClose}
            >
              {t("aiApplications.cancel")}
            </Button>
          </Tooltip>
          <Tooltip title={t("aiApplications.actionHints.saveDraft")}>
            <Button
              size="small"
              disabled={busy}
              data-testid="ai-designer-save"
              data-hint={t("aiApplications.actionHints.saveDraft")}
              onClick={() => void handleSave()}
            >
              {t("aiApplications.designer.save")}
            </Button>
          </Tooltip>
          {/* ⚠️ 「下一步 / 上线」用**原生 title**（不用 antd Tooltip）：
              带 `loading` 的按钮被 Tooltip 克隆后，React 的刷新会滞后一拍
              ⇒ 连点时第二次点击落在旧闭包上（点不动）。原生 title 不克隆元素。 */}
          {step < STEPS.length - 1 ? (
            <span title={t("aiApplications.designer.nextHint")}>
              <Button
                size="small"
                type="primary"
                loading={busy}
                data-testid="ai-designer-next"
                onClick={() => void handleNext()}
              >
                {t("aiApplications.designer.next")}
              </Button>
            </span>
          ) : (
            <span
              title={
                publishGuard.allowed
                  ? t("aiApplications.actionHints.publish")
                  : publishGuard.reasonKey
                    ? t(publishGuard.reasonKey)
                    : ""
              }
            >
              <Button
                size="small"
                type="primary"
                loading={busy}
                disabled={!publishGuard.allowed}
                data-testid="ai-designer-publish"
                onClick={() => void handlePublish()}
              >
                {t("aiApplications.publish")}
              </Button>
            </span>
          )}
        </Space>
      }
    >
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>

        <Alert
          type="info"
          showIcon
          role="note"
          data-testid="ai-designer-intro"
          message={t("aiApplications.designer.introTitle")}
          description={t("aiApplications.designer.intro")}
        />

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
          <AiAppDesignerStepFields
            step={currentStepCode}
            appKey={appKey}
            draftVersionNo={draftVersionNo}
            owner={owner}
            organizationScope={organizationScope}
            busy={busy}
            selections={selections}
            options={options}
            manifest={manifest}
            onPatch={patch}
            onOwnerChange={(next) => void handleScopeChange({ owner: next })}
            onOrganizationScopeChange={(next) =>
              void handleScopeChange({ organizationScope: next })
            }
          />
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
