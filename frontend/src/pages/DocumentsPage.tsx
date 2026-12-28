/** 文档目录管理页（Phase 5.1 + 5.2 前端补全）。
 *
 * 三个 Tab：
 * 1. 文档目录 — 列表 + 创建 + 编辑 + 删除 + 上传文件
 * 2. 文档关联 — 将文档关联到供应商/物料/PO 等业务实体
 * 3. 语义检索 — 输入问题，从已上传文档中检索相关内容片段
 */

import { useEffect, useState, useCallback, useMemo, useRef } from "react";
import {
  Table,
  Button,
  Modal,
  Form,
  Input,
  Select,
  Space,
  Tag,
  Popconfirm,
  message,
  Tabs,
  Card,
  Typography,
  Descriptions,
  List,
  Alert,
  DatePicker,
  Switch,
} from "antd";
import type { TablePaginationConfig } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import {
  PlusOutlined,
  ReloadOutlined,
  UploadOutlined,
  SearchOutlined,
} from "@ant-design/icons";
import {
  listDocuments,
  createDocument,
  updateDocument,
  fetchDocumentSource,
  fetchDocumentPreview,
  vectorizeDocument,
  listRelationTargets,
  updateRelation,
  type RelationTarget,
  deleteDocument,
  listRelations,
  createRelation,
  deleteRelation,
  searchDocuments,
  createDocumentJob,
  pickErrorMessage,
} from "../api/document";
import type {
  DocumentRead,
  DocumentCreate,
  DocumentUpdate,
  DocEntityRelationRead,
  DocEntityRelationCreate,
  RagSearchResult,
} from "../types/document";
import {
  DOCUMENT_TYPE_FALLBACK_OPTIONS,
  DOCUMENT_SECURITY_OPTIONS,
  DOC_RELATION_TYPE_OPTIONS,
} from "../types/document";
import { useDictionaryItems } from "../hooks/useDictionaryItems";
import { useTranslation } from "../i18n";
import FilterBar from "../components/ontology/FilterBar";
import type { FilterField } from "../components/ontology/FilterBar";
import { contains, matchSelect } from "../utils/ontologyFilter";
import { documentFilterFields } from "../utils/documentFilters";
import { useTablePagination } from "../utils/useTablePagination";
import { listBusinessObjects } from "../api/businessObject";
import { toIsoDateParam } from "../utils/dateParam";
import type { FilterValues } from "../utils/ontologyFilter";
import type { EntityType } from "../types/entityMapping";
import PageHeader from "../components/layout/PageHeader";
import CardSurface from "../components/common/CardSurface";
import { formatDocumentStatus } from "../utils/documentStatus";
import { DocumentQaPanel } from "../components/documents/DocumentQaPanel";
import DocumentUploadModal from "../components/documents/DocumentUploadModal";
import DocumentVersionDrawer from "../components/documents/DocumentVersionDrawer";
import DocumentParseDrawer from "../components/documents/DocumentParseDrawer";
import { DocumentProcessingStatus } from "../components/documents/DocumentProcessingStatus";
import WorkInstructionReviewEntry from "../components/documents/WorkInstructionReviewEntry";
import { useDocumentProcessingPolling } from "../components/documents/useDocumentProcessingPolling";
import type { ProcessingOutcome } from "../components/documents/useDocumentProcessingPolling";
import { useAuthStore } from "../stores/authStore";

const { TextArea } = Input;
const { TabPane } = Tabs;
const { Paragraph } = Typography;

// ---------------------------------------------------------------------------
// Document status tag color
// ---------------------------------------------------------------------------

const STATUS_COLOR: Record<string, string> = {
  ACTIVE: "green",
  EXPIRED: "orange",
};

// ---------------------------------------------------------------------------
// Document form
// ---------------------------------------------------------------------------

/** 关联对象类型 → 输入提示（告诉用户「该填什么」而不是让他猜）。 */
function targetHintFor(entityType: string): string {
  switch (entityType) {
    case "ONTOLOGY_CLASS":
      return "选择本体类（如 DIM_SUPPLIER）；制度/规范类文档通常关联到类";
    case "ONTOLOGY_METRIC":
      return "选择指标；指标口径类文档通常关联到指标";
    case "ONTOLOGY_PROPERTY":
      return "选择属性（类名.属性名）；字段说明类文档通常关联到属性";
    default:
      return "选择具体业务对象实例（编码/名称可搜）";
  }
}

interface DocFormValues {
  documentId: string;
  documentName: string;
  documentType: string;
  version: string;
  owner: string;
  /** DatePicker 选中值是 Dayjs；服务端回填值是 ISO 字符串 */
  effectiveDate: Dayjs | string | undefined;
  securityLevel: string;
}

const EMPTY_DOC_FORM: DocFormValues = {
  documentId: "",
  documentName: "",
  documentType: "CONTRACT",
  version: "v1.0",
  owner: "",
  effectiveDate: undefined,
  securityLevel: "L1",
};

