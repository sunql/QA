/** 草稿管理 · 详情抽屉（V1.5.2 C5 · ONT-10）。
 *
 * 口径锚点（三个误判先消除）：
 * 1. **批准 ≠ 生效**：APPROVED 只显示「已批准、待发布」，用户必须另行确认发布；
 * 2. **基线 ≠ 结果版本**：baseReleaseId（创建时基线）与 releaseId（发布产物）
 *    分栏展示，绝不互相替代；
 * 3. **已发布 ≠ 投影全部成功**：权威版本状态与四项投影（DraftProjectionsPanel）分栏。
 *
 * 权限：读/预检按登录身份；写/批准/驳回/撤销/发布/重放为 admin（普通用户
 * **不渲染**写按钮，后端仍独立拒绝）。403 清受限内容、409 保留现场 + 刷新入口、
 * 422 定位字段。每个写动作前先重取详情（状态变化/摘要变化 ⇒ 要求重新审阅）。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Drawer,
  Popconfirm,
  Space,
  Steps,
  Tag,
  Typography,
} from "antd";
import { useTranslation } from "../../../i18n";
import {
  approveDraft,
  getDraft,
  preflightDraftItems,
  publishDraft,
  rejectDraft,
  revokeDraft,
  type DraftPreflightResult,
  type DraftProjection,
  type KnowledgeDraftGroup,
} from "../../../api/knowledgeDrafts";
import { AppNavLink } from "../../AppNavLink";
import { buildSemanticReleasePath } from "../../../utils/draftLinks";
import {
  DraftChangesPanel,
  DraftPreflightPanel,
} from "./DraftChangesPanel";
import { DraftProjectionsPanel } from "./DraftProjectionsPanel";
import { DraftPublishModal } from "./DraftPublishModal";
import {
  allowedActionsFor,
  extractDraftError,
  sourceLabelKey,
  statusHintKey,
  statusLabelKey,
  type DraftErrorInfo,
} from "./draftLabels";

const { Text, Paragraph } = Typography;

export interface DraftDetailDrawerProps {
  draftKey: string | null;
  isAdmin: boolean;
  onClose: () => void;
  onChanged: () => void;
}

interface ReceiptState {
  draftKey: string;
  releaseId: number;
  version: string | null;
  manifestHash: string | null;
  previousReleaseId: number | null;
  projections: DraftProjection[];
  recovered: boolean;
}

const STEP_INDEX: Record<string, number> = {
  DRAFT: 0,
  APPROVED: 1,
  PUBLISHING: 2,
  PUBLISHED: 3,
  REJECTED: 1,
  REVOKED: 0,
};

function statusText(status: string, t: (key: string) => string): string {
  const key = statusLabelKey(status);
  const translated = t(key);
  return translated === key ? status : translated;
}

function actionText(action: string, t: (key: string) => string): string {
  const key = `ontologyDrafts.actions.${action}`;
  const translated = t(key);
  return translated === key ? action : translated;
}

function formatSource(
  draft: KnowledgeDraftGroup,
  t: (key: string) => string,
): { label: string; raw: string | null } {
  const key = sourceLabelKey(draft.sourceType);
  const label = t(key) === key ? (draft.sourceType ?? "UNKNOWN") : t(key);
  return { label, raw: draft.sourceRef ?? null };
}

/** 草稿内容签名：仅用于「批准前发现数据变化」的本地复核（非安全边界）。 */
function itemsSignature(draft: KnowledgeDraftGroup): string {
  return JSON.stringify(
    [...draft.items]
      .sort((a, b) => a.itemOrder - b.itemOrder)
      .map((item) => ({
        itemOrder: item.itemOrder,
        kind: item.kind,
        operation: item.operation,
        targetId: item.targetId,
        payload: item.payload,
        baseDigest: item.baseDigest ?? null,
        candidateDigest: item.candidateDigest ?? null,
        status: item.status,
      })),
  );
}

