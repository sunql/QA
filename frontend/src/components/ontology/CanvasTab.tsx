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
 * - **写**（提交草稿）：仅 admin 可见入口；后端 ``requireAdmin`` 兜底。
 *   ⚠️ 写入**只落 INT-02 草稿** ⇒ 生效版在发布前**不变**。
 *
 * ⚠️ **影响预览零写入**：`POST /canvas/validate` 只算不改 ⇒ 普通用户也能用。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Descriptions,
  Empty,
  Input,
  Segmented,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Tooltip,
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
  getCanvasGraph,
  getCanvasTree,
  submitCanvasDraft,
  validateCanvasEdits,
} from "../../api/ontologyCanvas";
import type {
  CanvasCards,
  CanvasDimension,
  CanvasEdit,
  CanvasGraph,
  CanvasIssue,
  CanvasNode,
  CanvasNodeDetail,
  CanvasTree,
  CanvasTreeNode,
  CanvasValidation,
} from "../../types/ontologyCanvas";
import { classCodeFromObjectKey } from "../../utils/ontologyObjectKey";
import { useTablePagination } from "../../utils/useTablePagination";

const { Paragraph, Text } = Typography;

/** 画布视图种类。 */
type CanvasView = "list" | "cards" | "tree" | "canvas";

/** 画布节点在 SVG 里的尺寸（**布局常量**，非魔法数）。 */
const NODE_WIDTH = 150;
const NODE_HEIGHT = 46;
/** 网格列数（节点按网格排布 ⇒ 布局确定、可复现）。 */
const GRID_COLUMNS = 4;
/** 网格行间距 / 列间距（像素）。 */
const GRID_GAP_X = 60;
const GRID_GAP_Y = 70;

interface CanvasTabProps {
  /** 外部（如列表视图）选中的对象键 ⇒ 画布定位到它（跨视图同一把键）。 */
  selectedObjectKey?: string | null;
  /** 选中变化回调（父组件可据此联动其它视图）。 */
  onSelectObjectKey?: (objectKey: string | null) => void;
}

/** 画布节点 → 网格坐标（确定性布局 ⇒ 每次渲染位置一致）。 */
function layoutNodes(nodes: CanvasNode[]): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();
  nodes.forEach((node, index) => {
    const column = index % GRID_COLUMNS;
    const row = Math.floor(index / GRID_COLUMNS);
    positions.set(node.objectKey, {
      x: column * (NODE_WIDTH + GRID_GAP_X),
      y: row * (NODE_HEIGHT + GRID_GAP_Y),
    });
  });
  return positions;
}