/**
 * 该行是否值得问处理进度（`GET /documents/{id}/processing`）。
 *
 * 判据只有一条：**`vectorizedAt` 非空 ⇒ 不问**。
 * 已经建好知识索引的文档不可能还有在跑的任务；而这类文档是列表里的绝大多数，
 * 逐行去问只会换来一排 404（用户 2026-11-29 反馈「控制台一屏红字以为坏了」）。
 * 实测本地 16 份文档全部已向量化、其中 14 份**根本没有处理任务行** ⇒
 * 这些请求 100% 是白问。
 *
 * 为什么**不**按创建时间收窄：老文档也可能停在 FAILED（要显示「重试」入口），
 * 按时间窗会把这个入口悄悄藏掉。未向量化的行一律问一次即可 ——
 * 有任务就继续退避轮询，没有任务就是 404 终态，只花一次请求。
 */
function needsProcessingPoll(doc: DocumentRead): boolean {
  return !doc.vectorizedAt;
}

/** 当前分页可见、且**值得问处理进度**的文档 id。 */
export function visibleDocIdsOf(
  docs: DocumentRead[],
  page: { current: number; pageSize: number },
): number[] {
  const start = (page.current - 1) * page.pageSize;
  return docs
    .slice(start, start + page.pageSize)
    .filter((doc) => needsProcessingPoll(doc))
    .map((doc) => doc.id);
}

// ---------------------------------------------------------------------------
// Document list columns
// ---------------------------------------------------------------------------