function uniqueJoined(
  values: Array<string | null | undefined>,
): string | null {
  const set = Array.from(
    new Set(values.filter((value): value is string => Boolean(value))),
  );
  return set.length > 0 ? set.join("、") : null;
}

export function DraftDetailDrawer({
  draftKey,
  isAdmin,
  onClose,
  onChanged,
}: DraftDetailDrawerProps): JSX.Element {
  const { t } = useTranslation();
  const [draft, setDraft] = useState<KnowledgeDraftGroup | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<DraftErrorInfo | null>(null);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<DraftErrorInfo | null>(null);
  const [preflight, setPreflight] = useState<DraftPreflightResult | null>(null);
  const [preflightLoading, setPreflightLoading] = useState(false);
  const [preflightError, setPreflightError] = useState("");
  const [publishOpen, setPublishOpen] = useState(false);
  const [publishBusy, setPublishBusy] = useState(false);
  const [publishError, setPublishError] = useState<DraftErrorInfo | null>(null);
  const [unknownLeft, setUnknownLeft] = useState<number | null>(null);
  const [receipt, setReceipt] = useState<ReceiptState | null>(null);
  const detailSeq = useRef(0);
  const preflightSeq = useRef(0);

  const handleFailure = useCallback(
    (caught: unknown, setter: (info: DraftErrorInfo | null) => void) => {
      const info = extractDraftError(caught);
      setter(info);
      if (info.status === 403) {
        // 403：清受限内容（不保留可能已失权的草稿明细）
        setDraft(null);
        setPreflight(null);
        setReceipt(null);
      }
      return info;
    },
    [],
  );

  const fetchFresh = useCallback(
    async (key: string, signal?: AbortSignal): Promise<KnowledgeDraftGroup> =>
      getDraft(key, { silentErrors: true, signal }),
    [],
  );

  // 加载详情（切换 draftKey 时取消旧请求 / 丢弃迟到回执）
  useEffect(() => {
    const seq = ++detailSeq.current;
    preflightSeq.current += 1;
    setDraft(null);
    setLoadError(null);
    setActionError(null);
    setPreflight(null);
    setPreflightError("");
    setPreflightLoading(false);
    setPublishOpen(false);
    setPublishError(null);
    setUnknownLeft(null);
    setReceipt(null);
    if (!draftKey) return;
    const controller = new AbortController();
    setLoading(true);
    fetchFresh(draftKey, controller.signal)
      .then((fresh) => {
        if (seq !== detailSeq.current || controller.signal.aborted) return;
        setDraft(fresh);
      })
      .catch((caught: unknown) => {
        if (seq !== detailSeq.current || controller.signal.aborted) return;
        setLoadError(extractDraftError(caught));
      })
      .finally(() => {
        if (seq === detailSeq.current) setLoading(false);
      });
    return () => controller.abort();
  }, [draftKey, fetchFresh]);

  const reloadDetail = useCallback(async () => {
    if (!draftKey) return;
    const seq = ++detailSeq.current;
    setLoading(true);
    setLoadError(null);
    try {
      const fresh = await fetchFresh(draftKey);
      if (seq === detailSeq.current) setDraft(fresh);
    } catch (caught: unknown) {
      if (seq === detailSeq.current) {
        handleFailure(caught, setLoadError);
      }
    } finally {
      if (seq === detailSeq.current) setLoading(false);
    }
  }, [draftKey, fetchFresh, handleFailure]);

  const runPreflight = useCallback(
    async (itemsSource?: KnowledgeDraftGroup | null) => {
      const source = itemsSource ?? draft;
      if (!draftKey || !source) return;
      const seq = ++preflightSeq.current;
      setPreflightLoading(true);
      setPreflightError("");
      try {
        const result = await preflightDraftItems(
          source.items.map((item) => ({
            kind: item.kind,
            operation: item.operation,
            targetId: item.targetId,
            payload: item.payload ?? {},
            baseDigest: item.baseDigest ?? null,
          })),
          draftKey,
        );
        if (seq === preflightSeq.current) setPreflight(result);
      } catch (caught: unknown) {
        if (seq === preflightSeq.current) {
          setPreflightError(extractDraftError(caught).message);
        }
      } finally {
        if (seq === preflightSeq.current) setPreflightLoading(false);
      }
    },
    [draft, draftKey],
  );

  const runWriteAction = useCallback(
    async (action: "approve" | "reject" | "revoke") => {
      if (!draftKey || actionBusy) return;
      setActionBusy(action);
      setActionError(null);
      try {
        // 每个动作前重取详情：状态已变化 ⇒ 不沿用旧判断
        const before = draft ? itemsSignature(draft) : null;
        const fresh = await fetchFresh(draftKey);
        setDraft(fresh);
        if (!allowedActionsFor(fresh.status, true).includes(action)) {
          setActionError({
            status: 409,
            code: "DRAFT_STATUS_CHANGED",
            message: t("ontologyDrafts.errors.statusChanged", {
              action: actionText(action, t),
              status: statusText(fresh.status, t),
            }),
            field: null,
          });
          return;
        }
        // 批准前发现内容变化 ⇒ 要求重新审阅（已刷新详情，不沿用旧视图）
        if (action === "approve" && before !== null && before !== itemsSignature(fresh)) {
          setActionError({
            status: 409,
            code: "DRAFT_CONTENT_CHANGED",
            message: t("ontologyDrafts.errors.contentChanged"),
            field: null,
          });
          return;
        }
        const runner =
          action === "approve"
            ? approveDraft
            : action === "reject"
              ? rejectDraft
              : revokeDraft;
        const updated = await runner(draftKey);
        setDraft(updated);
        setPreflight(null);
        onChanged();
      } catch (caught: unknown) {
        handleFailure(caught, setActionError);
      } finally {
        setActionBusy(null);
      }
    },
    [actionBusy, draft, draftKey, fetchFresh, handleFailure, onChanged, t],
  );

  const openPublishModal = useCallback(async () => {
    if (!draftKey) return;
    setActionError(null);
    setPublishError(null);
    setUnknownLeft(null);
    try {
      const fresh = await fetchFresh(draftKey);
      setDraft(fresh);
      if (fresh.status !== "APPROVED") {
        setActionError({
          status: 409,
          code: "DRAFT_STATUS_CHANGED",
          message: t("ontologyDrafts.errors.statusChanged", {
            action: actionText("publish", t),
            status: statusText(fresh.status, t),
          }),
          field: null,
        });
        return;
      }
      setPublishOpen(true);
      void runPreflight(fresh);
    } catch (caught: unknown) {
      handleFailure(caught, setActionError);
    }
  }, [draftKey, fetchFresh, handleFailure, runPreflight, t]);

  const applyPublished = useCallback(
    (releaseId: number, result: ReceiptState) => {
      setReceipt(result);
      setUnknownLeft(null);
      setPublishOpen(false);
      setActionError(null);
      setPreflight(null);
      onChanged();
      void reloadDetail();
      return releaseId;
    },
    [onChanged, reloadDetail],
  );

  const recoverOrMarkUnknown = useCallback(
    async (caught: unknown) => {
      if (!draftKey) return;
      const info = extractDraftError(caught);
      const transient =
        info.status === 0 || info.status >= 500 || info.status === 408;
      if (!transient) {
        if (info.status === 403) {
          setPublishOpen(false);
          setDraft(null);
          setActionError(info);
          return;
        }
        setPublishError(info);
        return;
      }
      // 超时 / 断网 / 5xx：先按 draftKey 回读，不自动重发
      try {
        const fresh = await fetchFresh(draftKey);
        setDraft(fresh);
        if (fresh.status === "PUBLISHED" && fresh.releaseId != null) {
          applyPublished(fresh.releaseId, {
            draftKey,
            releaseId: fresh.releaseId,
            version: null,
            manifestHash: null,
            previousReleaseId: null,
            projections: [],
            recovered: true,
          });
          return;
        }
      } catch {
        // 回读也失败 ⇒ 按未知处理
      }
      setUnknownLeft(3);
    },
    [applyPublished, draftKey, fetchFresh],
  );

  const submitPublish = useCallback(
    async (version: string) => {
      if (!draftKey || publishBusy) return;
      setPublishBusy(true);
      setPublishError(null);
      try {
        const fresh = await fetchFresh(draftKey);
        setDraft(fresh);
        if (fresh.status !== "APPROVED") {
          setActionError({
            status: 409,
            code: "DRAFT_STATUS_CHANGED",
            message: t("ontologyDrafts.errors.statusChanged", {
              action: actionText("publish", t),
              status: statusText(fresh.status, t),
            }),
            field: null,
          });
          setPublishOpen(false);
          return;
        }
        const result = await publishDraft(draftKey, version);
        applyPublished(result.releaseId, {
          draftKey: result.draftKey,
          releaseId: result.releaseId,
          version: result.version,
          manifestHash: result.manifestHash,
          previousReleaseId: result.previousReleaseId,
          projections: result.projections ?? [],
          recovered: false,
        });
      } catch (caught: unknown) {
        await recoverOrMarkUnknown(caught);
      } finally {
        setPublishBusy(false);
      }
    },
    [applyPublished, draftKey, fetchFresh, publishBusy, recoverOrMarkUnknown, t],
  );

  const refreshPublishStatus = useCallback(async () => {
    if (!draftKey || unknownLeft === null || unknownLeft <= 0 || publishBusy) {
      return;
    }
    setPublishBusy(true);
    try {
      const fresh = await fetchFresh(draftKey);
      setDraft(fresh);
      if (fresh.status === "PUBLISHED" && fresh.releaseId != null) {
        applyPublished(fresh.releaseId, {
          draftKey,
          releaseId: fresh.releaseId,
          version: null,
          manifestHash: null,
          previousReleaseId: null,
          projections: [],
          recovered: true,
        });
      } else {
        setUnknownLeft(Math.max(0, unknownLeft - 1));
      }
    } catch (caught: unknown) {
      const info = extractDraftError(caught);
      if (info.status === 403) {
        setPublishOpen(false);
        setDraft(null);
        setActionError(info);
      } else {
        setUnknownLeft(Math.max(0, unknownLeft - 1));
      }
    } finally {
      setPublishBusy(false);
    }
  }, [applyPublished, draftKey, fetchFresh, publishBusy, unknownLeft]);

  const releaseIdForProjections =
    draft?.releaseId ?? receipt?.releaseId ?? null;
  const allowed = allowedActionsFor(draft?.status ?? "", isAdmin);
  const disabledReason = (action: string): string =>
    t("ontologyDrafts.errors.statusChanged", {
      action: actionText(action, t),
      status: statusText(draft?.status ?? "", t),
    });
  const rejectTitle = t("ontologyDrafts.confirm.rejectDesc", {
    draftKey: draftKey ?? "",
  });
  const revokeTitle = t("ontologyDrafts.confirm.revokeDesc", {
    draftKey: draftKey ?? "",
  });

  return (
    <Drawer
      title={
        draft
          ? t("ontologyDrafts.detail.title", { draftKey: draft.draftKey })
          : t("ontologyDrafts.detail.title", { draftKey: draftKey ?? "" })
      }
      open={draftKey !== null}
      width="min(900px, 100vw)"
      onClose={onClose}
      destroyOnHidden
    >
      <div data-testid="draft-detail-drawer">
      {loading && !draft ? (
        <Alert type="info" showIcon message={t("ontologyDrafts.list.loading")} />
      ) : null}
      {loadError ? (
        <LoadErrorAlert
          info={loadError}
          onRetry={() => void reloadDetail()}
        />
      ) : null}
      {actionError && !draft ? (
        <ActionErrorAlert
          info={actionError}
          onRefresh={() => void reloadDetail()}
        />
      ) : null}
      {draft ? (
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <StatusBanner draft={draft} />
          <DraftHeaderDescriptions draft={draft} />
          <ActionBar
            draft={draft}
            isAdmin={isAdmin}
            allowed={allowed}
            busy={actionBusy}
            onPreflight={() => void runPreflight()}
            onReload={() => void reloadDetail()}
            onApprove={() => void runWriteAction("approve")}
            onReject={() => void runWriteAction("reject")}
            onRevoke={() => void runWriteAction("revoke")}
            onPublish={() => void openPublishModal()}
            disabledReason={disabledReason}
            rejectTitle={rejectTitle}
            revokeTitle={revokeTitle}
          />
          {actionError ? (
            <ActionErrorAlert
              info={actionError}
              onRefresh={() => void reloadDetail()}
            />
          ) : null}
          {receipt ? <ReceiptCard receipt={receipt} /> : null}
          <Card size="small" title={t("ontologyDrafts.detail.impactTitle")}>
            <Paragraph style={{ margin: 0 }}>
              {t("ontologyDrafts.detail.impactUnknown")}
            </Paragraph>
          </Card>
          <Card size="small" title={t("ontologyDrafts.detail.changesTitle")}>
            <DraftChangesPanel items={draft.items} />
          </Card>
          <Card
            size="small"
            title={t("ontologyDrafts.detail.preflightTitle")}
            extra={
              <Button
                size="small"
                data-testid="draft-preflight-button"
                loading={preflightLoading}
                onClick={() => void runPreflight()}
              >
                {t("ontologyDrafts.actions.preflight")}
              </Button>
            }
          >
            <DraftPreflightPanel
              result={preflight}
              loading={preflightLoading}
              error={preflightError}
            />
          </Card>
          <Card size="small" title={t("ontologyDrafts.detail.projectionTitle")}>
            {draft.releaseIdConflict ? (
              <Alert
                type="warning"
                showIcon
                message={t("ontologyDrafts.detail.releaseConflict")}
              />
            ) : releaseIdForProjections != null ? (
              <DraftProjectionsPanel
                key={releaseIdForProjections}
                releaseId={releaseIdForProjections}
                isAdmin={isAdmin}
                initial={receipt?.projections ?? null}
              />
            ) : (
              <Alert
                type="info"
                showIcon
                message={t("ontologyDrafts.detail.projectionNoRelease")}
              />
            )}
          </Card>
        </Space>
      ) : null}
      </div>
      <DraftPublishModal
        open={publishOpen}
        draft={draft}
        preflight={preflight}
        preflightLoading={preflightLoading}
        preflightError={preflightError}
        busy={publishBusy}
        errorInfo={publishError}
        unknownLeft={unknownLeft}
        onCancel={() => setPublishOpen(false)}
        onRefreshStatus={() => void refreshPublishStatus()}
        onSubmit={(version) => void submitPublish(version)}
      />
    </Drawer>
  );
}

