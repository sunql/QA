/** 草稿管理 · 投影状态与单目标重放（V1.5.2 C5 · ONT-10）。
 *
 * 口径（与任务书一致）：
 * - 投影四目标分列：DOCUMENT_RELATION / SEMANTIC_RELATION / GRAPH / VECTOR；
 *   缺项单列「缺项（未记录）」；
 * - 「已发布 ≠ 投影全部成功」：发布回执与投影状态分开显示；
 * - 只重放**指定目标**：未选任何目标时提交按钮禁用（客户端再兜底拒空）；
 * - 切换 releaseId 时取消旧请求，旧回执不得覆盖新结果；
 * - 错误文本脱敏展示（``sanitizeProjectionError``）。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  Popconfirm,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "../../../i18n";
import {
  DRAFT_PROJECTION_TARGETS,
  listDraftProjections,
  replayDraftProjections,
  type DraftProjection,
} from "../../../api/knowledgeDrafts";
import {
  extractDraftError,
  sanitizeProjectionError,
} from "./draftLabels";

const { Text } = Typography;

const STATUS_COLOR: Record<string, string> = {
  OK: "success",
  PENDING: "processing",
  FAILED: "error",
  MISSING: "default",
};

export interface DraftProjectionsPanelProps {
  releaseId: number;
  isAdmin: boolean;
  /** 发布回执里带回来的精简投影（先展示，回读后以服务端详情为准）。 */
  initial?: DraftProjection[] | null;
}

function mergeTargets(rows: DraftProjection[]): DraftProjection[] {
  const byTarget = new Map(rows.map((row) => [row.target, row]));
  const ordered: DraftProjection[] = DRAFT_PROJECTION_TARGETS.map(
    (target) => byTarget.get(target) ?? { target, status: "MISSING" },
  );
  const extra = rows.filter(
    (row) => !(DRAFT_PROJECTION_TARGETS as readonly string[]).includes(row.target),
  );
  return [...ordered, ...extra];
}

