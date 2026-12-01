/** 作业指导书最小复核页（批 2b-iii-b Task 6）。
 *
 * 左右对照：左栏 = 绘图证据（绘图对象 + 单元格区间 + 提取文本），右栏 = 图文关系
 * 候选（图号 / 角色 / 匹配依据 / 复核状态）。admin 可逐条或批量确认 / 拒绝
 * （后端**无批量端点**，批量 = 前端按条循环调用决策端点），并可关闭问题代码、
 * 人工重选版式重跑关联。
 *
 * 口径（与后端 `app/services/workbook_review.py` 一一对应）：
 * - 复核包 = 当前发布版本最新 READY run 的版式 + 问题 + 关系 + 证据；
 * - 关系决策携带 `expectedRevision` ⇒ 后端 CAS，过期 ⇒ 409「图文关系已被他人复核」，
 *   本页展示后端文案并刷新复核包（拿到最新 revision）；
 * - 决策成功后确认链把证据同步成 CONFIRMED / REJECTED（同一事务）⇒ 刷新后可见。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Row,
  Select,
  Space,
  Typography,
  message,
} from "antd";
import { useNavigate, useParams } from "react-router-dom";
import { useTranslation } from "../i18n";
import { useAuthStore } from "../stores/authStore";
import { pickErrorMessage, statusOf } from "../api/document";
import {
  decideRelation,
  listWorkbookReview,
  reassignTemplate,
  resolveIssue,
  type WorkbookIssueRow,
  type WorkbookRelationRow,
  type WorkbookReviewBundle,
} from "../api/workbookReview";
import {
  WorkInstructionEvidenceList,
  WorkInstructionIssuesList,
} from "../components/documents/WorkInstructionReviewPanels";
import WorkInstructionRelationTable from "../components/documents/WorkInstructionRelationTable";

const { Text } = Typography;

/** HTTP 409：CAS 冲突（他人已复核该关系）。 */
const HTTP_CONFLICT = 409;