function LoadErrorAlert({
  info,
  onRetry,
}: {
  info: DraftErrorInfo;
  onRetry: () => void;
}): JSX.Element {
  const { t } = useTranslation();
  const message =
    info.status === 404
      ? t("ontologyDrafts.errors.notFound")
      : info.status === 403
        ? t("ontologyDrafts.errors.forbidden")
        : info.status === 0
          ? t("ontologyDrafts.errors.network")
          : t("ontologyDrafts.errors.loadFailed", { message: info.message });
  return (
    <Alert
      type="error"
      showIcon
      data-testid="draft-detail-error"
      message={message}
      description={
        <details>
          <summary>{t("ontologyDrafts.errors.rawDetail")}</summary>
          <Text code>
            HTTP {info.status || "-"} · {info.code || "-"}
          </Text>
        </details>
      }
      action={
        <Button size="small" onClick={onRetry}>
          {t("ontologyDrafts.errors.retry")}
        </Button>
      }
    />
  );
}

function ActionErrorAlert({
  info,
  onRefresh,
}: {
  info: DraftErrorInfo;
  onRefresh: () => void;
}): JSX.Element {
  const { t } = useTranslation();
  const prefix =
    info.status === 409
      ? t("ontologyDrafts.errors.conflict", { message: info.message })
      : info.status === 403
        ? t("ontologyDrafts.errors.forbidden")
        : info.status === 422
          ? t("ontologyDrafts.errors.fieldError", {
              field: info.field ?? "-",
              message: info.message,
            })
          : t("ontologyDrafts.errors.actionFailed", { message: info.message });
  return (
    <Alert
      type="error"
      showIcon
      data-testid="draft-action-error"
      message={prefix}
      description={
        <details>
          <summary>{t("ontologyDrafts.errors.rawDetail")}</summary>
          <Text code>
            HTTP {info.status || "-"} · {info.code || "-"}
            {info.field ? ` · field=${info.field}` : ""}
          </Text>
        </details>
      }
      action={
        info.status === 409 ? (
          <Button size="small" onClick={onRefresh}>
            {t("ontologyDrafts.errors.refreshDetail")}
          </Button>
        ) : undefined
      }
    />
  );
}

