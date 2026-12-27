/** ONT-07 · 本体**多视图画布**（列表 / 卡片 / 层级树 / 画布 + 影响预览 + 草稿入口）。
 *
 * 一句话
 * ------
 * 四个视图指向**同一个对象**（同一把 ``objectKey``）⇒ 跨视图选中同一个对象、
 * 在画布上定位、撤销连线都按这把键走 ⇒ 不用显示名匹配（同名不同编码可区分）。
 *
 * 权限口径
 * --------
 * - **只读画布**：所有登录用户（本体类是读开放的共享知识资产）；
 *   业务对象节点由后端按 P0-01 目录范围收窄（受限对象连节点带绑定边一起消失）。
 * - **写**（提交草稿 / 新增或撤销语义关系）：仅 admin 可见入口；后端
 *   ``requireAdmin`` 兜底。⚠️ 写入**只落 INT-02 草稿** ⇒ 生效版在发布前**不变**。
 *
 * 布局偏好
 * --------
 * 拖动节点 / 重置布局只改**本机**布局偏好（``utils/canvasLayout``，按用户隔离），
 * **不提交为业务变更**（不影响本体定义，也不进草稿）。
 *
 * ⚠️ **影响预览零写入**：`POST /canvas/validate` 只算不改 ⇒ 普通用户也能用。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { MouseEvent as ReactMouseEvent } from "react";
import {
  Button,
  Empty,
  Input,
  Segmented,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Tree,
  Typography,
  message,
} from "antd";
import type { DataNode } from "antd/es/tree";
import { useTranslation } from "../../i18n";
import { useAuthStore } from "../../stores/authStore";
import type { AppError } from "../../api/client";
import {
  canvasErrorCode,
  getCanvasCards,
  getCanvasClassDetail,
  getCanvasDraft,
  getCanvasGraph,
  getCanvasTree,
  submitCanvasDraft,
  validateCanvasEdits,
} from "../../api/ontologyCanvas";
import type {
  CanvasCards,
  CanvasDimension,
  CanvasDraft,
  CanvasEdit,
  CanvasGraph,
  CanvasIssue,
  CanvasNodeDetail,
  CanvasTree,
  CanvasTreeNode,
  CanvasValidation,
} from "../../types/ontologyCanvas";
import { classCodeFromObjectKey } from "../../utils/ontologyObjectKey";
import { useTablePagination } from "../../utils/useTablePagination";
import {
  clearCanvasLayout,
  layoutStorageKey,
  loadCanvasLayout,
  mergeLayoutPositions,
  moveNodeInLayout,
  saveCanvasLayout,
  type CanvasLayout,
  type CanvasPoint,
} from "../../utils/canvasLayout";
import CanvasEditPanel from "./CanvasEditPanel";
import CanvasGraphView from "./CanvasGraphView";

const { Text } = Typography;

/** 画布视图种类。 */
type CanvasView = "list" | "cards" | "tree" | "canvas";

interface CanvasTabProps {
  /** 外部（如列表视图）选中的对象键 ⇒ 画布定位到它（跨视图同一把键）。 */
  selectedObjectKey?: string | null;
  /** 选中变化回调（父组件可据此联动其它视图）。 */
  onSelectObjectKey?: (objectKey: string | null) => void;
}

/** 层级树 → antd Tree 数据（键用**统一对象键**）。 */
function toTreeData(nodes: CanvasTreeNode[]): DataNode[] {
  return nodes.map((node) => ({
    key: node.objectKey,
    title: node.code,
    children: toTreeData(node.children),
  }));
}

/** 从提交拒绝的 `details.issues` 还原预览面板可展示的问题清单（未知字段兜底）。 */
function validationFromRejected(error: unknown): CanvasValidation {
  const details = (error as Partial<AppError> | null)?.details as
    | { issues?: unknown }
    | undefined;
  const raw = Array.isArray(details?.issues) ? details.issues : [];
  const issues: CanvasIssue[] = raw.map((item) => {
    const record = (item ?? {}) as Record<string, unknown>;
    return {
      code: typeof record.code === "string" ? record.code : "UNKNOWN",
      message: typeof record.message === "string" ? record.message : "",
      severity: "error",
      field: typeof record.field === "string" ? record.field : null,
      fixHint: typeof record.fixHint === "string" ? record.fixHint : null,
    };
  });
  return {
    ok: false,
    issues,
    affectedClassCodes: [],
    affectedEdgeKeys: [],
  };
}

