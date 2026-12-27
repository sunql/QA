/** 本体管理 · 「草稿管理」页签（V1.5.2 C5 · ONT-10）。
 *
 * 定位协议：``/ontology?tab=drafts&draftKey=<编码键>``（由 OntologyPage 解析）。
 * - 列表：键 / 可核实来源 / 提交人 / 变更统计 / 状态 / 基线 / 发布版本 / 允许操作；
 * - 筛选：精确查键（回读完整键） + 状态/来源（**当前页筛选**，明确标注）；
 * - 翻页：服务端 limit/offset（页长 ≠ 总数，不展示伪总数）；
 * - 深链：即使 draftKey 不在当前页，详情抽屉也独立加载。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "../../../i18n";
import {
  getDraft,
  listKnowledgeDrafts,
  type KnowledgeDraftGroup,
} from "../../../api/knowledgeDrafts";
import { useTablePagination } from "../../../utils/useTablePagination";
import { DraftDetailDrawer } from "./DraftDetailDrawer";
import {
  actionSummaryKeys,
  DRAFT_SOURCE_TYPES,
  DRAFT_STATUSES,
  extractDraftError,
  sourceLabelKey,
  statusLabelKey,
  type DraftErrorInfo,
} from "./draftLabels";

const { Text, Paragraph } = Typography;

export interface DraftManagementTabProps {
  isAdmin: boolean;
  draftKey: string | null;
  onDraftKeyChange: (draftKey: string | null) => void;
}

function statusText(status: string, t: (key: string) => string): string {
  const key = statusLabelKey(status);
  const translated = t(key);
  return translated === key ? status : translated;
}

function sourceText(draft: KnowledgeDraftGroup, t: (key: string) => string): string {
  const key = sourceLabelKey(draft.sourceType);
  const label = t(key) === key ? (draft.sourceType ?? "UNKNOWN") : t(key);
  if (!draft.sourceRef) return label;
  return `${label} · ${draft.sourceRef}`;
}

function changeStats(
  draft: KnowledgeDraftGroup,
  t: (key: string, vars?: Record<string, string | number>) => string,
): string {
  const counts = { CREATE: 0, UPDATE: 0, DELETE: 0 } as Record<string, number>;
  for (const item of draft.items) {
    counts[item.operation] = (counts[item.operation] ?? 0) + 1;
  }
  return t("ontologyDrafts.list.changeStats", {
    total: draft.items.length,
    created: counts.CREATE,
    updated: counts.UPDATE,
    deleted: counts.DELETE,
  });
}

interface ListErrorState {
  kind: "closed" | "forbidden" | "network" | "error";
  info: DraftErrorInfo;
}

function classifyListError(error: DraftErrorInfo): ListErrorState {
  if (error.status === 404) return { kind: "closed", info: error };
  if (error.status === 403) return { kind: "forbidden", info: error };
  if (error.status === 0) return { kind: "network", info: error };
  return { kind: "error", info: error };
}

export function DraftManagementTab({
  isAdmin,
  draftKey,
  onDraftKeyChange,
}: DraftManagementTabProps): JSX.Element {
  const { t } = useTranslation();
  const [rows, setRows] = useState<KnowledgeDraftGroup[]>([]);
  const [loading, setLoading] = useState(false);
  const [listError, setListError] = useState<ListErrorState | null>(null);
  const [keyInput, setKeyInput] = useState("");
  const [keyLookupError, setKeyLookupError] = useState<string>("");
  const [keyLookupBusy, setKeyLookupBusy] = useState(false);
  const [statusFilter, setStatusFilter] = useState<string | undefined>();
  const [sourceFilter, setSourceFilter] = useState<string | undefined>();
  const { state: pageState, setPage } = useTablePagination();
  const listSeq = useRef(0);

  const loadList = useCallback(
    async (signal?: AbortSignal) => {
      const seq = ++listSeq.current;
      setLoading(true);
      setListError(null);
      try {
        const result = await listKnowledgeDrafts({
          limit: pageState.pageSize,
          offset: (pageState.current - 1) * pageState.pageSize,
          signal,
        });
        if (seq !== listSeq.current || signal?.aborted) return;
        setRows(Array.isArray(result) ? result : []);
      } catch (caught: unknown) {
        if (seq !== listSeq.current || signal?.aborted) return;
        const state = classifyListError(extractDraftError(caught));
        if (state.kind === "forbidden") setRows([]);
        setListError(state);
      } finally {
        if (seq === listSeq.current) setLoading(false);
      }
    },
    [pageState.current, pageState.pageSize],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadList(controller.signal);
    return () => controller.abort();
  }, [loadList]);

  const lookupByKey = useCallback(async () => {
    const key = keyInput.trim();
    if (!key) return;
    setKeyLookupBusy(true);
    setKeyLookupError("");
    try {
      const found = await getDraft(key, { silentErrors: true });
      onDraftKeyChange(found.draftKey);
    } catch (caught: unknown) {
      const info = extractDraftError(caught);
      setKeyLookupError(
        info.status === 404
          ? t("ontologyDrafts.errors.keyNotFound")
          : info.status === 403
            ? t("ontologyDrafts.errors.forbidden")
            : t("ontologyDrafts.errors.loadFailed", { message: info.message }),
      );
    } finally {
      setKeyLookupBusy(false);
    }
  }, [keyInput, onDraftKeyChange, t]);

  const filteredRows = useMemo(() => {
    return rows.filter((row) => {
      if (statusFilter && row.status !== statusFilter) return false;
      if (sourceFilter) {
        if (sourceFilter === "UNKNOWN") {
          if (row.sourceType) return false;
        } else if (row.sourceType !== sourceFilter) {
          return false;
        }
      }
      return true;
    });
  }, [rows, sourceFilter, statusFilter]);

  const filterActive = Boolean(statusFilter || sourceFilter);
  const hasNextPage = rows.length >= pageState.pageSize;

  const columns: ColumnsType<KnowledgeDraftGroup> = [
    {
      title: (
        <Tooltip title={t("ontologyDrafts.columnsHint.draftKey")}>
          {t("ontologyDrafts.columns.draftKey")}
        </Tooltip>
      ),
      dataIndex: "draftKey",
      width: 230,
      ellipsis: { showTitle: false },
      render: (value: string) => (
        <Tooltip title={value}>
          <Text code>{value}</Text>
        </Tooltip>
      ),
    },
    {
      title: (
        <Tooltip title={t("ontologyDrafts.columnsHint.source")}>
          {t("ontologyDrafts.columns.source")}
        </Tooltip>
      ),
      key: "source",
      width: 210,
      render: (_, row) => (
        <Tooltip title={row.sourceRef ?? t("ontologyDrafts.columnsHint.source")}>
          <span>{sourceText(row, t)}</span>
        </Tooltip>
      ),
    },
    {
      title: (
        <Tooltip title={t("ontologyDrafts.columnsHint.createdBy")}>
          {t("ontologyDrafts.columns.createdBy")}
        </Tooltip>
      ),
      dataIndex: "createdBy",
      width: 110,
    },
    {
      title: (
        <Tooltip title={t("ontologyDrafts.columnsHint.changeStats")}>
          {t("ontologyDrafts.columns.changeStats")}
        </Tooltip>
      ),
      key: "changeStats",
      width: 200,
      render: (_, row) => changeStats(row, t),
    },
    {
      title: (
        <Tooltip title={t("ontologyDrafts.columnsHint.status")}>
          {t("ontologyDrafts.columns.status")}
        </Tooltip>
      ),
      dataIndex: "status",
      width: 140,
      render: (value: string) => (
        <span>
          <Tag>{statusText(value, t)}</Tag>
          {statusText(value, t) !== value ? (
            <Text type="secondary" style={{ fontSize: 12 }}>
              {value}
            </Text>
          ) : null}
        </span>
      ),
    },
    {
      title: (
        <Tooltip title={t("ontologyDrafts.columnsHint.baseRelease")}>
          {t("ontologyDrafts.columns.baseRelease")}
        </Tooltip>
      ),
      dataIndex: "baseReleaseId",
      width: 120,
      render: (value: number | null) =>
        value != null ? `#${value}` : t("ontologyDrafts.detail.releaseNotRecorded"),
    },
    {
      title: (
        <Tooltip title={t("ontologyDrafts.columnsHint.releaseVersion")}>
          {t("ontologyDrafts.columns.releaseVersion")}
        </Tooltip>
      ),
      dataIndex: "releaseId",
      width: 140,
      render: (_: unknown, row: KnowledgeDraftGroup) => {
        if (row.releaseIdConflict) {
          return (
            <Tag color="warning">
              {t("ontologyDrafts.detail.releaseConflictShort")}
            </Tag>
          );
        }
        return row.releaseId != null
          ? `#${row.releaseId}`
          : t("ontologyDrafts.detail.releaseNotRecorded");
      },
    },
    {
      title: (
        <Tooltip title={t("ontologyDrafts.columnsHint.allowedActions")}>
          {t("ontologyDrafts.columns.allowedActions")}
        </Tooltip>
      ),
      key: "allowedActions",
      width: 210,
      render: (_, row) =>
        actionSummaryKeys(row.status, isAdmin)
          .map((key) => t(key))
          .join("、"),
    },
    {
      title: t("ontologyDrafts.columns.actions"),
      key: "actions",
      fixed: "right",
      width: 100,
      render: (_, row) => (
        <Button
          size="small"
          data-testid={`draft-view-${row.draftKey}`}
          onClick={() => onDraftKeyChange(row.draftKey)}
        >
          {t("ontologyDrafts.actions.view")}
        </Button>
      ),
    },
  ];

  return (
    <Space direction="vertical" size={12} style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        data-testid="draft-management-intro"
        message={t("ontologyDrafts.intro.title")}
        description={
          <div>
            <Paragraph style={{ marginBottom: 4 }}>
              {t("ontologyDrafts.intro.desc")}
            </Paragraph>
            <Paragraph style={{ marginBottom: 4 }}>
              {t("ontologyDrafts.intro.steps")}
            </Paragraph>
            <Paragraph style={{ marginBottom: 0 }}>
              {t("ontologyDrafts.intro.boundary")}
            </Paragraph>
          </div>
        }
      />

      {listError ? (
        <ListErrorAlert
          error={listError}
          onRetry={() => void loadList()}
        />
      ) : null}

      <Card size="small">
        <Space wrap>
          <Text>
            {t("ontologyDrafts.filters.keyLabel")}
            <Text type="secondary" style={{ fontSize: 12, marginLeft: 4 }}>
              {t("ontologyDrafts.filters.keyBelongs")}
            </Text>
          </Text>
          <Input
            data-testid="draft-key-search"
            style={{ width: 280 }}
            value={keyInput}
            allowClear
            placeholder={t("ontologyDrafts.filters.keyPlaceholder")}
            onChange={(event) => setKeyInput(event.target.value)}
            onPressEnter={() => void lookupByKey()}
          />
          <Button
            data-testid="draft-key-search-button"
            loading={keyLookupBusy}
            onClick={() => void lookupByKey()}
          >
            {t("ontologyDrafts.filters.keySearch")}
          </Button>
          <Select
            data-testid="draft-status-filter"
            aria-label={t("ontologyDrafts.filters.statusLabel")}
            allowClear
            style={{ width: 170 }}
            placeholder={t("ontologyDrafts.filters.statusLabel")}
            value={statusFilter}
            onChange={(value) => setStatusFilter(value)}
            options={DRAFT_STATUSES.map((status) => ({
              value: status,
              label: statusText(status, t),
            }))}
          />
          <Select
            data-testid="draft-source-filter"
            aria-label={t("ontologyDrafts.filters.sourceLabel")}
            allowClear
            style={{ width: 190 }}
            placeholder={t("ontologyDrafts.filters.sourceLabel")}
            value={sourceFilter}
            onChange={(value) => setSourceFilter(value)}
            options={[
              ...DRAFT_SOURCE_TYPES.map((type) => ({
                value: type,
                label: t(`ontologyDrafts.sourceType.${type}`),
              })),
              { value: "UNKNOWN", label: t("ontologyDrafts.sourceType.UNKNOWN") },
            ]}
          />
          <Button onClick={() => void loadList()}>
            {t("ontologyDrafts.actions.refresh")}
          </Button>
        </Space>
        <Paragraph type="secondary" style={{ margin: "8px 0 0", fontSize: 12 }}>
          {t("ontologyDrafts.filters.currentPageHint")}
        </Paragraph>
        {keyLookupError ? (
          <Alert
            type="warning"
            showIcon
            style={{ marginTop: 8 }}
            data-testid="draft-key-lookup-error"
            message={keyLookupError}
          />
        ) : null}
      </Card>

      <Table<KnowledgeDraftGroup>
        rowKey="draftKey"
        size="small"
        loading={loading}
        dataSource={filteredRows}
        columns={columns}
        pagination={false}
        scroll={{ x: 1360 }}
        locale={{
          emptyText: filterActive
            ? t("ontologyDrafts.list.emptyFiltered")
            : t("ontologyDrafts.list.empty"),
        }}
      />

      <Space wrap data-testid="draft-pagination">
        <Button
          size="small"
          data-testid="draft-page-prev"
          disabled={pageState.current <= 1}
          onClick={() => setPage(pageState.current - 1)}
        >
          {t("ontologyDrafts.filters.pagePrev")}
        </Button>
        <Text>
          {t("ontologyDrafts.filters.pageInfo", {
            page: pageState.current,
            size: pageState.pageSize,
          })}
        </Text>
        <Button
          size="small"
          data-testid="draft-page-next"
          disabled={!hasNextPage}
          onClick={() => setPage(pageState.current + 1)}
        >
          {t("ontologyDrafts.filters.pageNext")}
        </Button>
        {!hasNextPage ? (
          <Text type="secondary">{t("ontologyDrafts.filters.pageEnd")}</Text>
        ) : null}
      </Space>

      <DraftDetailDrawer
        draftKey={draftKey}
        isAdmin={isAdmin}
        onClose={() => onDraftKeyChange(null)}
        onChanged={() => void loadList()}
      />
    </Space>
  );
}

function ListErrorAlert({
  error,
  onRetry,
}: {
  error: ListErrorState;
  onRetry: () => void;
}): JSX.Element {
  const { t } = useTranslation();
  const messageKey: Record<ListErrorState["kind"], string> = {
    closed: "ontologyDrafts.errors.closed",
    forbidden: "ontologyDrafts.errors.forbidden",
    network: "ontologyDrafts.errors.network",
    error: "ontologyDrafts.errors.listFailed",
  };
  return (
    <Alert
      type="error"
      showIcon
      data-testid="draft-list-error"
      message={t(messageKey[error.kind])}
      description={
        error.info.message && error.kind === "error" ? (
          <Text type="secondary">{error.info.message}</Text>
        ) : (
          <details>
            <summary>{t("ontologyDrafts.errors.rawDetail")}</summary>
            <Text code>
              HTTP {error.info.status || "-"} · {error.info.code || "-"}
            </Text>
          </details>
        )
      }
      action={
        error.kind === "closed" ? undefined : (
          <Button size="small" onClick={onRetry}>
            {t("ontologyDrafts.errors.retry")}
          </Button>
        )
      }
    />
  );
}
