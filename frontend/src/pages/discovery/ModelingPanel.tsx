/** ONT-08 · AI 辅助本体建模 —— 候选审核面板（挂在本体发现工作台的页签里）。
 *
 * 业务在这里逐条处置 AI 提出的建模候选：**接受 / 修改 / 合并 / 驳回**。
 *
 * 口径（与后端一致，前端不得自己解释）：
 * - **接受 / 修改只生成草稿**（INT-02）⇒ 生效本体在发布前**一个字都不变**；
 * - **无来源候选不可采纳**（后端 409）⇒ 前端不给「接受」按钮；
 * - **关系 / 规则候选当前不可落草稿**（409 `ONT08_EDIT_NOT_DRAFTABLE`）
 *   ⇒ 前端照实回显后端的错误码，不静默吞掉；
 * - **驳回保留历史** ⇒ 处置流水可查（事件列表）。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Empty,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import { useTranslation } from "../../i18n";
import {
  acceptModelingCandidate,
  createModelingRun,
  getModelingBaseline,
  listModelingCandidateEvents,
  listModelingCandidates,
  listModelingRuns,
  mergeModelingCandidate,
  modifyModelingCandidate,
  rejectModelingCandidate,
  type ModelingBaseline,
  type ModelingCandidate,
  type ModelingCandidateEvent,
  type ModelingRun,
} from "../../api/ontologyModeling";
import { listSources, type DiscoverySource } from "../../api/discoveryAdmin";
import { buildModelingColumns } from "./modelingColumns";
import { ModelingIntro } from "./modelingIntro";
import {
  buildScopeOptionLabel,
  errorHintFor,
  eventActionLabel,
  explainTargetKey,
} from "./modelingLabels";
import { useTablePagination } from "../../utils/useTablePagination";

const { Text, Paragraph } = Typography;

/** 处置动作（模态框类型）。 */
type ActionKind = "accept" | "modify" | "merge" | "reject";