export function DraftProjectionsPanel({
  releaseId,
  isAdmin,
  initial,
}: DraftProjectionsPanelProps): JSX.Element {
  const { t } = useTranslation();
  const [rows, setRows] = useState<DraftProjection[]>(
    mergeTargets(initial ?? []),
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string>("");
  const [selected, setSelected] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [replayMessage, setReplayMessage] = useState<string>("");
  const sequenceRef = useRef(0);
  const replaySeqRef = useRef(0);
  const replayControllerRef = useRef<AbortController | null>(null);
  const busyRef = useRef(false);

  /** 取消在途重放：中止请求 + 递增序号 ⇒ 迟到响应不得回写。 */
  const cancelPendingReplay = useCallback(() => {
    replaySeqRef.current += 1;
    if (replayControllerRef.current) {
      replayControllerRef.current.abort();
      replayControllerRef.current = null;
    }
    if (busyRef.current) {
      busyRef.current = false;
      setBusy(false);
    }
  }, []);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      cancelPendingReplay();
      const seq = ++sequenceRef.current;
      setLoading(true);
      setError("");
      try {
        const result = await listDraftProjections(releaseId, {
          signal,
          silentErrors: true,
        });
        if (seq !== sequenceRef.current || signal?.aborted) return;
        setRows(mergeTargets(Array.isArray(result) ? result : []));
      } catch (caught: unknown) {
        if (seq !== sequenceRef.current || signal?.aborted) return;
        setError(extractDraftError(caught).message);
      } finally {
        if (seq === sequenceRef.current) setLoading(false);
      }
    },
    [cancelPendingReplay, releaseId],
  );

  useEffect(() => {
    const controller = new AbortController();
    setRows(mergeTargets(initial ?? []));
    setSelected([]);
    setReplayMessage("");
    void load(controller.signal);
    return () => {
      controller.abort();
      cancelPendingReplay();
    };
    // initial 仅作首屏占位；releaseId 变化才重取
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [releaseId, load, cancelPendingReplay]);

  const toggleTarget = useCallback(
    (target: string, checked: boolean) => {
      // 切换目标 ⇒ 取消在途重放，避免旧目标回执覆盖新选择。
      cancelPendingReplay();
      setSelected((prev) =>
        checked
          ? Array.from(new Set([...prev, target]))
          : prev.filter((item) => item !== target),
      );
    },
    [cancelPendingReplay],
  );

  const runReplay = useCallback(async () => {
    if (selected.length === 0 || busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setReplayMessage("");
    setError("");
    const seq = ++replaySeqRef.current;
    const controller = new AbortController();
    replayControllerRef.current = controller;
    try {
      const result = await replayDraftProjections(releaseId, selected, {
        signal: controller.signal,
        silentErrors: true,
      });
      if (seq !== replaySeqRef.current || controller.signal.aborted) return;
      setRows((prev) => mergeTargets(mergeReplay(prev, result)));
      setReplayMessage(t("ontologyDrafts.detail.replayDone"));
    } catch (caught: unknown) {
      if (seq !== replaySeqRef.current || controller.signal.aborted) return;
      setError(extractDraftError(caught).message);
    } finally {
      if (seq === replaySeqRef.current) {
        busyRef.current = false;
        replayControllerRef.current = null;
        setBusy(false);
      }
    }
  }, [releaseId, selected, t]);

  const columns: ColumnsType<DraftProjection> = [
    {
      title: t("ontologyDrafts.detail.projectionTarget"),
      dataIndex: "target",
      width: 170,
      render: (value: string) => (
        <Space direction="vertical" size={0}>
          <Text>{t(`ontologyDrafts.projectionTarget.${value}`) ===
            `ontologyDrafts.projectionTarget.${value}`
            ? value
            : t(`ontologyDrafts.projectionTarget.${value}`)}</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {value}
          </Text>
        </Space>
      ),
    },
    {
      title: t("ontologyDrafts.detail.projectionStatus"),
      dataIndex: "status",
      width: 120,
      render: (value: string) => (
        <Tag color={STATUS_COLOR[value] ?? "default"}>
          {t(`ontologyDrafts.projectionStatus.${value}`) ===
          `ontologyDrafts.projectionStatus.${value}`
            ? value
            : t(`ontologyDrafts.projectionStatus.${value}`)}
          {value !== "MISSING" ? ` ${value}` : ""}
        </Tag>
      ),
    },
    {
      title: t("ontologyDrafts.detail.projectionAttempts"),
      dataIndex: "attempts",
      width: 80,
      render: (value: number | undefined) => value ?? 0,
    },
    {
      title: t("ontologyDrafts.detail.projectionKeys"),
      dataIndex: "objectKeys",
      width: 220,
      render: (keys: string[] | undefined) =>
        keys && keys.length > 0 ? (
          <Text code style={{ fontSize: 12 }}>
            {keys.length > 3 ? `${keys.slice(0, 3).join("、")}…(${keys.length})` : keys.join("、")}
          </Text>
        ) : (
          "—"
        ),
    },
    {
      title: t("ontologyDrafts.detail.projectionError"),
      dataIndex: "lastError",
      render: (value: string | null | undefined) => {
        const safe = sanitizeProjectionError(value);
        return safe ? <Text type="danger">{safe}</Text> : "—";
      },
    },
  ];

  const selectableTargets = DRAFT_PROJECTION_TARGETS.filter(
    (target) => rows.some((row) => row.target === target),
  );

  return (
    <div data-testid="draft-projections-panel">
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 8 }}
        message={t("ontologyDrafts.detail.projectionHint")}
      />
      {error ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 8 }}
          message={t("ontologyDrafts.errors.loadFailed", { message: error })}
          action={
            <Button size="small" onClick={() => void load()}>
              {t("ontologyDrafts.actions.refresh")}
            </Button>
          }
        />
      ) : null}
      {replayMessage ? (
        <Alert type="success" showIcon style={{ marginBottom: 8 }} message={replayMessage} />
      ) : null}
      <Table<DraftProjection>
        rowKey="target"
        size="small"
        loading={loading}
        dataSource={rows}
        columns={columns}
        pagination={false}
        scroll={{ x: 720 }}
        locale={{
          emptyText: t("ontologyDrafts.detail.projectionEmpty"),
        }}
      />
      {isAdmin ? (
        <Space direction="vertical" size={6} style={{ marginTop: 10, width: "100%" }}>
          <Text strong>{t("ontologyDrafts.detail.projectionSelect")}</Text>
          <Space wrap>
            {selectableTargets.map((target) => (
              <Checkbox
                key={target}
                data-testid={`draft-replay-target-${target}`}
                checked={selected.includes(target)}
                onChange={(event) => toggleTarget(target, event.target.checked)}
              >
                {t(`ontologyDrafts.projectionTarget.${target}`) ===
                `ontologyDrafts.projectionTarget.${target}`
                  ? target
                  : t(`ontologyDrafts.projectionTarget.${target}`)}
              </Checkbox>
            ))}
          </Space>
          <Space wrap>
            <Popconfirm
              title={t("ontologyDrafts.detail.replayConfirm")}
              onConfirm={() => void runReplay()}
              disabled={selected.length === 0 || busy}
            >
              <Button
                type="primary"
                data-testid="draft-replay-submit"
                loading={busy}
                disabled={selected.length === 0}
                title={
                  selected.length === 0
                    ? t("ontologyDrafts.detail.projectionSelect")
                    : t("ontologyDrafts.actionHints.replay")
                }
              >
                {t("ontologyDrafts.actions.replay")}
              </Button>
            </Popconfirm>
            <Button size="small" onClick={() => void load()}>
              {t("ontologyDrafts.actions.refresh")}
            </Button>
          </Space>
        </Space>
      ) : null}
    </div>
  );
}

function mergeReplay(
  previous: DraftProjection[],
  replay: DraftProjection[],
): DraftProjection[] {
  const map = new Map(previous.map((row) => [row.target, row]));
  for (const row of replay) map.set(row.target, row);
  return Array.from(map.values());
}
