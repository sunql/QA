/** ONT-08 · AI 辅助本体建模 —— 候选审核面板（挂在本体发现工作台的页签里）。
 *
 * 业务在这里逐条处置 AI 提出的建模候选：**接受 / 修改 / 合并 / 驳回**。
 *
 * 口径（与后端一致，前端不得自己解释）：
 * - **接受 / 修改只生成草稿**（INT-02）⇒ 生效本体在发布前**一个字都不变**；
 * - **无来源候选不可采纳**（后端 409）⇒ 前端不给「接受」按钮；
 * - **规则候选不走普通接受 / 修改**：在展开详情用专用动作「转业务规则草稿」
 *   （`POST /api/v1/business-rules/from-candidate/{id}`，只生成规则草稿）；
 *   普通接受对 RULE 仍 409 `ONT08_EDIT_NOT_DRAFTABLE`；
 * - **关系候选已接 C1 的 SEMANTIC_RELATION 草稿**（V1.5.2）⇒ 可接受 / 修改；
 * - **驳回保留历史** ⇒ 处置流水可查（事件列表）；**草稿可回读**（只读）。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Empty,
  Select,
  Space,
  Table,
  Typography,
  message,
} from "antd";
import { useTranslation } from "../../i18n";
import {
  acceptModelingCandidate,
  createModelingRun,
  getKnowledgeDraft,
  getModelingBaseline,
  listModelingCandidateEvents,
  listModelingCandidates,
  listModelingRuns,
  mergeModelingCandidate,
  modifyModelingCandidate,
  rejectModelingCandidate,
  type KnowledgeDraftGroup,
  type ModelingBaseline,
  type ModelingCandidate,
  type ModelingCandidateEvent,
  type ModelingRun,
} from "../../api/ontologyModeling";
import { listSources, type DiscoverySource } from "../../api/discoveryAdmin";
import {
  createBusinessRuleFromCandidate,
  type RuleCandidateReviewResult,
} from "../../api/businessRules";
import { buildModelingColumns } from "./modelingColumns";
import {
  ModelingActionModal,
  type ActionKind,
  type ActionTarget,
} from "./modelingActionModal";
import { ModelingBaselineCard } from "./modelingBaselineCard";
import { ModelingCandidateDetail } from "./modelingCandidateDetail";
import {
  ModelingDraftNotice,
  ModelingHelpContent,
} from "./modelingIntro";
import HelpDrawer from "../../components/common/HelpDrawer";
import {
  buildScopeOptionLabel,
  errorHintFor,
} from "./modelingLabels";
import { ruleStatusLabel } from "./ruleCandidate";
import { ModelingStartModal } from "./modelingStartModal";
import { useTablePagination } from "../../utils/useTablePagination";
import { AppNavLink } from "../../components/AppNavLink";
import {
  buildDraftManagementPath,
  isKnowledgeDraftKey,
} from "../../utils/draftLinks";

const { Text } = Typography;

export default function ModelingPanel() {
  const { t } = useTranslation();
  const [runs, setRuns] = useState<ModelingRun[]>([]);
  const [scopeKey, setScopeKey] = useState<string | undefined>();
  const [candidates, setCandidates] = useState<ModelingCandidate[]>([]);
  const [baseline, setBaseline] = useState<ModelingBaseline | null>(null);
  const [events, setEvents] = useState<ModelingCandidateEvent[]>([]);
  const [target, setTarget] = useState<ActionTarget | null>(null);
  const [note, setNote] = useState("");
  const [mergedIntoKey, setMergedIntoKey] = useState("");
  const [patchText, setPatchText] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  // 建模接口**全部 admin-only** ⇒ 非管理员拿到的是 403。
  // ⚠ 此前所有 catch 都是空的 ⇒ 普通用户看到的是「一片空白」，像是功能坏了
  //   （2026-12-26 用户实测：「AI 建模没法使用」）⇒ 必须把「无权」显式说出来。
  const [accessDenied, setAccessDenied] = useState(false);
  // 「发起建模」（POST /ontology-modeling/runs）—— 此前**前端根本没有这个入口**
  // ⇒ 页面上永远没有运行 ⇒ 候选/基线恒为空 ⇒ 同样表现为「没法使用」。
  const [startOpen, setStartOpen] = useState(false);
  const [sources, setSources] = useState<DiscoverySource[]>([]);
  const [sourceId, setSourceId] = useState<number | undefined>();
  const [tableNamesText, setTableNamesText] = useState("");
  const [documentIdsText, setDocumentIdsText] = useState("");
  const [starting, setStarting] = useState(false);
  // 草稿回读（只读）：接受候选后确认「到底落了什么草稿」。
  const [draft, setDraft] = useState<KnowledgeDraftGroup | null>(null);
  const [draftLoading, setDraftLoading] = useState(false);
  // 接受 / 修改后接受**成功**才记录可点的草稿键（失败 / 仅预检不显示链接）。
  const [createdDraftKey, setCreatedDraftKey] = useState<string | null>(null);
  // RULE 候选转业务规则草稿的 201 回执（按 RuleCandidateReviewRead 映射）。
  const [ruleOutcome, setRuleOutcome] =
    useState<RuleCandidateReviewResult | null>(null);
  // 处置序号：切换候选 / 取消 / 切范围时递增 ⇒ 丢弃迟到的旧响应。
  const actionSeqRef = useRef(0);
  const { pagination } = useTablePagination();

  const loadRuns = useCallback(async () => {
    try {
      const rows = await listModelingRuns({ limit: 50 });
      // ⚠️ **防御性归一**：载荷形状不对（不是数组）⇒ 退化成空列表，
      //   绝不让 `runs.map` 在渲染期抛错 ⇒ **整页白屏**（2026-12-26 用户实测
      //   「AI 建模没法使用」的同类故障）。
      const safeRuns = Array.isArray(rows) ? rows : [];
      setRuns(safeRuns);
      setAccessDenied(false);
      setScopeKey((current) => {
        if (current !== undefined) return current;
        return safeRuns[0]?.scopeKey;
      });
    } catch (error: unknown) {
      setRuns([]);
      setAccessDenied(errorStatus(error) === 403);
    }
  }, []);

  const loadCandidates = useCallback(async (key: string | undefined) => {
    setLoading(true);
    try {
      const rows = await listModelingCandidates({ scopeKey: key });
      setCandidates(Array.isArray(rows) ? rows : []);
    } catch {
      setCandidates([]);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadBaseline = useCallback(async (key: string | undefined) => {
    try {
      setBaseline(await getModelingBaseline({ scopeKey: key }));
    } catch {
      setBaseline(null);
    }
  }, []);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns]);

  useEffect(() => {
    void loadCandidates(scopeKey);
    void loadBaseline(scopeKey);
    // 切换范围 ⇒ 关闭在途模态框并丢弃迟到响应（不把旧范围的结果写到新范围）。
    actionSeqRef.current += 1;
    setTarget(null);
    setBusy(false);
    setEvents([]);
    setDraft(null);
    setRuleOutcome(null);
    setCreatedDraftKey(null);
  }, [scopeKey, loadCandidates, loadBaseline]);

  /** 草稿回读（只读；失败照实回显，不静默吞掉）。 */
  const loadDraft = useCallback(
    async (draftRef: string) => {
      setDraftLoading(true);
      try {
        setDraft(await getKnowledgeDraft(draftRef));
      } catch (error: unknown) {
        setDraft(null);
        message.error(describeError(error, t));
      } finally {
        setDraftLoading(false);
      }
    },
    [t],
  );

  const openHistory = useCallback(async (candidate: ModelingCandidate) => {
    try {
      const rows = await listModelingCandidateEvents(candidate.id);
      setEvents(Array.isArray(rows) ? rows : []);
    } catch {
      setEvents([]);
    }
  }, []);

  /** 发现源清单（发起建模用；取不到就退化为「只能选全部有权表」）。 */
  const loadSources = useCallback(async () => {
    try {
      const page = await listSources({ limit: 100 });
      // ⚠️ 同上：`page.rows` 形状不对 ⇒ 退化成空列表（否则 `options` 渲染期炸）。
      setSources(Array.isArray(page?.rows) ? page.rows : []);
    } catch {
      setSources([]);
    }
  }, []);

  /**
   * 打开处置弹窗 —— ⚠️ **每次都要清空上一次填的备注 / 补丁 / 合并目标**。
   * 此前只在提交成功后清 note ⇒ 在 A 上写了备注、取消、再点 B ⇒ **B 带着 A 的备注**
   * （2026-12-26 用户实测：备注会「串行」到别的记录上）。
   */
  const openAction = useCallback(
    (kind: ActionKind, candidate: ModelingCandidate) => {
      // 切换候选 ⇒ 让上一个在途请求的迟到响应失效。
      actionSeqRef.current += 1;
      setBusy(false);
      setNote("");
      setPatchText(
        kind === "modify" ? JSON.stringify(candidate.payload ?? {}, null, 2) : "",
      );
      setMergedIntoKey("");
      setTarget({ kind, candidate });
    },
    [],
  );

  /** 关闭处置弹窗（取消 / 完成后）⇒ 同时作废在途响应。 */
  const closeAction = useCallback(() => {
    actionSeqRef.current += 1;
    setBusy(false);
    setTarget(null);
  }, []);

  const openStart = useCallback(() => {
    setStartOpen(true);
    void loadSources();
  }, [loadSources]);

  /** 模型未生成有效规则定义时：用所属运行的范围重开「发起建模」（重新生成入口）。 */
  const regenerateForCandidate = useCallback(
    (candidate: ModelingCandidate) => {
      const run = runs.find((item) => item.id === candidate.runId);
      const rawSourceId = Array.isArray(run?.sourceIds) ? run?.sourceIds[0] : undefined;
      const parsedSourceId =
        rawSourceId === undefined || rawSourceId === null ? NaN : Number(rawSourceId);
      setSourceId(Number.isFinite(parsedSourceId) ? parsedSourceId : undefined);
      setTableNamesText(
        Array.isArray(run?.tableNames) ? run.tableNames.map(String).join(", ") : "",
      );
      setDocumentIdsText(
        Array.isArray(run?.documentIds)
          ? run.documentIds.map(String).join(", ")
          : "",
      );
      setStartOpen(true);
      void loadSources();
    },
    [runs, loadSources],
  );

  /** 发起一次建模提取（**只产出候选** ⇒ 不写生效表、不发布）。 */
  const startRun = useCallback(async () => {
    if (sourceId === undefined) {
      message.error(t("ontologyModeling.sourceRequired"));
      return;
    }
    setStarting(true);
    try {
      const tableNames = splitList(tableNamesText);
      const documentIds = splitList(documentIdsText);
      const run = await createModelingRun({
        sourceId,
        tableNames: tableNames.length > 0 ? tableNames : null,
        documentIds: documentIds.length > 0 ? documentIds : null,
      });
      message.success(t("ontologyModeling.started"));
      setStartOpen(false);
      setTableNamesText("");
      setDocumentIdsText("");
      await loadRuns();
      setScopeKey(run.scopeKey);
    } catch (error: unknown) {
      message.error(describeError(error, t));
    } finally {
      setStarting(false);
    }
  }, [sourceId, tableNamesText, documentIdsText, loadRuns, t]);

  const columns = useMemo(
    () =>
      buildModelingColumns(t, {
        onAccept: (candidate) => openAction("accept", candidate),
        onModify: (candidate) => openAction("modify", candidate),
        onMerge: (candidate) => openAction("merge", candidate),
        onReject: (candidate) => openAction("reject", candidate),
      }),
    [openAction, t],
  );

  const submit = useCallback(async () => {
    if (!target) return;
    const seq = ++actionSeqRef.current;
    setBusy(true);
    setCreatedDraftKey(null);
    try {
      const candidateId = target.candidate.id;
      if (target.kind === "rule") {
        const result = await createBusinessRuleFromCandidate(candidateId);
        // 切换候选 / 取消后到达的迟到响应：直接丢弃（不写结果、不刷新提示）。
        if (seq !== actionSeqRef.current) return;
        setRuleOutcome(result);
        message.success(
          t("ontologyModeling.ruleDraftConverted", {
            code: result.rule.code,
            version: result.rule.version,
          }),
        );
        setTarget(null);
        await loadCandidates(scopeKey);
        await loadBaseline(scopeKey);
        return;
      }
      let outcome: { draftRef?: string | null } | null = null;
      if (target.kind === "accept") {
        outcome = await acceptModelingCandidate(candidateId, { note: note || null });
      } else if (target.kind === "modify") {
        const patch = parsePatch(patchText);
        if (patch === null) {
          message.error(t("ontologyModeling.badPatch"));
          return;
        }
        outcome = await modifyModelingCandidate(candidateId, {
          payloadPatch: patch,
          note: note || null,
        });
      } else if (target.kind === "merge") {
        if (!mergedIntoKey.trim()) {
          message.error(t("ontologyModeling.mergeTargetRequired"));
          return;
        }
        await mergeModelingCandidate(candidateId, {
          mergedIntoKey: mergedIntoKey.trim(),
          note: note || null,
        });
      } else {
        await rejectModelingCandidate(candidateId, { note: note || null });
      }
      if (seq !== actionSeqRef.current) return;
      // 仅当是**真实知识草稿键**时才显示「前往草稿管理」（rule: / 候选号被拒）。
      if (
        (target.kind === "accept" || target.kind === "modify") &&
        isKnowledgeDraftKey(outcome?.draftRef)
      ) {
        setCreatedDraftKey(outcome.draftRef);
      }
      message.success(t("ontologyModeling.actionDone"));
      setTarget(null);
      setNote("");
      await loadCandidates(scopeKey);
      await loadBaseline(scopeKey);
    } catch (error: unknown) {
      if (seq !== actionSeqRef.current) return;
      // 失败保留输入（模态框与字段值都不清空）⇒ 用户可改完重试。
      message.error(describeError(error, t));
    } finally {
      if (seq === actionSeqRef.current) setBusy(false);
    }
  }, [target, note, patchText, mergedIntoKey, scopeKey, loadCandidates, loadBaseline, t]);

  return (
    <Space direction="vertical" size={12} style={{ width: "100%" }}>
      <div
        style={{
          display: "flex",
          gap: 12,
          alignItems: "flex-start",
          flexWrap: "wrap",
        }}
      >
        <div style={{ flex: "1 1 320px" }}>
          <ModelingDraftNotice t={t} />
        </div>
        <HelpDrawer
          title={t("ui02.help.title", { page: t("ontologyModeling.tabTitle") })}
          triggerAriaLabel={t("ui02.help.triggerLabel", {
            page: t("ontologyModeling.tabTitle"),
          })}
          triggerTestId="ui02-modeling-help-trigger"
          drawerTestId="ui02-modeling-help-content"
        >
          <ModelingHelpContent t={t} />
        </HelpDrawer>
      </div>

      {accessDenied ? (
        <Alert
          type="warning"
          showIcon
          data-testid="ontology-modeling-admin-required"
          message={t("ontologyModeling.adminRequired")}
          description={t("ontologyModeling.adminRequiredDesc")}
        />
      ) : null}

      {createdDraftKey ? (
        <Alert
          type="success"
          showIcon
          data-testid="ontology-modeling-draft-created"
          message={
            <Space wrap>
              <Text>{t("ontologyModeling.draftCreatedForManagement")}</Text>
              <Text code>{createdDraftKey}</Text>
              <AppNavLink
                to={buildDraftManagementPath(createdDraftKey)}
                testId="ontology-modeling-open-draft-management"
              >
                {t("ontologyModeling.openDraftManagement")}
              </AppNavLink>
            </Space>
          }
          description={t("ontologyModeling.draftManagementHint")}
        />
      ) : null}

      {ruleOutcome ? (
        <Alert
          type="success"
          showIcon
          data-testid="ontology-modeling-rule-draft-created"
          message={
            <Space wrap>
              <Text data-testid="ontology-modeling-rule-draft-summary">
                {t("ontologyModeling.ruleDraftCreated", {
                  code: ruleOutcome.rule.code,
                  version: ruleOutcome.rule.version,
                  status: ruleStatusLabel(ruleOutcome.rule.status, t),
                })}
              </Text>
              <Text code>{ruleOutcome.draftRef}</Text>
              <Text type="secondary">
                {t("ontologyModeling.ruleDraftCandidate", {
                  candidateId: ruleOutcome.candidateId,
                })}
              </Text>
            </Space>
          }
          description={t("ontologyModeling.ruleDraftHint")}
        />
      ) : null}

      <Card size="small" title={t("ontologyModeling.runTitle")}>
        <Space wrap>
          <Button
            type="primary"
            data-testid="ontology-modeling-start"
            disabled={accessDenied}
            onClick={openStart}
          >
            {t("ontologyModeling.start")}
          </Button>
          <Text type="secondary">{t("ontologyModeling.startHint")}</Text>
        </Space>
      </Card>

      <ModelingBaselineCard baseline={baseline} t={t} />

      <Card size="small" title={t("ontologyModeling.candidateTitle")}>
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          <Space wrap>
            <Text>
              {t("ontologyModeling.scope")}
              <Text type="secondary">
                {t("ontologyModeling.fieldBelongs.scope")}
              </Text>
            </Text>
            <Select
              style={{ minWidth: 320 }}
              allowClear
              placeholder={t("ontologyModeling.scopePlaceholder")}
              value={scopeKey}
              options={runs.map((run) => ({
                value: run.scopeKey,
                label: buildScopeOptionLabel(run, t),
              }))}
              onChange={(value) => setScopeKey(value)}
            />
            <Button onClick={() => void loadRuns()}>{t("common.refresh")}</Button>
          </Space>

          <Table<ModelingCandidate>
            rowKey="id"
            size="small"
            loading={loading}
            columns={columns}
            dataSource={candidates}
            pagination={pagination}
            scroll={{ x: 1600 }}
            locale={{
              emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} />,
            }}
            expandable={{
              expandedRowRender: (row) => (
                <ModelingCandidateDetail
                  candidate={row}
                  events={events}
                  draft={draft && draft.draftKey === row.draftRef ? draft : null}
                  draftLoading={draftLoading}
                  convertingRule={
                    busy &&
                    target?.kind === "rule" &&
                    target.candidate.id === row.id
                  }
                  t={t}
                  onLoadHistory={(target) => void openHistory(target)}
                  onLoadDraft={(draftRef) => void loadDraft(draftRef)}
                  onConvertRule={(candidate) => openAction("rule", candidate)}
                  onRegenerateRule={regenerateForCandidate}
                />
              ),
            }}
          />
        </Space>
      </Card>

      <ModelingActionModal
        target={target}
        note={note}
        patchText={patchText}
        mergedIntoKey={mergedIntoKey}
        busy={busy}
        t={t}
        onCancel={closeAction}
        onConfirm={() => void submit()}
        onNoteChange={setNote}
        onPatchTextChange={setPatchText}
        onMergedIntoKeyChange={setMergedIntoKey}
      />

      <ModelingStartModal
        open={startOpen}
        sources={sources}
        sourceId={sourceId}
        tableNamesText={tableNamesText}
        documentIdsText={documentIdsText}
        starting={starting}
        t={t}
        onCancel={() => setStartOpen(false)}
        onOk={() => void startRun()}
        onSourceChange={setSourceId}
        onTableNamesChange={setTableNamesText}
        onDocumentIdsChange={setDocumentIdsText}
      />
    </Space>
  );
}