interface ActionTarget {
  kind: ActionKind;
  candidate: ModelingCandidate;
}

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
  const [starting, setStarting] = useState(false);
  const { pagination } = useTablePagination();

  const loadRuns = useCallback(async () => {
    try {
      const rows = await listModelingRuns({ limit: 50 });
      setRuns(rows);
      setAccessDenied(false);
      setScopeKey((current) => {
        if (current !== undefined) return current;
        return rows[0]?.scopeKey;
      });
    } catch (error: unknown) {
      setRuns([]);
      setAccessDenied(errorStatus(error) === 403);
    }
  }, []);

  const loadCandidates = useCallback(async (key: string | undefined) => {
    setLoading(true);
    try {
      setCandidates(await listModelingCandidates({ scopeKey: key }));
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
    setEvents([]);
  }, [scopeKey, loadCandidates, loadBaseline]);

  const openHistory = useCallback(async (candidate: ModelingCandidate) => {
    try {
      setEvents(await listModelingCandidateEvents(candidate.id));
    } catch {
      setEvents([]);
    }
  }, []);

  /** 发现源清单（发起建模用；取不到就退化为「只能选全部有权表」）。 */
  const loadSources = useCallback(async () => {
    try {
      const page = await listSources({ limit: 100 });
      setSources(page.rows);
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
      setNote("");
      setPatchText(
        kind === "modify" ? JSON.stringify(candidate.payload ?? {}, null, 2) : "",
      );
      setMergedIntoKey("");
      setTarget({ kind, candidate });
    },
    [],
  );

  const openStart = useCallback(() => {
    setStartOpen(true);
    void loadSources();
  }, [loadSources]);

  /** 发起一次建模提取（**只产出候选** ⇒ 不写生效表、不发布）。 */
  const startRun = useCallback(async () => {
    if (sourceId === undefined) {
      message.error(t("ontologyModeling.sourceRequired"));
      return;
    }
    setStarting(true);
    try {
      const tableNames = tableNamesText
        .split(",")
        .map((item) => item.trim())
        .filter((item) => item.length > 0);
      const run = await createModelingRun({
        sourceId,
        tableNames: tableNames.length > 0 ? tableNames : null,
      });
      message.success(t("ontologyModeling.started"));
      setStartOpen(false);
      setTableNamesText("");
      await loadRuns();
      setScopeKey(run.scopeKey);
    } catch (error: unknown) {
      message.error(describeError(error, t));
    } finally {
      setStarting(false);
    }
  }, [sourceId, tableNamesText, loadRuns, t]);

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
    setBusy(true);
    try {
      const candidateId = target.candidate.id;
      if (target.kind === "accept") {
        await acceptModelingCandidate(candidateId, { note: note || null });
      } else if (target.kind === "modify") {
        const patch = parsePatch(patchText);
        if (patch === null) {
          message.error(t("ontologyModeling.badPatch"));
          return;
        }
        await modifyModelingCandidate(candidateId, {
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
      message.success(t("ontologyModeling.actionDone"));
      setTarget(null);
      setNote("");
      await loadCandidates(scopeKey);
      await loadBaseline(scopeKey);
    } catch (error: unknown) {
      message.error(describeError(error, t));
    } finally {
      setBusy(false);
    }
  }, [target, note, patchText, mergedIntoKey, scopeKey, loadCandidates, loadBaseline, t]);

  return (
    <Space direction="vertical" size={12} style={{ width: "100%" }}>
      <ModelingIntro t={t} />

      {accessDenied ? (
        <Alert
          type="warning"
          showIcon
          data-testid="ontology-modeling-admin-required"
          message={t("ontologyModeling.adminRequired")}
          description={t("ontologyModeling.adminRequiredDesc")}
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

      <Card size="small" title={t("ontologyModeling.baselineTitle")}>
        {baseline ? (
          <Space direction="vertical" size={4} style={{ width: "100%" }}>
            <Descriptions size="small" column={4} bordered>
              <Descriptions.Item label={t("ontologyModeling.truthVersion")}>
                {baseline.truthVersion}
              </Descriptions.Item>
              <Descriptions.Item label={t("ontologyModeling.recommended")}>
                {baseline.totalRecommended}
              </Descriptions.Item>
              <Descriptions.Item label={t("ontologyModeling.correct")}>
                {baseline.totalCorrect}
              </Descriptions.Item>
              <Descriptions.Item label={t("ontologyModeling.missed")}>
                {baseline.totalMissed}
              </Descriptions.Item>
              <Descriptions.Item label={t("ontologyModeling.falsePositive")}>
                {baseline.totalFalsePositive}
              </Descriptions.Item>
              <Descriptions.Item label={t("ontologyModeling.decided")}>
                {baseline.decided}
              </Descriptions.Item>
              <Descriptions.Item label={t("ontologyModeling.adopted")}>
                {baseline.adopted}
              </Descriptions.Item>
              <Descriptions.Item label={t("ontologyModeling.adoptionRate")}>
                {baseline.adoptionRate === null
                  ? t("ontologyModeling.unknown")
                  : `${(baseline.adoptionRate * 100).toFixed(1)}%`}
              </Descriptions.Item>
              <Descriptions.Item label={t("ontologyModeling.elapsed")}>
                {baseline.elapsedMs} ms
              </Descriptions.Item>
              <Descriptions.Item label={t("ontologyModeling.scopeNote")} span={3}>
                <Text type="secondary">{baseline.scopeNote}</Text>
              </Descriptions.Item>
            </Descriptions>
            <Text type="secondary">{t("ontologyModeling.baselineNote")}</Text>
          </Space>
        ) : (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} />
        )}
      </Card>

      <Card size="small" title={t("ontologyModeling.candidateTitle")}>
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          <Space wrap>
            <Text>
              {t("ontologyModeling.scope")}
              <Text type="secondary">
                {`（${t("ontologyModeling.fieldBelongs.scope")}）`}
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
                <Space direction="vertical" size={6} style={{ width: "100%" }}>
                  <Paragraph>
                    <Text strong>{t("ontologyModeling.payload")}</Text>
                    <Text type="secondary">
                      {" "}
                      {t("ontologyModeling.payloadHint")}
                    </Text>
                    <pre style={{ margin: 0, whiteSpace: "pre-wrap" }}>
                      {JSON.stringify(row.payload ?? {}, null, 2)}
                    </pre>
                  </Paragraph>
                  <Paragraph>
                    <Text strong>{t("ontologyModeling.history")}</Text>
                    <Button
                      size="small"
                      style={{ marginLeft: 8 }}
                      onClick={() => void openHistory(row)}
                    >
                      {t("ontologyModeling.loadHistory")}
                    </Button>
                  </Paragraph>
                  {events.length > 0 && (
                    <Space direction="vertical" size={2}>
                      {events.map((event) => (
                        <Tag key={event.id}>
                          {`${eventActionLabel(event.action, t)}（${event.action}）`}
                          {" · "}
                          {event.actor}
                          {" · "}
                          {event.createdTime ?? ""}
                        </Tag>
                      ))}
                    </Space>
                  )}
                </Space>
              ),
            }}
          />
        </Space>
      </Card>

      <Modal
        open={target !== null}
        title={target ? actionTitle(target.kind, t) : ""}
        onCancel={() => setTarget(null)}
        onOk={() => void submit()}
        confirmLoading={busy}
        okText={t("common.confirm")}
        cancelText={t("common.cancel")}
      >
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          {target ? (
            <>
              <Text>
                <Text strong>
                  {t("ontologyModeling.actionTargetLabel")}
                </Text>
                {" "}
                {describeTargetKey(target.candidate.targetKey, t)}
              </Text>
              <Text type="secondary">
                {t(`ontologyModeling.actionModalHint.${target.kind}`)}
              </Text>
            </>
          ) : null}
          {target?.kind === "merge" && (
            <>
              <Text>
                {t("ontologyModeling.mergeTarget")}
                <Text type="secondary">
                  {`（${t("ontologyModeling.fieldBelongs.mergeTarget")}）`}
                </Text>
              </Text>
              <Input
                value={mergedIntoKey}
                placeholder="class:PurOrderExisting"
                onChange={(event) => setMergedIntoKey(event.target.value)}
              />
            </>
          )}
          {target?.kind === "modify" && (
            <>
              <Text>
                {t("ontologyModeling.patchHint")}
                <Text type="secondary">
                  {`（${t("ontologyModeling.fieldBelongs.patch")}）`}
                </Text>
              </Text>
              <Input.TextArea
                rows={8}
                value={patchText}
                onChange={(event) => setPatchText(event.target.value)}
              />
            </>
          )}
          <Text>
            {t("ontologyModeling.note")}
            <Text type="secondary">
              {`（${t("ontologyModeling.fieldBelongs.note")}）`}
            </Text>
          </Text>
          <Input.TextArea
            rows={3}
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
        </Space>
      </Modal>

      <Modal
        open={startOpen}
        title={t("ontologyModeling.startTitle")}
        onCancel={() => setStartOpen(false)}
        onOk={() => void startRun()}
        confirmLoading={starting}
        okText={t("ontologyModeling.start")}
        cancelText={t("common.cancel")}
      >
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          <Text>
            {t("ontologyModeling.source")}
            <Text type="secondary">
              {`（${t("ontologyModeling.fieldBelongs.source")}）`}
            </Text>
          </Text>
          <Select
            data-testid="ontology-modeling-source"
            style={{ width: "100%" }}
            placeholder={t("ontologyModeling.sourcePlaceholder")}
            value={sourceId}
            options={sources.map((source) => ({
              value: source.id,
              label: `${source.name} (#${source.id})`,
            }))}
            onChange={(value: number | undefined) => setSourceId(value)}
          />
          <Text>
            {t("ontologyModeling.tableNames")}
            <Text type="secondary">
              {`（${t("ontologyModeling.fieldBelongs.tableNames")}）`}
            </Text>
          </Text>
          <Input
            data-testid="ontology-modeling-tables"
            placeholder={t("ontologyModeling.tableNamesPlaceholder")}
            value={tableNamesText}
            onChange={(event) => setTableNamesText(event.target.value)}
          />
          <Text type="secondary">{t("ontologyModeling.tableNamesHint")}</Text>
        </Space>
      </Modal>
    </Space>
  );
}

/** 目标键的**中文说明 + 原键**（弹窗里告诉用户正在处置什么）。 */
function describeTargetKey(
  targetKey: string,
  t: (key: string) => string,
): string {
  const explained = explainTargetKey(targetKey, t);
  return `${explained.kindLabel} ${explained.detail} · ${explained.raw}`;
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

function actionTitle(
  kind: ActionKind,
  t: (key: string) => string,
): string {
  if (kind === "accept") return t("ontologyModeling.accept");
  if (kind === "modify") return t("ontologyModeling.modify");
  if (kind === "merge") return t("ontologyModeling.merge");
  return t("ontologyModeling.reject");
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
  const base = `${t("ontologyModeling.actionFailed")}：${raw}`;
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