function DocList({
  docs,
  loading,
  pagination,
  processingOutcomes,
  onRetryProcessing,
  retryingProcessingId,
  onOpenVersion,
  onOpenVersions,
  onOpenParse,
  onEdit,
  onDelete,
  onOpenSource,
  onPreview,
  onVectorize,
  vectorizingId,
  onToggleAi,
  togglingAiId,
}: {
  docs: DocumentRead[];
  loading: boolean;
  pagination: TablePaginationConfig;
  processingOutcomes: Record<number, ProcessingOutcome>;
  onRetryProcessing?: (record: DocumentRead) => void;
  retryingProcessingId: number | null;
  /** 换版入口（admin 才有）；不传 = 不渲染「换版」。 */
  onOpenVersion?: (record: DocumentRead) => void;
  /** 版本历史（所有有密级权限的用户可见）。 */
  onOpenVersions: (record: DocumentRead) => void;
  /** 解析块（批 2a，所有有密级权限的用户可见；修正按钮在抽屉内按 admin 显隐）。 */
  onOpenParse: (record: DocumentRead) => void;
  onEdit: (record: DocumentRead) => void;
  onDelete: (id: number) => void;
  onOpenSource: (record: DocumentRead) => void;
  onPreview: (record: DocumentRead) => void;
  onVectorize: (record: DocumentRead) => void;
  vectorizingId: number | null;
  onToggleAi: (record: DocumentRead, enabled: boolean) => void;
  togglingAiId: number | null;
}) {
  const { t } = useTranslation();
  // 类型显示名走字典 items；字典里删掉的旧 code 回退显示原始值（不吞数据）
  const { items: documentTypeOptions } = useDictionaryItems(
    "DOCUMENT_TYPE",
    DOCUMENT_TYPE_FALLBACK_OPTIONS,
  );

  const columns = [
    {
      title: "文档编号",
      dataIndex: "documentId",
      width: 180,
    },
    {
      title: "文档名称",
      dataIndex: "documentName",
      width: 220,
      ellipsis: true,
    },
    {
      title: "类型",
      dataIndex: "documentType",
      width: 130,
      render: (v: string) => {
        const opt = documentTypeOptions.find((o) => o.value === v);
        return opt ? opt.label : v;
      },
    },
    {
      title: "安全级别",
      dataIndex: "securityLevel",
      width: 100,
      render: (v: string) => {
        const opt = DOCUMENT_SECURITY_OPTIONS.find((o) => o.value === v);
        return opt ? opt.label : v;
      },
    },
    {
      title: "状态",
      dataIndex: "status",
      width: 90,
      render: (v: string) => (
        <Tag color={STATUS_COLOR[v] ?? "default"}>{formatDocumentStatus(v, t)}</Tag>
      ),
    },
    { title: "版本", dataIndex: "version", width: 80 },
    { title: "Owner", dataIndex: "owner", width: 120 },
    {
      title: "生效日期",
      dataIndex: "effectiveDate",
      width: 110,
      render: (v: string | null) => v ?? "—",
    },
    {
      title: "AI 可用",
      dataIndex: "aiContextEnabled",
      width: 100,
      render: (v: boolean | undefined, record: DocumentRead) => (
        <Switch
          size="small"
          checked={v !== false}
          loading={togglingAiId === record.id}
          onChange={(checked) => onToggleAi(record, checked)}
        />
      ),
    },
    {
      title: "向量化",
      dataIndex: "vectorizedAt",
      width: 110,
      render: (v: string | null) =>
        v ? (
          <Tag color="success">{t("document.vectorized")}</Tag>
        ) : (
          <Tag color="default">{t("document.notVectorized")}</Tag>
        ),
    },
    {
      title: "处理状态",
      key: "processing",
      width: 220,
      render: (_: unknown, record: DocumentRead) => (
        <DocumentProcessingStatus
          outcome={processingOutcomes[record.id]}
          onRetry={onRetryProcessing ? () => onRetryProcessing(record) : undefined}
          retrying={retryingProcessingId === record.id}
        />
      ),
    },
    {
      title: "操作",
      width: 300,
      render: (_: unknown, record: DocumentRead) => (
        <Space wrap>
          <Button size="small" onClick={() => onOpenSource(record)}>
            {t("document.viewSource")}
          </Button>
          <Button size="small" onClick={() => onPreview(record)}>
            {t("document.preview")}
          </Button>
          {!record.vectorizedAt && (
            <Button
              size="small"
              loading={vectorizingId === record.id}
              onClick={() => onVectorize(record)}
            >
              {t("document.vectorize")}
            </Button>
          )}
          {onOpenVersion && (
            <Button size="small" onClick={() => onOpenVersion(record)}>
              换版
            </Button>
          )}
          <Button size="small" onClick={() => onOpenVersions(record)}>
            版本历史
          </Button>
          <Button size="small" onClick={() => onOpenParse(record)}>
            解析块
          </Button>
          <WorkInstructionReviewEntry
            catalogId={record.id}
            mimeType={record.mimeType}
          />
          <Button size="small" onClick={() => onEdit(record)}>
            {t("common.edit")}
          </Button>
          <Popconfirm
            title="确认删除此文档？"
            onConfirm={() => onDelete(record.id)}
          >
            <Button size="small" danger>
              {t("common.delete")}
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Table
        rowKey="id"
        loading={loading}
        dataSource={docs}
        columns={columns}
        scroll={{ x: 1000 }}
        pagination={pagination}
      />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Relations list
// ---------------------------------------------------------------------------

function RelationList({
  relations,
  loading,
  onDelete,
  onEdit,
}: {
  relations: DocEntityRelationRead[];
  loading: boolean;
  onDelete: (id: number) => void;
  onEdit: (record: DocEntityRelationRead) => void;
}) {
  const { t } = useTranslation();
  // 与本体管理各 tab 页同口径
  const { pagination } = useTablePagination();

  const columns = [
    { title: "文档编号", dataIndex: "documentId", width: 180 },
    {
      title: "实体类型",
      dataIndex: "entityType",
      width: 120,
    },
    { title: "实体键", dataIndex: "entityKey", width: 120 },
    {
      title: "关联类型",
      dataIndex: "relationType",
      width: 130,
      render: (v: string) => {
        const opt = DOC_RELATION_TYPE_OPTIONS.find((o) => o.value === v);
        return opt ? opt.label : v;
      },
    },
    {
      title: "操作",
      width: 160,
      render: (_: unknown, record: DocEntityRelationRead) => (
        <Space>
          <Button size="small" onClick={() => onEdit(record)}>
            {t("common.edit")}
          </Button>
          <Popconfirm
            title="确认删除此关联？"
            onConfirm={() => onDelete(record.id)}
          >
            <Button size="small" danger>
              {t("common.delete")}
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Table
        rowKey="id"
        loading={loading}
        dataSource={relations}
        columns={columns}
        scroll={{ x: 700 }}
        pagination={pagination}
      />
    </div>
  );
}

// ---------------------------------------------------------------------------
// RAG Search
// ---------------------------------------------------------------------------

function RagSearchPanel({ documents }: { documents: DocumentRead[] }) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<RagSearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);

  const handleSearch = useCallback(async () => {
    if (!query.trim()) return;
    setLoading(true);
    try {
      const res = await searchDocuments(query, { topK: 10 });
      setResults(res);
      setSearched(true);
    } catch {
      setResults([]);
    } finally {
      setLoading(false);
    }
  }, [query]);

  return (
    <div>
      <Card style={{ marginBottom: 16 }}>
        <Space direction="vertical" style={{ width: "100%" }}>
          <TextArea
            placeholder="输入问题，从已上传文档中检索相关内容..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            rows={2}
            onPressEnter={(e) => {
              if (!e.shiftKey) void handleSearch();
            }}
          />
          <div>
            <Button
              type="primary"
              icon={<SearchOutlined />}
              onClick={() => void handleSearch()}
              loading={loading}
            >
              检索
            </Button>
          </div>
        </Space>
      </Card>

      {searched && results.length === 0 && (
        <Alert type="warning" message="未检索到相关文档内容，请尝试其他关键词。" />
      )}

      {results.length > 0 && (
        <List
          header={<strong>检索结果（{results.length} 条）</strong>}
          dataSource={results}
          itemLayout="vertical"
          renderItem={(item) => {
            const matched = documents.find(
              (doc) => doc.documentId === item.document_id,
            );
            const versionLabel =
              matched?.version?.trim() || t("ui03.knowledge.versionUnknown");
            const statusLabel = matched
              ? formatDocumentStatus(matched.status, t)
              : t("ui03.documentStatus.unknown");
            return (
              <List.Item>
                <CardSurface
                  data-testid={`ui03-knowledge-card-${item.document_id}`}
                  header={item.document_name}
                >
                  <Descriptions size="small" column={2}>
                    <Descriptions.Item label="文档编号">{item.document_id}</Descriptions.Item>
                    <Descriptions.Item label={t("ui03.knowledge.versionLabel")}>
                      <Tag data-testid="ui03-knowledge-version">{versionLabel}</Tag>
                    </Descriptions.Item>
                    <Descriptions.Item label={t("ui03.knowledge.statusLabel")}>
                      <Tag
                        color={
                          matched ? STATUS_COLOR[matched.status] ?? "default" : "default"
                        }
                        data-testid="ui03-knowledge-status"
                      >
                        {statusLabel}
                      </Tag>
                    </Descriptions.Item>
                    <Descriptions.Item label="相似度">
                      {(item.score * 100).toFixed(1)}%
                    </Descriptions.Item>
                  </Descriptions>
                  <Paragraph
                    ellipsis={{ rows: 4, expandable: true, symbol: "展开" }}
                    style={{ marginTop: 8, fontSize: 13 }}
                  >
                    {item.chunk_text}
                  </Paragraph>
                </CardSurface>
              </List.Item>
            );
          }}
        />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export default function DocumentsPage() {
  const { t } = useTranslation();

  // 文档类型走字典（运行时 12 种 SSOT）；fallback 传模块级常量（引用稳定）。
  // items 同时喂：筛选栏（documentFilterFields）与新建/编辑表单的 Select。
  const { items: documentTypeOptions } = useDictionaryItems(
    "DOCUMENT_TYPE",
    DOCUMENT_TYPE_FALLBACK_OPTIONS,
  );

  // 处理任务（RETRY/REINDEX）限 admin：后端 requireAdmin，非 admin 得 403。
  const user = useAuthStore((s) => s.user);
  const isAdmin = (user?.roles ?? []).includes("admin");

  // Tab state
  const [activeTab, setActiveTab] = useState("documents");

  // Documents tab
  const [docs, setDocs] = useState<DocumentRead[]>([]);
  const [docLoading, setDocLoading] = useState(false);
  const [vectorizingId, setVectorizingId] = useState<number | null>(null);
  const [retryingProcessingId, setRetryingProcessingId] = useState<number | null>(null);
  // —— 新建关联：可搜索下拉所需状态 ——
  const [businessObjects, setBusinessObjects] = useState<
    { code: string; name: string }[]
  >([]);
  const [relEntityType, setRelEntityType] = useState<string | undefined>();
  const [targets, setTargets] = useState<RelationTarget[]>([]);
  const [editingRel, setEditingRel] = useState<DocEntityRelationRead | null>(null);
  const [togglingAiId, setTogglingAiId] = useState<number | null>(null);
  const [targetLoading, setTargetLoading] = useState(false);
  const [docModal, setDocModal] = useState(false);
  const [editingDoc, setEditingDoc] = useState<DocumentRead | null>(null);
  const [docForm] = Form.useForm<DocFormValues>();
  const [docFilters, setDocFilters] = useState<FilterValues>({});

  // Upload modal
  const [uploadModal, setUploadModal] = useState(false);

  // 换版弹窗（admin）/ 版本历史抽屉（批 1）
  const [versionModalDoc, setVersionModalDoc] = useState<DocumentRead | null>(null);
  const [versionDrawerDoc, setVersionDrawerDoc] = useState<DocumentRead | null>(null);
  // 解析块抽屉（批 2a，所有人可见；内部复核按钮按 admin 显隐）
  const [parseDrawerDoc, setParseDrawerDoc] = useState<DocumentRead | null>(null);

  // Relations tab
  const [relations, setRelations] = useState<DocEntityRelationRead[]>([]);
  const [relLoading, setRelLoading] = useState(false);
  const [relModal, setRelModal] = useState(false);
  const [relForm] = Form.useForm();

  // Load documents
  const loadDocs = useCallback(async () => {
    setDocLoading(true);
    try {
      setDocs(await listDocuments());
    } catch {
      // error toast handled by axios interceptor
    } finally {
      setDocLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDocs();
  }, [loadDocs]);

  // 业务对象码（关联对象类型下拉的「业务对象」分组）
  useEffect(() => {
    void (async () => {
      try {
        const rows = await listBusinessObjects();
        setBusinessObjects(rows.map((row) => ({ code: row.code, name: row.name })));
      } catch {
        // 拦截器已提示；类型下拉退化为只有知识对象分组
      }
    })();
  }, []);

  // Load relations
  const loadRels = useCallback(async () => {
    setRelLoading(true);
    try {
      setRelations(await listRelations({}));
    } catch {
      // error toast handled by axios interceptor
    } finally {
      setRelLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab === "relations") {
      void loadRels();
    }
  }, [activeTab, loadRels]);

  // Document CRUD handlers
  const openCreateDoc = () => {
    setEditingDoc(null);
    void docForm.setFieldsValue(EMPTY_DOC_FORM);
    setDocModal(true);
  };

  const openEditDoc = (record: DocumentRead) => {
    setEditingDoc(record);
    void docForm.setFieldsValue({
      documentId: record.documentId,
      documentName: record.documentName,
      documentType: record.documentType,
      version: record.version,
      owner: record.owner ?? "",
      effectiveDate: record.effectiveDate ? dayjs(record.effectiveDate) : undefined,
      securityLevel: record.securityLevel,
    });
    setDocModal(true);
  };

  /** 打开原件（浏览器内联预览/下载）。 */
  const handleOpenSource = async (record: DocumentRead) => {
    try {
      const { url, filename, revoke } = await fetchDocumentSource(record.id);
      const opened = window.open(url, "_blank");
      if (!opened) {
        // 弹窗被拦 ⇒ 退化成下载，用户至少拿到文件
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = filename;
        anchor.click();
      }
      // 延迟回收：浏览器读完 blob 后即可释放
      window.setTimeout(() => revoke(), 60_000);
    } catch {
      // handled by interceptor
    }
  };

  /** 统一预览（**必须带鉴权**取 blob：裸 URL 会被后端判「请先登录」）。 */
  const handlePreview = async (record: DocumentRead) => {
    try {
      const { url, revoke } = await fetchDocumentPreview(record.id);
      const opened = window.open(url, "_blank");
      if (!opened) {
        message.warning(t("document.previewBlocked"));
      }
      window.setTimeout(() => revoke(), 60_000);
    } catch {
      // handled by interceptor
    }
  };

  /** 向量化：把已入库文档的原文灌进向量库。 */
  const handleVectorize = async (record: DocumentRead) => {
    setVectorizingId(record.id);
    try {
      const result = await vectorizeDocument(record.id);
      void message.success(
        t("document.vectorizeSuccess", { chunks: result.chunks }),
      );
      void loadDocs();
    } catch {
      // handled by interceptor
    } finally {
      setVectorizingId(null);
    }
  };

  /** AI 上下文开关（0165 人工）：关闭后该文档不再参与知识检索 / LLM 注入。 */
  const handleToggleAi = async (record: DocumentRead, enabled: boolean) => {
    setTogglingAiId(record.id);
    try {
      await updateDocument(record.id, {
        aiContextEnabled: enabled,
        aiContextNote: enabled ? null : "运营手工关闭（文本质量/适用范围待确认）",
      });
      void message.success(
        enabled ? t("document.aiEnabled") : t("document.aiDisabled"),
      );
      void loadDocs();
    } catch {
      // handled by interceptor
    } finally {
      setTogglingAiId(null);
    }
  };

  const handleDeleteDoc = async (id: number) => {
    try {
      await deleteDocument(id);
      void message.success(t("toast.deleted"));
      void loadDocs();
    } catch {
      // handled by interceptor
    }
  };

  const handleDocSubmit = async () => {
    const values = await docForm.validateFields();
    try {
      if (editingDoc) {
        // 仅在用户实际改了类型时才提交 documentType（终审 I3 前端减噪层）：
        // 类型没变就不带该字段——后端门（PUT 分支）只在类型变化时校验，
        // 带着未变的禁用类型提交会被 400 误伤。
        const isTypeChanged = values.documentType !== editingDoc.documentType;
        const payload: DocumentUpdate = {
          documentName: values.documentName,
          ...(isTypeChanged
            ? { documentType: values.documentType as DocumentRead["documentType"] }
            : {}),
          version: values.version,
          owner: values.owner || undefined,
          // DatePicker 给 Dayjs ⇒ 后端 date 只收 YYYY-MM-DD（2026-11-21 实测 422 根因）
          effectiveDate: toIsoDateParam(values.effectiveDate),
          securityLevel: values.securityLevel,
        };
        await updateDocument(editingDoc.id, payload);
        void message.success(t("toast.updated"));
      } else {
        const payload: DocumentCreate = {
          documentId: values.documentId,
          documentName: values.documentName,
          documentType: values.documentType as DocumentRead["documentType"],
          version: values.version,
          owner: values.owner || undefined,
          effectiveDate: toIsoDateParam(values.effectiveDate),
          securityLevel: (values.securityLevel as DocumentRead["securityLevel"]) as DocumentRead["securityLevel"],
        };
        await createDocument(payload);
        void message.success(t("toast.created"));
      }
      setDocModal(false);
      void loadDocs();
    } catch {
      // handled by interceptor
    }
  };

  // Relation handlers
  const openCreateRel = () => {
    setEditingRel(null);
    void relForm.resetFields();
    setRelEntityType(undefined);
    setTargets([]);
    setRelModal(true);
  };

  /** 拉候选：类型必传（避免依赖还没更新的 state），关键词可空 ⇒ 可浏览。 */
  const loadTargets = useCallback((entityType: string, keyword: string) => {
    setTargetLoading(true);
    void listRelationTargets({ entityType, q: keyword })
      .then(setTargets)
      .catch(() => setTargets([]))
      .finally(() => setTargetLoading(false));
  }, []);

  /** 搜索框输入：当前类型 + 关键词（**不做防抖定时器**——antd Select 每次输入都会
   *  触发；这里用 requestId 丢弃过期响应，避免慢请求覆盖新结果）。 */
  const targetsRequestId = useRef(0);
  const searchTargets = useCallback(
    (keyword: string) => {
      if (!relEntityType) return;
      const requestId = ++targetsRequestId.current;
      setTargetLoading(true);
      void listRelationTargets({ entityType: relEntityType, q: keyword })
        .then((rows) => {
          if (requestId === targetsRequestId.current) setTargets(rows);
        })
        .catch(() => {
          if (requestId === targetsRequestId.current) setTargets([]);
        })
        .finally(() => {
          if (requestId === targetsRequestId.current) setTargetLoading(false);
        });
    },
    [relEntityType],
  );

  /** 打开「编辑关联」：回填现有值，并拉该类型下的候选（保证当前值有候选）。 */
  const openEditRel = (record: DocEntityRelationRead) => {
    setEditingRel(record);
    setRelEntityType(record.entityType);
    relForm.setFieldsValue({
      documentId: record.documentId,
      entityType: record.entityType,
      entityKey: record.entityKey,
      relationType: record.relationType,
    });
    loadTargets(record.entityType, record.entityKey);
    setRelModal(true);
  };

  const handleCreateRel = async () => {
    const values = await relForm.validateFields();
    try {
      const payload: DocEntityRelationCreate = {
        documentId: values.documentId,
        entityType: values.entityType as EntityType,
        entityKey: values.entityKey,
        relationType: values.relationType,
      };
      if (editingRel) {
        // 编辑：文档编号不可改（换了文档就是另一条关联，应新增而非改）
        await updateRelation(editingRel.id, {
          entityType: payload.entityType,
          entityKey: payload.entityKey,
          relationType: payload.relationType,
        });
        void message.success(t("toast.updated"));
      } else {
        await createRelation(payload);
        void message.success(t("toast.created"));
      }
      setRelModal(false);
      void loadRels();
    } catch {
      // handled by interceptor
    }
  };

  const handleDeleteRel = async (id: number) => {
    try {
      await deleteRelation(id);
      void message.success(t("toast.deleted"));
      void loadRels();
    } catch {
      // handled by interceptor
    }
  };

  // Filter documents
  const filteredDocs = docs.filter((d) => {
    if (!contains(d.documentId, docFilters.documentId as string ?? "")) return false;
    if (!contains(d.documentType, docFilters.documentType as string ?? "")) return false;
    if (!matchSelect(docFilters.status as string ?? "", d.status)) return false;
    return true;
  });

  const filterFields: FilterField[] = documentFilterFields(documentTypeOptions);

  // 分页（与本体管理各 tab 页同口径：可切页大小 + 快速跳转）
  const { pagination, state: paginationState } = useTablePagination();

  // 处理进度轮询：只问**当前页可见、且新建于最近 30 分钟**的行
  //（老文档没有在跑的任务，问它们只会打出一排 404）。
  // 404（无处理任务）/ 403（无密级权限）都是终态 ⇒ 不会一直轮询。
  const [manualPollIds, setManualPollIds] = useState<number[]>([]);
  const pollDocIds = useMemo(() => {
    const recent = visibleDocIdsOf(filteredDocs, paginationState);
    // 「重试」刚排队的行**不受时间窗限制**（它的文档往往早于窗口）
    const merged = new Set([...recent, ...manualPollIds]);
    return [...merged];
  }, [filteredDocs, paginationState, manualPollIds]);

  const { outcomes: processingOutcomes, restart: restartProcessing } =
    useDocumentProcessingPolling(pollDocIds);

  /** 重试失败的处理任务（`POST /documents/{id}/jobs` —— admin-only）。 */
  const handleRetryProcessing = useCallback(
    async (record: DocumentRead) => {
      setRetryingProcessingId(record.id);
      try {
        const result = await createDocumentJob(record.id, "RETRY");
        void message.success(`已重新排队（任务 #${result.jobId}）`);
        // 先把 id 加进轮询集合（老文档不在时间窗内），再触发重跑
        setManualPollIds((prev) =>
          prev.includes(record.id) ? prev : [...prev, record.id],
        );
        restartProcessing(record.id);
      } catch (error: unknown) {
        void message.error(pickErrorMessage(error) ?? "重试失败，请稍后再试");
      } finally {
        setRetryingProcessingId(null);
      }
    },
    [restartProcessing],
  );

  return (
    <div>
      <PageHeader
        title={t("appLayout.menu.documents")}
        actions={
          <Space>
            <Button icon={<ReloadOutlined />} onClick={() => void loadDocs()}>
              {t("common.refresh")}
            </Button>
            <Button icon={<UploadOutlined />} onClick={() => setUploadModal(true)}>
              上传文档
            </Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreateDoc}>
              新建文档
            </Button>
          </Space>
        }
      />

      <Tabs activeKey={activeTab} onChange={setActiveTab}>
        <TabPane tab="文档目录" key="documents">
          <FilterBar
            fields={filterFields}
            values={docFilters}
            onChange={(k, v) =>
              setDocFilters((prev) => ({ ...prev, [k]: v }))
            }
            onReset={() => setDocFilters({})}
          />
          <DocList
            docs={filteredDocs}
            loading={docLoading}
            pagination={pagination}
            processingOutcomes={processingOutcomes}
            onRetryProcessing={isAdmin ? handleRetryProcessing : undefined}
            retryingProcessingId={retryingProcessingId}
            onOpenVersion={isAdmin ? setVersionModalDoc : undefined}
            onOpenVersions={setVersionDrawerDoc}
            onOpenParse={setParseDrawerDoc}
            onEdit={openEditDoc}
            onDelete={handleDeleteDoc}
            onOpenSource={(record) => void handleOpenSource(record)}
            onPreview={(record) => void handlePreview(record)}
            onVectorize={(record) => void handleVectorize(record)}
            vectorizingId={vectorizingId}
            onToggleAi={(record, enabled) => void handleToggleAi(record, enabled)}
            togglingAiId={togglingAiId}
          />
        </TabPane>

        <TabPane tab="文档关联" key="relations">
          <div
            style={{
              display: "flex",
              justifyContent: "flex-end",
              marginBottom: 16,
            }}
          >
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={openCreateRel}
            >
              新建关联
            </Button>
          </div>
          <RelationList
            relations={relations}
            loading={relLoading}
            onDelete={handleDeleteRel}
            onEdit={openEditRel}
          />
        </TabPane>

        <TabPane tab="语义检索" key="search">
          <RagSearchPanel documents={docs} />
        </TabPane>

        <TabPane tab="知识问答" key="qa">
          <DocumentQaPanel />
        </TabPane>
      </Tabs>

      {/* Document create/edit modal */}
      <Modal
        title={editingDoc ? "编辑文档" : "新建文档"}
        open={docModal}
        onOk={() => void handleDocSubmit()}
        onCancel={() => setDocModal(false)}
        okText={t("common.confirm")}
        cancelText={t("common.cancel")}
        width={640}
        destroyOnHidden
      >
        <Form form={docForm} layout="vertical">
          <Space.Compact style={{ width: "100%" }}>
            <Form.Item
              name="documentId"
              label="文档编号"
              rules={[{ required: true, message: "必填" }]}
              style={{ width: "50%" }}
            >
              <Input placeholder="如 DOC-2026-001" disabled={!!editingDoc} />
            </Form.Item>
            <Form.Item
              name="documentName"
              label="文档名称"
              rules={[{ required: true, message: "必填" }]}
              style={{ width: "50%" }}
            >
              <Input placeholder="如 供应商质量协议 V2" />
            </Form.Item>
          </Space.Compact>
          <Space.Compact style={{ width: "100%" }}>
            <Form.Item
              name="documentType"
              label="文档类型"
              style={{ width: "33%" }}
            >
              <Select options={documentTypeOptions} />
            </Form.Item>
            <Form.Item name="version" label="版本" style={{ width: "33%" }}>
              <Input placeholder="v1.0" />
            </Form.Item>
            <Form.Item
              name="securityLevel"
              label="安全级别"
              style={{ width: "33%" }}
            >
              <Select options={DOCUMENT_SECURITY_OPTIONS} />
            </Form.Item>
          </Space.Compact>
          <Space.Compact style={{ width: "100%" }}>
            <Form.Item name="owner" label="Owner" style={{ width: "50%" }}>
              <Input placeholder="负责人" />
            </Form.Item>
            <Form.Item
              name="effectiveDate"
              label="生效日期"
              style={{ width: "50%" }}
            >
              <DatePicker style={{ width: "100%" }} format="YYYY-MM-DD" />
            </Form.Item>
          </Space.Compact>
        </Form>
      </Modal>

      <DocumentUploadModal
        open={uploadModal}
        onClose={() => setUploadModal(false)}
        onUploaded={() => {
          setUploadModal(false);
          void loadDocs();
        }}
        onPartiallyUploaded={() => void loadDocs()}
      />

      {/* 换版（admin）：单文件 → POST /documents/{id}/versions */}
      {versionModalDoc && (
        <DocumentUploadModal
          open
          versionMode={{
            catalogId: versionModalDoc.id,
            documentName: versionModalDoc.documentName,
            currentVersion: versionModalDoc.version || null,
          }}
          onClose={() => setVersionModalDoc(null)}
          onUploaded={() => {
            setVersionModalDoc(null);
            void loadDocs();
          }}
        />
      )}

      {/* 版本历史（所有人） */}
      <DocumentVersionDrawer
        open={versionDrawerDoc !== null}
        catalogId={versionDrawerDoc?.id ?? null}
        documentName={versionDrawerDoc?.documentName ?? null}
        onClose={() => setVersionDrawerDoc(null)}
      />

      {/* 解析块（批 2a，所有人只读；admin 可复核修正） */}
      <DocumentParseDrawer
        open={parseDrawerDoc !== null}
        catalogId={parseDrawerDoc?.id ?? null}
        documentName={parseDrawerDoc?.documentName ?? null}
        onClose={() => setParseDrawerDoc(null)}
      />

      {/* Relation create modal */}
      <Modal
        title={editingRel ? "编辑文档关联" : "新建文档关联"}
        open={relModal}
        onOk={() => void handleCreateRel()}
        onCancel={() => setRelModal(false)}
        okText={t("common.confirm")}
        cancelText={t("common.cancel")}
        width={560}
        destroyOnHidden
      >
        <Form
          form={relForm}
          layout="vertical"
          onValuesChange={(changed: Record<string, unknown>) => {
            if ("entityType" in changed) {
              const nextType = changed.entityType as string | undefined;
              setRelEntityType(nextType);
              // 换类型 ⇒ 旧的目标键一定无效（不同命名空间）
              relForm.setFieldValue("entityKey", undefined);
              setTargets([]);
              if (nextType) loadTargets(nextType, "");
            }
          }}
        >
          {/* 文档：可搜下拉（按编号或名称），不再让用户手打编号 */}
          <Form.Item
            name="documentId"
            label="文档"
            rules={[{ required: true, message: "请选择文档" }]}
            extra="可输入文档编号或名称过滤"
          >
            <Select
              showSearch
              optionFilterProp="label"
              disabled={editingRel !== null}
              placeholder="搜索并选择文档"
              options={docs.map((doc) => ({
                value: doc.documentId,
                label: `${doc.documentId} · ${doc.documentName}`,
              }))}
            />
          </Form.Item>

          {/* 关联对象类型：业务对象码（动态）+ 三类知识对象 */}
          <Form.Item
            name="entityType"
            label="关联对象类型"
            rules={[{ required: true, message: "请选择类型" }]}
            extra="一份制度/合同通常关联「本体类 / 指标 / 属性」，而不是某个具体业务单据"
          >
            <Select
              placeholder="选择关联对象类型"
              options={[
                {
                  label: "本体类（知识）",
                  options: [
                    { value: "ONTOLOGY_CLASS", label: "本体类" },
                    { value: "ONTOLOGY_METRIC", label: "指标" },
                    { value: "ONTOLOGY_PROPERTY", label: "属性" },
                  ],
                },
                {
                  label: "业务对象",
                  options: businessObjects.map((item) => ({
                    value: item.code,
                    label: item.name ? `${item.name}（${item.code}）` : item.code,
                  })),
                },
              ]}
            />
          </Form.Item>

          {/* 目标键：按类型给可搜索候选（不再让用户猜 enterprise_key） */}
          <Form.Item
            name="entityKey"
            label="关联对象"
            rules={[{ required: true, message: "请选择关联对象" }]}
            extra={
              relEntityType
                ? targetHintFor(relEntityType)
                : "先选类型，再从这里搜索选择"
            }
          >
            <Select
              showSearch
              filterOption={false}
              onSearch={(value) => void searchTargets(value)}
              placeholder={relEntityType ? "输入关键词搜索，或留空浏览前 20 项" : "先选择关联对象类型"}
              disabled={!relEntityType}
              loading={targetLoading}
              options={targets.map((target) => ({
                value: target.key,
                label: `${target.label}${target.hint && target.hint !== target.label ? `（${target.hint}）` : ""}`,
              }))}
              notFoundContent={targetLoading ? "搜索中…" : "没有匹配项"}
            />
          </Form.Item>

          <Form.Item name="relationType" label="关联类型">
            <Select
              options={DOC_RELATION_TYPE_OPTIONS}
              placeholder="默认合同"
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