function StatusBanner({ draft }: { draft: KnowledgeDraftGroup }): JSX.Element {
  const { t } = useTranslation();
  const hintKey = statusHintKey(draft.status);
  const hint = t(hintKey);
  const rejected = draft.status === "REJECTED" || draft.status === "REVOKED";
  const stepIndex = STEP_INDEX[draft.status] ?? 0;
  return (
    <Space direction="vertical" size={8} style={{ width: "100%" }}>
      <Alert
        type={rejected ? "warning" : "info"}
        showIcon
        message={
          <Space wrap>
            <span>{t("ontologyDrafts.detail.statusLabel")}</span>
            <Tag
              color={
                draft.status === "PUBLISHED"
                  ? "success"
                  : draft.status === "APPROVED"
                    ? "blue"
                    : rejected
                      ? "default"
                      : "processing"
              }
            >
              {statusText(draft.status, t)}
              {statusText(draft.status, t) !== draft.status
                ? `（${draft.status}）`
                : ""}
            </Tag>
            <Text type="secondary">
              {hint === hintKey ? "" : hint}
            </Text>
          </Space>
        }
      />
      <Steps
        size="small"
        current={stepIndex}
        status={rejected ? "error" : "process"}
        items={[
          { title: t("ontologyDrafts.detail.stepDraft") },
          { title: t("ontologyDrafts.detail.stepApprove") },
          { title: t("ontologyDrafts.detail.stepPublish") },
          { title: t("ontologyDrafts.detail.stepProjections") },
        ]}
      />
    </Space>
  );
}