/** 层级树 → antd Tree 数据（键用**统一对象键**）。 */
function toTreeData(nodes: CanvasTreeNode[]): DataNode[] {
  return nodes.map((node) => ({
    key: node.objectKey,
    title: node.code,
    children: toTreeData(node.children),
  }));
}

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

  const [graph, setGraph] = useState<CanvasGraph | null>(null);
  const [cards, setCards] = useState<CanvasCards | null>(null);
  const [tree, setTree] = useState<CanvasTree | null>(null);
  const [loading, setLoading] = useState(false);

  const [detail, setDetail] = useState<CanvasNodeDetail | null>(null);
  const [targetCode, setTargetCode] = useState<string | null>(null);
  const [validation, setValidation] = useState<CanvasValidation | null>(null);
  const [draftKey, setDraftKey] = useState<string | null>(null);
  // 列表视图分页（仓库统一模板 ⇒ 禁硬编码 pagination）。
  const { pagination, setPage } = useTablePagination();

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
        }),
      );
    } catch {
      // 错误已由拦截器提示
    } finally {
      setLoading(false);
    }
  }, [dimension, keyword, onlyPending, setPage]);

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
  const selectNode = useCallback(async (objectKey: string | null) => {
    onSelectObjectKey?.(objectKey);
    setValidation(null);
    setDraftKey(null);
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
  }, [onSelectObjectKey]);

  useEffect(() => {
    if (selectedObjectKey) void selectNode(selectedObjectKey);
  }, [selectedObjectKey, selectNode]);

  /** 当前选中节点的类编码（编辑的 sourceCode）。 */
  const sourceCode = detail?.code ?? null;

  /** 待改父类的候选（排除自己与当前父类）。 */
  const parentCandidates = useMemo(() => {
    const nodes = graph?.nodes ?? [];
    return nodes
      .filter((node) => node.kind === "CLASS" && node.code !== sourceCode)
      .map((node) => ({ value: node.code, label: node.code }));
  }, [graph, sourceCode]);

  /** 组装一次编辑（改父类）。 */
  const buildEdit = useCallback((): CanvasEdit | null => {
    if (!sourceCode || !targetCode) return null;
    return {
      kind: "SET_PARENT",
      sourceCode,
      targetCode,
      baseDigest: detail?.baseDigest ?? null,
    };
  }, [sourceCode, targetCode, detail]);

  /** 影响预览（**零写入**）。 */
  const handlePreview = useCallback(async () => {
    const edit = buildEdit();
    if (!edit) return;
    try {
      setValidation(await validateCanvasEdits([edit]));
    } catch {
      // 错误已由拦截器提示
    }
  }, [buildEdit]);

  /** 提交草稿（**只落 INT-02 草稿**，生效版不变）。 */
  const handleSubmitDraft = useCallback(async () => {
    const edit = buildEdit();
    if (!edit) return;
    const key = `ont07-canvas-${Date.now()}`;
    try {
      const draft = await submitCanvasDraft(key, [edit]);
      setDraftKey(draft.draftKey);
      message.success(t("forms.ontology.canvas.draftSaved"));
    } catch (error) {
      // ⚠️ 本端点 `silentErrors` ⇒ 全局 toast **不弹** ⇒ 错误一律在此分流。
      const code = canvasErrorCode(error);
      if (code === "ONT07_DRAFT_DISABLED") {
        message.warning(t("forms.ontology.canvas.draftDisabled"));
        return;
      }
      if (code === "ONT07_EDIT_REJECTED") {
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
  }, [buildEdit, t]);

  const nodes = graph?.nodes ?? [];
  const positions = useMemo(() => layoutNodes(nodes), [nodes]);
  const affectedEdgeKeys = new Set(validation?.affectedEdgeKeys ?? []);
  const selectedKey = detail?.objectKey ?? null;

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
        value ? <Tag color="orange">{t("forms.ontology.canvas.pending")}</Tag> : t("common.dash"),
    },
  ];

  return (
    <div>
      <Space wrap style={{ marginBottom: 12 }}>
        <Segmented<CanvasView>
          value={view}
          onChange={(next) => setView(next)}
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
          onSearch={(value) => setKeyword(value.trim())}
        />
        <Select<CanvasDimension>
          style={{ width: 160 }}
          value={dimension}
          onChange={(next) => setDimension(next)}
          options={[
            { label: t("forms.ontology.canvas.dimension.type"), value: "type" },
            { label: t("forms.ontology.canvas.dimension.department"), value: "department" },
            { label: t("forms.ontology.canvas.dimension.user"), value: "user" },
          ]}
        />
        <Button
          type={view === "canvas" ? "primary" : "default"}
          onClick={() => setOnlyPending((prev) => !prev)}
        >
          {t("forms.ontology.canvas.onlyPending")}
        </Button>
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
          <div style={{ overflow: "auto", maxHeight: 520, border: "1px solid #f0f0f0" }}>
            <svg width={GRID_COLUMNS * (NODE_WIDTH + GRID_GAP_X)} height={600}>
              {graph?.edges.map((edge) => {
                const source = positions.get(edge.sourceKey);
                const target = positions.get(edge.targetKey);
                if (!source || !target) return null;
                const affected = affectedEdgeKeys.has(edge.objectKey);
                return (
                  <line
                    key={edge.objectKey}
                    x1={source.x + NODE_WIDTH / 2}
                    y1={source.y + NODE_HEIGHT / 2}
                    x2={target.x + NODE_WIDTH / 2}
                    y2={target.y + NODE_HEIGHT / 2}
                    stroke={affected ? "#fa8c16" : "#d9d9d9"}
                    strokeWidth={affected ? 3 : 1}
                  />
                );
              })}
              {nodes.map((node) => {
                const position = positions.get(node.objectKey);
                if (!position) return null;
                const selected = node.objectKey === selectedKey;
                return (
                  <g
                    key={node.objectKey}
                    transform={`translate(${position.x},${position.y})`}
                    onClick={() => void selectNode(node.objectKey)}
                    style={{ cursor: "pointer" }}
                  >
                    <rect
                      width={NODE_WIDTH}
                      height={NODE_HEIGHT}
                      rx={6}
                      fill={selected ? "#e6f4ff" : "#fafafa"}
                      stroke={selected ? "#1677ff" : "#d9d9d9"}
                    />
                    <text x={NODE_WIDTH / 2} y={20} textAnchor="middle" fontSize={12}>
                      {node.code}
                    </text>
                    <text
                      x={NODE_WIDTH / 2}
                      y={36}
                      textAnchor="middle"
                      fontSize={10}
                      fill="#888"
                    >
                      {node.kind === "CLASS"
                        ? node.objectType ?? t("forms.ontology.canvas.pendingGroup")
                        : t("forms.ontology.canvas.nodeKind.OBJECT")}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
        )}
      </Spin>

      {detail && (
        <div style={{ marginTop: 16 }}>
          <Descriptions
            size="small"
            bordered
            column={3}
            title={t("forms.ontology.canvas.detailTitle", { code: detail.code })}
            extra={
              <Button size="small" onClick={() => void selectNode(null)}>
                {t("common.close")}
              </Button>
            }
          >
            <Descriptions.Item label={t("forms.ontology.canvas.column.code")}>
              {detail.code}
            </Descriptions.Item>
            <Descriptions.Item label={t("forms.ontology.canvas.column.name")}>
              {detail.alias ?? t("common.dash")}
            </Descriptions.Item>
            <Descriptions.Item label={t("forms.ontology.canvas.column.parent")}>
              {detail.parentCode ?? t("common.dash")}
            </Descriptions.Item>
            <Descriptions.Item label={t("forms.ontology.canvas.column.properties")}>
              {detail.properties.length}
            </Descriptions.Item>
            <Descriptions.Item label={t("forms.ontology.canvas.column.joins")}>
              {detail.joins.length}
            </Descriptions.Item>
            <Descriptions.Item label={t("forms.ontology.canvas.column.knowledge")}>
              {detail.knowledge.length}
            </Descriptions.Item>
          </Descriptions>

          <Space wrap style={{ marginTop: 12 }}>
            <Select
              showSearch
              data-testid="canvas-parent-select"
              style={{ minWidth: 220 }}
              placeholder={t("forms.ontology.canvas.newParentPlaceholder")}
              value={targetCode}
              onChange={(value) => setTargetCode(value ?? null)}
              options={parentCandidates}
            />
            <Button onClick={() => void handlePreview()} disabled={!targetCode}>
              {t("forms.ontology.canvas.previewImpact")}
            </Button>
            {isAdmin && (
              <Button type="primary" onClick={() => void handleSubmitDraft()} disabled={!targetCode}>
                {t("forms.ontology.canvas.submitDraft")}
              </Button>
            )}
          </Space>

          {validation && (
            <div style={{ marginTop: 12 }}>
              <Alert
                type={validation.ok ? "success" : "warning"}
                showIcon
                message={
                  validation.ok
                    ? t("forms.ontology.canvas.validationOk")
                    : t("forms.ontology.canvas.validationFailed")
                }
                description={
                  <ul style={{ margin: 0, paddingLeft: 18 }}>
                    {validation.issues.map((issue: CanvasIssue, index) => (
                      <li key={`${issue.code}-${index}`}>
                        <Tag color="red">{issue.code}</Tag>
                        {issue.message}
                        {issue.fixHint ? ` — ${issue.fixHint}` : ""}
                      </li>
                    ))}
                  </ul>
                }
              />
              <Paragraph style={{ marginTop: 8, marginBottom: 0 }}>
                <Text type="secondary">
                  {t("forms.ontology.canvas.affectedEdges")}:{" "}
                  {validation.affectedEdgeKeys.length}
                </Text>
              </Paragraph>
            </div>
          )}

          {draftKey && (
            <Alert
              style={{ marginTop: 12 }}
              type="info"
              showIcon
              message={t("forms.ontology.canvas.draftSaved")}
              description={draftKey}
            />
          )}

          {detail.properties.length > 0 && (
            <Table
              style={{ marginTop: 12 }}
              rowKey="objectKey"
              size="small"
              pagination={false}
              dataSource={detail.properties}
              columns={[
                { title: t("forms.ontology.canvas.column.code"), dataIndex: "code" },
                {
                  title: t("forms.ontology.canvas.column.name"),
                  dataIndex: "alias",
                  render: (value: string | null) => value ?? t("common.dash"),
                },
                { title: t("forms.ontology.canvas.column.dataType"), dataIndex: "dataType" },
                {
                  title: t("forms.ontology.canvas.column.refClass"),
                  dataIndex: "refClassCode",
                  render: (value: string | null) =>
                    value ? (
                      <Tooltip title={value}>
                        <Tag>{value}</Tag>
                      </Tooltip>
                    ) : (
                      t("common.dash")
                    ),
                },
              ]}
            />
          )}
        </div>
      )}
    </div>
  );
}