/** 把「逗号分隔」的输入切成长度 > 0 的数组（空 ⇒ 空数组）。 */
function splitList(text: string): string[] {
  return text
    .split(",")
    .map((item) => item.trim())
    .filter((item) => item.length > 0);
}

/** 解析修改载荷（非法 JSON ⇒ ``null`` ⇒ 调用方回显错误）。 */
function parsePatch(text: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(text || "{}");
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
      return null;
    }
    return parsed as Record<string, unknown>;
  } catch {
    return null;
  }
}

/** 把后端错误**照实**回显（含问题码，如 ``ONT08_EDIT_NOT_DRAFTABLE``），
 * 已知错误码**额外给一句「你该怎么办」**（不只抛原始码）。
 */
function describeError(
  error: unknown,
  t: (key: string) => string,
): string {
  const raw =
    typeof error === "object" && error !== null && "message" in error
      ? String((error as { message: unknown }).message)
      : String(error);
  const code = readErrorCode(error);
  const hint = errorHintFor(code, errorStatus(error), t);
  // 保留原码（可反查），并附中文说明 + 怎么办。
  const codePart = code && !raw.includes(code) ? `（${code}）` : "";
  const base = `${t("ontologyModeling.actionFailed")}：${raw}${codePart}`;
  return hint ? `${base}（${hint}）` : base;
}

/** 取业务错误码（`normalizeError` 归一后的 ``AppError.code``）。 */
function readErrorCode(error: unknown): string | undefined {
  const candidate = error as { code?: unknown } | undefined;
  return typeof candidate?.code === "string" ? candidate.code : undefined;
}

/** 取 HTTP 状态码（``normalizeError`` 归一后的 ``AppError.status``）。 */
function errorStatus(error: unknown): number | undefined {
  const candidate = error as { status?: unknown } | undefined;
  return typeof candidate?.status === "number" ? candidate.status : undefined;
}