function DraftHeaderDescriptions({
  draft,
}: {
  draft: KnowledgeDraftGroup;
}): JSX.Element {
  const { t } = useTranslation();
  const source = formatSource(draft, t);
  const reviewedBy = uniqueJoined(
    draft.items.map((item) => item.reviewedBy ?? null),
  );
  const publishedAt = uniqueJoined(
    draft.items.map((item) => item.publishedAt ?? null),
  );
  return (
    <Descriptions size="small" column={2} bordered>
      <Descriptions.Item label={t("ontologyDrafts.detail.draftKeyLabel")} span={2}>
        <Text code>{draft.draftKey}</Text>
      </Descriptions.Item>
      <Descriptions.Item label={t("ontologyDrafts.detail.sourceLabel")}>
        {source.label}
        {source.raw ? (
          <Text type="secondary" style={{ marginLeft: 6 }} code>
            {source.raw}
          </Text>
        ) : null}
      </Descriptions.Item>
      <Descriptions.Item label={t("ontologyDrafts.detail.createdBy")}>
        {draft.createdBy || "—"}
      </Descriptions.Item>
      <Descriptions.Item label={t("ontologyDrafts.detail.createdTime")}>
        {draft.createdTime ?? t("ontologyDrafts.detail.notRecorded")}
      </Descriptions.Item>
      <Descriptions.Item label={t("ontologyDrafts.detail.reviewedBy")}>
        {reviewedBy ?? t("ontologyDrafts.detail.none")}
        {reviewedBy ? (
          <Text type="secondary" style={{ marginLeft: 6, fontSize: 12 }}>
            {t("ontologyDrafts.detail.reviewedAtUnknown")}
          </Text>
        ) : null}
      </Descriptions.Item>
      <Descriptions.Item label={t("ontologyDrafts.detail.baseRelease")}>
        {draft.baseReleaseId != null
          ? `#${draft.baseReleaseId}`
          : t("ontologyDrafts.detail.releaseNotRecorded")}
        <Text type="secondary" style={{ marginLeft: 6, fontSize: 12 }}>
          {t("ontologyDrafts.detail.baseNotResult")}
        </Text>
      </Descriptions.Item>
      <Descriptions.Item label={t("ontologyDrafts.detail.releaseVersion")}>
        {draft.releaseIdConflict ? (
          <Tag color="warning">{t("ontologyDrafts.detail.releaseConflictShort")}</Tag>
        ) : draft.releaseId != null ? (
          <Space size="small">
            <Text>#{draft.releaseId}</Text>
            <AppNavLink
              to={buildSemanticReleasePath(draft.releaseId)}
              testId="draft-locate-release"
            >
              {t("ontologyDrafts.actions.locateRelease")}
            </AppNavLink>
          </Space>
        ) : (
          t("ontologyDrafts.detail.releaseNotRecorded")
        )}
      </Descriptions.Item>
      <Descriptions.Item label={t("ontologyDrafts.detail.publishedAt")}>
        {publishedAt ?? t("ontologyDrafts.detail.notRecorded")}
      </Descriptions.Item>
    </Descriptions>
  );
}