export default function WorkInstructionReviewPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { catalogId: rawCatalogId } = useParams<{ catalogId: string }>();
  const user = useAuthStore((state) => state.user);
  const isAdmin = (user?.roles ?? []).includes("admin");

  const catalogId = Number(rawCatalogId);

  const [bundle, setBundle] = useState<WorkbookReviewBundle | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [conflictMessage, setConflictMessage] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [templateKey, setTemplateKey] = useState<string | undefined>(undefined);

  const load = useCallback(async (keepStale: boolean = false): Promise<void> => {
    if (!Number.isFinite(catalogId) || catalogId <= 0) {
      setLoadError(t("workbookReview.invalidCatalogId"));
      return;
    }
    setLoading(true);
    try {
      const next = await listWorkbookReview(catalogId);
      setBundle(next);
      setLoadError(null);
    } catch (error: unknown) {
      // 动作后刷新失败：保留上一份可用复核包（已落库的决策不能被错误态吞掉）。
      if (!keepStale) setBundle(null);
      setLoadError(pickErrorMessage(error) ?? t("workbookReview.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [catalogId, t]);

  useEffect(() => {
    void load();
  }, [load]);

  /** 刷新复核包（决策 / 关闭问题 / 重跑关联后都要刷新；失败时保留旧包）。 */
  const refresh = useCallback(async (): Promise<void> => {
    await load(true);
  }, [load]);

  const decide = useCallback(
    async (relation: WorkbookRelationRow, action: "CONFIRM" | "REJECT") => {
      setSubmitting(true);
      setActionError(null);
      setConflictMessage(null);
      try {
        await decideRelation(catalogId, relation.id, {
          action,
          expectedRevision: relation.revision,
        });
        void message.success(
          action === "CONFIRM"
            ? t("workbookReview.confirmed")
            : t("workbookReview.rejected"),
        );
      } catch (error: unknown) {
        // 409 CAS 冲突 ⇒ 展示后端文案（原文），并刷新拿到最新 revision。
        if (statusOf(error) === HTTP_CONFLICT) {
          setConflictMessage(
            pickErrorMessage(error) ?? t("workbookReview.conflict"),
          );
        } else {
          setActionError(
            pickErrorMessage(error) ?? t("workbookReview.decideFailed"),
          );
        }
      } finally {
        // 刷新完成前保持禁用，避免旧复核包（旧 revision）上的二次提交。
        await refresh();
        setSubmitting(false);
      }
    },
    [catalogId, refresh, t],
  );

  /** 批量决策：后端无批量端点 ⇒ 前端按条循环调用决策端点。 */
  const decideBatch = useCallback(
    async (action: "CONFIRM" | "REJECT") => {
      const targets = (bundle?.relations ?? []).filter(
        (row) => row.reviewStatus === "CANDIDATE" && selectedIds.includes(row.id),
      );
      if (targets.length === 0) return;
      setSubmitting(true);
      setActionError(null);
      setConflictMessage(null);
      let ok = 0;
      let failed = 0;
      for (const relation of targets) {
        try {
          await decideRelation(catalogId, relation.id, {
            action,
            expectedRevision: relation.revision,
          });
          ok += 1;
        } catch (error: unknown) {
          failed += 1;
          if (statusOf(error) === HTTP_CONFLICT) {
            setConflictMessage(
              pickErrorMessage(error) ?? t("workbookReview.conflict"),
            );
          } else {
            setActionError(
              pickErrorMessage(error) ?? t("workbookReview.decideFailed"),
            );
          }
        }
      }
      // 结果口径：全成功 ⇒ success；部分失败 ⇒ warning；全失败 ⇒ error。
      const notify =
        failed === 0 ? message.success : ok === 0 ? message.error : message.warning;
      void notify(t("workbookReview.batchDone", { ok, failed }));
      setSelectedIds([]);
      // 刷新完成前保持禁用（与三个单条 handler 一致）。
      await refresh();
      setSubmitting(false);
    },
    [bundle, catalogId, refresh, selectedIds, t],
  );

  const closeIssue = useCallback(
    async (issue: WorkbookIssueRow) => {
      setSubmitting(true);
      setActionError(null);
      try {
        await resolveIssue(catalogId, issue.id);
        void message.success(t("workbookReview.issueResolved"));
      } catch (error: unknown) {
        setActionError(
          pickErrorMessage(error) ?? t("workbookReview.resolveFailed"),
        );
      } finally {
        await refresh();
        setSubmitting(false);
      }
    },
    [catalogId, refresh, t],
  );

  const applyTemplate = useCallback(async () => {
    if (!templateKey) return;
    setSubmitting(true);
    setActionError(null);
    try {
      await reassignTemplate(catalogId, templateKey);
      void message.success(
        t("workbookReview.templateApplied", { key: templateKey }),
      );
      setTemplateKey(undefined);
    } catch (error: unknown) {
      setActionError(
        pickErrorMessage(error) ?? t("workbookReview.reassignFailed"),
      );
    } finally {
      await refresh();
      setSubmitting(false);
    }
  }, [catalogId, refresh, t, templateKey]);

  const evidenceById = useMemo(() => {
    const map = new Map<number, WorkbookReviewBundle["evidence"][number]>();
    for (const row of bundle?.evidence ?? []) map.set(row.id, row);
    return map;
  }, [bundle]);

  /** 证据 id → 命中它的关系的匹配依据（左栏「匹配依据」）。 */
  const matchBasisByEvidenceId = useMemo(() => {
    const map = new Map<number, string[]>();
    for (const relation of bundle?.relations ?? []) {
      if (relation.evidenceId == null || !relation.matchBasis) continue;
      const list = map.get(relation.evidenceId) ?? [];
      list.push(relation.matchBasis);
      map.set(relation.evidenceId, list);
    }
    return map;
  }, [bundle]);

  const templateCandidates = bundle?.templateCandidates ?? [];
  const templateUnmatched = bundle !== null && bundle.templateStatus !== "MATCHED";

  return (
    <div style={{ padding: 24 }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: 16,
        }}
      >
        <Space>
          <strong>{t("workbookReview.title")}</strong>
          <Text type="secondary">
            {t("workbookReview.catalogId")}：{rawCatalogId}
          </Text>
          <Button size="small" onClick={() => void navigate("/documents")}>
            {t("workbookReview.backToDocuments")}
          </Button>
        </Space>
        <Button loading={loading} onClick={() => void refresh()}>
          {t("common.refresh")}
        </Button>
      </div>

      {!isAdmin && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("workbookReview.adminOnly")}
        />
      )}
      {loadError && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("workbookReview.loadFailed")}
          description={loadError}
        />
      )}
      {conflictMessage && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={conflictMessage}
        />
      )}
      {actionError && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={actionError}
        />
      )}

      {bundle && templateUnmatched && (
        <Card size="small" style={{ marginBottom: 12 }}>
          <Alert
            type="warning"
            showIcon
            style={{ marginBottom: 8 }}
            message={t("workbookReview.templateUnmatched")}
          />
          {isAdmin && (
            <Space wrap>
              <Select
                style={{ width: 320 }}
                placeholder={t("workbookReview.templateSelect")}
                value={templateKey}
                onChange={(value) => setTemplateKey(value)}
                options={templateCandidates.map((candidate) => ({
                  value: candidate.templateKey,
                  label: `${candidate.templateName}（${candidate.templateKey}·${candidate.score.toFixed(2)}）`,
                }))}
              />
              <Button
                type="primary"
                loading={submitting}
                disabled={!templateKey}
                onClick={() => void applyTemplate()}
              >
                {t("workbookReview.templateReselect")}
              </Button>
            </Space>
          )}
        </Card>
      )}

      {bundle && (
        <Row gutter={16}>
          <Col span={8}>
            <Card size="small" title={t("workbookReview.evidenceTitle")}>
              <WorkInstructionEvidenceList
                evidence={bundle.evidence}
                matchBasisByEvidenceId={matchBasisByEvidenceId}
              />
            </Card>
          </Col>
          <Col span={16}>
            <Card
              size="small"
              title={t("workbookReview.relationsTitle")}
              extra={
                isAdmin ? (
                  <Space>
                    <Text type="secondary">
                      {t("workbookReview.selectedCount", {
                        count: selectedIds.length,
                      })}
                    </Text>
                    <Button
                      size="small"
                      type="primary"
                      disabled={submitting || selectedIds.length === 0}
                      onClick={() => void decideBatch("CONFIRM")}
                    >
                      {t("workbookReview.batchConfirm")}
                    </Button>
                    <Button
                      size="small"
                      danger
                      disabled={submitting || selectedIds.length === 0}
                      onClick={() => void decideBatch("REJECT")}
                    >
                      {t("workbookReview.batchReject")}
                    </Button>
                  </Space>
                ) : null
              }
            >
              <WorkInstructionRelationTable
                relations={bundle.relations}
                evidenceById={evidenceById}
                loading={loading}
                canDecide={isAdmin}
                busy={submitting}
                selectedIds={selectedIds}
                onSelectedIdsChange={setSelectedIds}
                onDecide={(relation, action) => void decide(relation, action)}
              />
            </Card>
          </Col>
        </Row>
      )}

      {bundle && (
        <Card
          size="small"
          style={{ marginTop: 16 }}
          title={t("workbookReview.issuesTitle")}
        >
          <WorkInstructionIssuesList
            issues={bundle.issues}
            canResolve={isAdmin}
            busy={submitting}
            onResolve={(issue) => void closeIssue(issue)}
          />
        </Card>
      )}
    </div>
  );
}