interface DragState {
  key: string;
  startX: number;
  startY: number;
  originX: number;
  originY: number;
  moved: boolean;
}

/** 拖动位移超过该阈值才算「移动」（否则视为点击选中）。 */
const DRAG_THRESHOLD_PX = 3;
/** 拖动结束后抑制误触发的 click 选中的时间窗（毫秒）。 */
const DRAG_CLICK_SUPPRESS_MS = 150;

export default function CanvasTab({
  selectedObjectKey = null,
  onSelectObjectKey,
}: CanvasTabProps): JSX.Element {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const isAdmin = (user?.roles ?? []).includes("admin");

  const [view, setView] = useState<CanvasView>("list");
  const [dimension, setDimension] = useState<CanvasDimension>("type");
  const [keyword, setKeyword] = useState("");
  const [onlyPending, setOnlyPending] = useState(false);
  const [focusKey, setFocusKey] = useState<string | null>(null);

  const [graph, setGraph] = useState<CanvasGraph | null>(null);
  const [cards, setCards] = useState<CanvasCards | null>(null);
  const [tree, setTree] = useState<CanvasTree | null>(null);
  const [loading, setLoading] = useState(false);

  const [detail, setDetail] = useState<CanvasNodeDetail | null>(null);
  const [validation, setValidation] = useState<CanvasValidation | null>(null);
  const [draftKey, setDraftKey] = useState<string | null>(null);
  const [reopenedDraft, setReopenedDraft] = useState<CanvasDraft | null>(null);
  const [pendingEdits, setPendingEdits] = useState<CanvasEdit[]>([]);
  const [redoEdits, setRedoEdits] = useState<CanvasEdit[]>([]);

  // 布局偏好（本机、按用户隔离；与本体定义无关）。
  const layoutKey = layoutStorageKey(user?.id);
  const [layout, setLayout] = useState<CanvasLayout>({});
  const layoutRef = useRef<CanvasLayout>({});
  const [draggingKey, setDraggingKey] = useState<string | null>(null);
  const dragRef = useRef<DragState | null>(null);
  const suppressClickUntilRef = useRef(0);

  // 列表视图分页（仓库统一模板 ⇒ 禁硬编码 pagination）。
  const { pagination, setPage } = useTablePagination();

  useEffect(() => {
    const loaded = loadCanvasLayout(layoutKey);
    layoutRef.current = loaded;
    setLayout(loaded);
  }, [layoutKey]);

  /** 画布图（列表视图 + 画布视图共用一份数据 ⇒ 同一把键）。 */
  const loadGraph = useCallback(async () => {
    setLoading(true);
    // 筛选条件变化 ⇒ 结果集变化 ⇒ 回到第 1 页（保留用户选的每页条数）。
    setPage(1);
    try {
      setGraph(
        await getCanvasGraph({
          dimension,
          query: keyword.trim() || undefined,
          onlyPending,
          ...(focusKey ? { focus: focusKey, depth: 1 } : {}),
        }),
      );
    } catch {
      // 错误已由拦截器提示
    } finally {
      setLoading(false);
    }
  }, [dimension, keyword, onlyPending, focusKey, setPage]);

  useEffect(() => {
    void loadGraph();
  }, [loadGraph]);

  /** 卡片视图（分组键与本体卡片视图同一处算出）。 */
  useEffect(() => {
    if (view !== "cards") return;
    let cancelled = false;
    void (async () => {
      try {
        const result = await getCanvasCards(dimension);
        if (!cancelled) setCards(result);
      } catch {
        // 错误已由拦截器提示
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [view, dimension]);

  /** 层级树视图。 */
  useEffect(() => {
    if (view !== "tree") return;
    let cancelled = false;
    void (async () => {
      try {
        const result = await getCanvasTree();
        if (!cancelled) setTree(result);
      } catch {
        // 错误已由拦截器提示
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [view]);

  /** 选中节点 ⇒ 读详情（含基线摘要，供「过期修订」判定）。 */
  const selectNode = useCallback(
    async (objectKey: string | null) => {
      onSelectObjectKey?.(objectKey);
      setValidation(null);
      setDraftKey(null);
      setReopenedDraft(null);
      // 待保存编辑绑定当前选中对象 ⇒ 换选中即清空（按对象键，不按显示名）。
      setPendingEdits([]);
      setRedoEdits([]);
      const code = objectKey ? classCodeFromObjectKey(objectKey) : null;
      if (!code) {
        setDetail(null);
        return;
      }
      try {
        setDetail(await getCanvasClassDetail(code));
      } catch {
        setDetail(null);
      }
    },
    [onSelectObjectKey],
  );

  useEffect(() => {
    if (selectedObjectKey) void selectNode(selectedObjectKey);
  }, [selectedObjectKey, selectNode]);

  const pushEdit = useCallback((edit: CanvasEdit) => {
    setPendingEdits((prev) => [...prev, edit]);
    setRedoEdits([]);
  }, []);

  const undoEdit = useCallback(() => {
    if (pendingEdits.length === 0) return;
    const last = pendingEdits[pendingEdits.length - 1];
    setPendingEdits(pendingEdits.slice(0, -1));
    setRedoEdits([...redoEdits, last]);
  }, [pendingEdits, redoEdits]);

  const redoEdit = useCallback(() => {
    if (redoEdits.length === 0) return;
    const last = redoEdits[redoEdits.length - 1];
    setPendingEdits([...pendingEdits, last]);
    setRedoEdits(redoEdits.slice(0, -1));
  }, [pendingEdits, redoEdits]);

  /** 影响预览（**零写入**）。 */
  const handlePreview = useCallback(async (edits: CanvasEdit[]) => {
    try {
      setValidation(await validateCanvasEdits(edits));
    } catch {
      // 错误已由拦截器提示
    }
  }, []);

  /** 提交草稿（**只落 INT-02 草稿**，生效版不变）。 */
  const handleSubmitDraft = useCallback(
    async (edits: CanvasEdit[]) => {
      const key = `ont07-canvas-${Date.now()}`;
      try {
        const draft = await submitCanvasDraft(key, edits);
        setDraftKey(draft.draftKey);
        setReopenedDraft(null);
        setPendingEdits([]);
        setRedoEdits([]);
        message.success(t("forms.ontology.canvas.draftSaved"));
      } catch (error) {
        // ⚠️ 本端点 `silentErrors` ⇒ 全局 toast **不弹** ⇒ 错误一律在此分流。
        const code = canvasErrorCode(error);
        if (code === "ONT07_DRAFT_DISABLED") {
          message.warning(t("forms.ontology.canvas.draftDisabled"));
          return;
        }
        if (code === "ONT07_EDIT_REJECTED") {
          // 把结构化问题（过期修订 / 目标不存在 …）带回影响预览面板。
          setValidation(validationFromRejected(error));
          message.warning(t("forms.ontology.canvas.editRejected"));
          return;
        }
        if (code === "ONT07_EDIT_NOT_DRAFTABLE") {
          message.warning(t("forms.ontology.canvas.relationNotDraftable"));
          return;
        }
        const appError = error as Partial<AppError>;
        message.error(appError?.message ?? t("errors.networkError"));
      }
    },
    [t],
  );

  /** 重新打开已保存的草稿（核对后端持久化结果）。 */
  const handleReopenDraft = useCallback(async () => {
    if (!draftKey) return;
    try {
      setReopenedDraft(await getCanvasDraft(draftKey));
    } catch {
      // 错误已由拦截器提示
    }
  }, [draftKey]);

  const nodes = graph?.nodes ?? [];
  const selectedKey = detail?.objectKey ?? null;

  useEffect(() => {
    if (!draggingKey) return;
    const handleMove = (event: MouseEvent): void => {
      const drag = dragRef.current;
      if (!drag) return;
      const dx = event.clientX - drag.startX;
      const dy = event.clientY - drag.startY;
      if (
        !drag.moved &&
        (Math.abs(dx) > DRAG_THRESHOLD_PX || Math.abs(dy) > DRAG_THRESHOLD_PX)
      ) {
        dragRef.current = { ...drag, moved: true };
      }
      const next = moveNodeInLayout(
        layoutRef.current,
        drag.key,
        drag.originX + dx,
        drag.originY + dy,
      );
      layoutRef.current = next;
      setLayout(next);
    };
    const handleUp = (): void => {
      const drag = dragRef.current;
      dragRef.current = null;
      setDraggingKey(null);
      if (!drag) return;
      // 拖动结束后浏览器仍可能补一个 click ⇒ 抑制误选（不重置待保存编辑）。
      if (drag.moved) suppressClickUntilRef.current = Date.now() + DRAG_CLICK_SUPPRESS_MS;
      saveCanvasLayout(layoutKey, layoutRef.current);
    };
    window.addEventListener("mousemove", handleMove);
    window.addEventListener("mouseup", handleUp);
    return () => {
      window.removeEventListener("mousemove", handleMove);
      window.removeEventListener("mouseup", handleUp);
    };
  }, [draggingKey, layoutKey]);

  const positions: Map<string, CanvasPoint> = useMemo(
    () => mergeLayoutPositions(nodes, layout),
    [nodes, layout],
  );

  const handleNodeMouseDown = useCallback(
    (event: ReactMouseEvent<SVGGElement>, objectKey: string) => {
      const origin = positions.get(objectKey);
      if (!origin) return;
      dragRef.current = {
        key: objectKey,
        startX: event.clientX,
        startY: event.clientY,
        originX: origin.x,
        originY: origin.y,
        moved: false,
      };
      setDraggingKey(objectKey);
    },
    [positions],
  );

  const resetLayout = useCallback(() => {
    clearCanvasLayout(layoutKey);
    layoutRef.current = {};
    setLayout({});
  }, [layoutKey]);

  const classCandidates = useMemo(
    () =>
      nodes
        .filter((node) => node.kind === "CLASS" && node.code !== detail?.code)
        .map((node) => ({ value: node.code, label: node.code })),
    [nodes, detail],
  );

  const relationEdges = useMemo(() => {
    if (!detail) return [];
    return (graph?.edges ?? []).filter(
      (edge) =>
        edge.kind === "RELATION" &&
        (edge.sourceKey === detail.objectKey ||
          edge.targetKey === detail.objectKey),
    );
  }, [graph, detail]);

  const affectedEdgeKeys = new Set(validation?.affectedEdgeKeys ?? []);

  const listColumns = [
    {
      title: t("forms.ontology.canvas.column.code"),
      dataIndex: "code",
      width: 200,
    },
    {
      title: t("forms.ontology.canvas.column.name"),
      dataIndex: "name",
      width: 200,
      render: (value: string | null) => value ?? t("common.dash"),
    },
    {
      title: t("forms.ontology.canvas.column.kind"),
      dataIndex: "kind",
      width: 120,
      render: (value: string) => (
        <Tag color={value === "CLASS" ? "blue" : "purple"}>
          {t(`forms.ontology.canvas.nodeKind.${value}`)}
        </Tag>
      ),
    },
    {
      title: t("forms.ontology.canvas.column.parent"),
      dataIndex: "parentCode",
      width: 160,
      render: (value: string | null) => value ?? t("common.dash"),
    },
    {
      title: t("forms.ontology.canvas.column.pending"),
      dataIndex: "pendingMaintenance",
      width: 120,
      render: (value: boolean) =>
        value ? (
          <Tag color="orange">{t("forms.ontology.canvas.pending")}</Tag>
        ) : (
          t("common.dash")
        ),
    },
  ];

  return (
    <div>
      <Space wrap style={{ marginBottom: 12 }}>
        <Segmented<CanvasView>
          value={view}
          onChange={(next) => {
            setView(next);
            if (next !== "canvas") setFocusKey(null);
          }}
          options={[
            { label: t("forms.ontology.canvas.view.list"), value: "list" },
            { label: t("forms.ontology.canvas.view.cards"), value: "cards" },
            { label: t("forms.ontology.canvas.view.tree"), value: "tree" },
            { label: t("forms.ontology.canvas.view.canvas"), value: "canvas" },
          ]}
        />
        <Input.Search
          allowClear
          style={{ width: 220 }}
          placeholder={t("forms.ontology.canvas.searchPlaceholder")}
          onSearch={(value) => {
            setKeyword(value.trim());
            setFocusKey(null);
          }}
        />
        <Select<CanvasDimension>
          style={{ width: 160 }}
          value={dimension}
          onChange={(next) => {
            setDimension(next);
            setFocusKey(null);
          }}
          options={[
            { label: t("forms.ontology.canvas.dimension.type"), value: "type" },
            { label: t("forms.ontology.canvas.dimension.department"), value: "department" },
            { label: t("forms.ontology.canvas.dimension.user"), value: "user" },
          ]}
        />
        <Button
          type={view === "canvas" ? "primary" : "default"}
          onClick={() => {
            setOnlyPending((prev) => !prev);
            setFocusKey(null);
          }}
        >
          {t("forms.ontology.canvas.onlyPending")}
        </Button>
        {view === "canvas" && (
          <>
            <Button
              onClick={() => selectedKey && setFocusKey(selectedKey)}
              disabled={!selectedKey}
            >
              {t("forms.ontology.canvas.expandNeighborhood")}
            </Button>
            {focusKey && (
              <>
                <Button onClick={() => setFocusKey(null)}>
                  {t("forms.ontology.canvas.fullGraph")}
                </Button>
                <Text type="secondary">
                  {t("forms.ontology.canvas.expandedSummary", {
                    shown: graph?.nodeCount ?? 0,
                    total: graph?.totalNodeCount ?? 0,
                  })}
                </Text>
              </>
            )}
            <Button onClick={resetLayout}>
              {t("forms.ontology.canvas.resetLayout")}
            </Button>
            <Text type="secondary">
              {t("forms.ontology.canvas.layoutHint")}
            </Text>
          </>
        )}
      </Space>

      <Spin spinning={loading}>
        {view === "list" && (
          <Table
            rowKey="objectKey"
            size="small"
            dataSource={nodes}
            columns={listColumns}
            pagination={pagination}
            onRow={(record) => ({
              onClick: () => void selectNode(record.objectKey),
              style:
                record.objectKey === selectedKey
                  ? { background: "#e6f4ff", cursor: "pointer" }
                  : { cursor: "pointer" },
            })}
          />
        )}

        {view === "cards" && (
          <div>
            {(cards?.groups ?? []).length === 0 ? (
              <Empty description={t("forms.ontology.canvas.empty")} />
            ) : (
              (cards?.groups ?? []).map((group) => (
                <div key={`${group.kind}-${group.key ?? "none"}`} style={{ marginBottom: 12 }}>
                  <Text strong>
                    {group.label ?? group.key ?? t("forms.ontology.canvas.pendingGroup")} (
                    {group.count})
                  </Text>
                  <Space wrap style={{ marginTop: 6 }}>
                    {group.nodeKeys.map((key) => (
                      <Tag
                        key={key}
                        color={key === selectedKey ? "blue" : "default"}
                        style={{ cursor: "pointer" }}
                        onClick={() => void selectNode(key)}
                      >
                        {key.replace(/^class:/, "")}
                      </Tag>
                    ))}
                  </Space>
                </div>
              ))
            )}
          </div>
        )}

        {view === "tree" && (
          <Tree
            treeData={toTreeData(tree?.roots ?? [])}
            defaultExpandAll
            onSelect={(keys) => void selectNode((keys[0] as string) ?? null)}
          />
        )}

        {view === "canvas" && (
          <CanvasGraphView
            nodes={nodes}
            edges={graph?.edges ?? []}
            positions={positions}
            selectedKey={selectedKey}
            affectedEdgeKeys={affectedEdgeKeys}
            onSelect={(objectKey) => {
              if (Date.now() < suppressClickUntilRef.current) return;
              void selectNode(objectKey);
            }}
            onNodeMouseDown={handleNodeMouseDown}
          />
        )}
      </Spin>

      {detail && (
        <CanvasEditPanel
          detail={detail}
          relationEdges={relationEdges}
          classCandidates={classCandidates}
          isAdmin={isAdmin}
          validation={validation}
          draftKey={draftKey}
          reopenedDraft={reopenedDraft}
          pendingEdits={pendingEdits}
          redoCount={redoEdits.length}
          onClose={() => void selectNode(null)}
          onPreview={(edits) => void handlePreview(edits)}
          onSubmit={(edits) => void handleSubmitDraft(edits)}
          onPushEdit={pushEdit}
          onUndo={undoEdit}
          onRedo={redoEdit}
          onReopenDraft={() => void handleReopenDraft()}
        />
      )}
    </div>
  );
}