interface ActionBarProps {
  draft: KnowledgeDraftGroup;
  isAdmin: boolean;
  allowed: string[];
  busy: string | null;
  onPreflight: () => void;
  onReload: () => void;
  onApprove: () => void;
  onReject: () => void;
  onRevoke: () => void;
  onPublish: () => void;
  disabledReason: (action: string) => string;
  rejectTitle: string;
  revokeTitle: string;
}

function ActionBar(props: ActionBarProps): JSX.Element {
  const { t } = useTranslation();
  const {
    draft,
    isAdmin,
    allowed,
    busy,
    onPreflight,
    onReload,
    onApprove,
    onReject,
    onRevoke,
    onPublish,
    disabledReason,
    rejectTitle,
    revokeTitle,
  } = props;
  const can = (action: string): boolean => allowed.includes(action);
  return (
    <Card size="small" title={t("ontologyDrafts.detail.actionsTitle")}>
      <Space wrap>
        <Button
          data-testid="draft-refresh-button"
          onClick={onReload}
          loading={busy === "refresh"}
        >
          {t("ontologyDrafts.actions.refresh")}
        </Button>
        <Button
          data-testid="draft-preflight-action"
          onClick={onPreflight}
          title={t("ontologyDrafts.actionHints.preflight")}
        >
          {t("ontologyDrafts.actions.preflight")}
        </Button>
        {isAdmin ? (
          <>
            <Popconfirm
              title={t("ontologyDrafts.confirm.approveTitle")}
              description={t("ontologyDrafts.actionHints.approve")}
              onConfirm={onApprove}
              disabled={!can("approve") || busy !== null}
            >
              <Button
                type="primary"
                data-testid="draft-approve-button"
                loading={busy === "approve"}
                disabled={!can("approve")}
                title={
                  can("approve")
                    ? t("ontologyDrafts.actionHints.approve")
                    : disabledReason("approve")
                }
              >
                {t("ontologyDrafts.actions.approve")}
              </Button>
            </Popconfirm>
            <Popconfirm
              title={t("ontologyDrafts.confirm.rejectTitle")}
              description={rejectTitle}
              onConfirm={onReject}
              disabled={!can("reject") || busy !== null}
            >
              <Button
                danger
                data-testid="draft-reject-button"
                loading={busy === "reject"}
                disabled={!can("reject")}
                title={
                  can("reject")
                    ? t("ontologyDrafts.actionHints.reject")
                    : disabledReason("reject")
                }
              >
                {t("ontologyDrafts.actions.reject")}
              </Button>
            </Popconfirm>
            <Popconfirm
              title={t("ontologyDrafts.confirm.revokeTitle")}
              description={revokeTitle}
              onConfirm={onRevoke}
              disabled={!can("revoke") || busy !== null}
            >
              <Button
                danger
                data-testid="draft-revoke-button"
                loading={busy === "revoke"}
                disabled={!can("revoke")}
                title={
                  can("revoke")
                    ? t("ontologyDrafts.actionHints.revoke")
                    : disabledReason("revoke")
                }
              >
                {t("ontologyDrafts.actions.revoke")}
              </Button>
            </Popconfirm>
            <Button
              type="primary"
              data-testid="draft-publish-button"
              disabled={!can("publish")}
              onClick={onPublish}
              title={
                can("publish")
                  ? t("ontologyDrafts.actionHints.publish")
                  : disabledReason("publish")
              }
            >
              {t("ontologyDrafts.actions.publish")}
            </Button>
          </>
        ) : null}
        {draft.releaseId != null ? (
          <AppNavLink
            to={buildSemanticReleasePath(draft.releaseId)}
            testId="draft-locate-release-secondary"
          >
            {t("ontologyDrafts.actions.locateRelease")}
          </AppNavLink>
        ) : null}
      </Space>
      <Paragraph type="secondary" style={{ margin: "8px 0 0", fontSize: 12 }}>
        {t("ontologyDrafts.detail.actionHintsLine")}
      </Paragraph>
    </Card>
  );
}

function ReceiptCard({ receipt }: { receipt: ReceiptState }): JSX.Element {
  const { t } = useTranslation();
  return (
    <Alert
      type="success"
      showIcon
      data-testid="draft-publish-receipt"
      message={
        receipt.recovered
          ? t("ontologyDrafts.detail.publishRecovered")
          : t("ontologyDrafts.detail.publishSuccess")
      }
      description={
        <Descriptions size="small" column={1} bordered>
          <Descriptions.Item label={t("ontologyDrafts.detail.draftKeyLabel")}>
            <Text code>{receipt.draftKey}</Text>
          </Descriptions.Item>
          <Descriptions.Item label={t("ontologyDrafts.detail.receiptReleaseId")}>
            #{receipt.releaseId}
          </Descriptions.Item>
          <Descriptions.Item label={t("ontologyDrafts.detail.receiptVersion")}>
            {receipt.version ?? t("ontologyDrafts.detail.receiptSeeRelease")}
          </Descriptions.Item>
          <Descriptions.Item label={t("ontologyDrafts.detail.receiptManifestHash")}>
            {receipt.manifestHash ? (
              <Text code>{receipt.manifestHash}</Text>
            ) : (
              t("ontologyDrafts.detail.receiptSeeRelease")
            )}
          </Descriptions.Item>
          <Descriptions.Item label={t("ontologyDrafts.detail.receiptPrevious")}>
            {receipt.previousReleaseId != null
              ? `#${receipt.previousReleaseId}`
              : t("ontologyDrafts.detail.none")}
          </Descriptions.Item>
          <Descriptions.Item label={t("ontologyDrafts.detail.receiptProjections")}>
            {receipt.projections.length > 0
              ? receipt.projections
                  .map((p) => `${p.target}=${p.status}`)
                  .join(" · ")
              : t("ontologyDrafts.detail.receiptProjectionsDetail")}
          </Descriptions.Item>
        </Descriptions>
      }
    />
  );
}
