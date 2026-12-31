/** 审计日志管理页（Phase 4.5 治理 API）。
 *
 * 顶部筛选栏（UI-05 样板）：常用筛选（实体类型 / 操作 / 日期范围 / 操作人）外露，
 * 次要筛选（实体 ID / 部门）收进「更多筛选」；文本输入 300ms 防抖，RangePicker
 * 合并为一次状态更新；筛选变更回到第 1 页。
 * 下方 Table 展示审计日志列表，支持展开行查看 before_json / after_json 变更明细。
 * 分页保持服务端分页（useTablePagination serverTotal + limit/offset）。
 */
import { useEffect, useMemo, useRef, useState, useCallback } from "react";
import type { CSSProperties } from "react";
import {
  Table,
  Button,
  Space,
  DatePicker,
  Input,
  Select,
  Tag,
  Tooltip,
  Dropdown,
  Popover,
  message,
} from "antd";
import type { MenuProps } from "antd";
import { ReloadOutlined, DownloadOutlined } from "@ant-design/icons";
import dayjs, { type Dayjs } from "dayjs";
import { listAuditLogs, exportAuditLogs } from "../api/audit";
import type { AuditLog, AuditLogFilters } from "../types/audit";
import { useTranslation } from "../i18n";
import PageHeader from "../components/layout/PageHeader";
import { useTablePagination } from "../utils/useTablePagination";
import { ListEmptyState, ListErrorAlert } from "../components/common/ListState";

const DEBOUNCE_MS = 300;

const ACTION_OPTIONS = [
  { value: "CREATE", label: "CREATE" },
  { value: "UPDATE", label: "UPDATE" },
  { value: "DELETE", label: "DELETE" },
  { value: "READ", label: "READ" },
];

/** 操作类型 Tag 配色。 */
const ACTION_TAG_COLOR: Record<string, string> = {
  CREATE: "green",
  UPDATE: "blue",
  DELETE: "red",
  READ: "default",
};

interface FilterValues {
  entityType: string;
  entityId: string;
  actor: string;
  actorDepartments: string;
  action: string;
  since: string;
  until: string;
}

const EMPTY_FILTERS: FilterValues = {
  entityType: "",
  entityId: "",
  actor: "",
  actorDepartments: "",
  action: "",
  since: "",
  until: "",
};

const ENTITY_TYPE_OPTIONS = [
  { value: "ONTOLOGY_CLASS", label: "ONTOLOGY_CLASS" },
  { value: "ONTOLOGY_PROPERTY", label: "ONTOLOGY_PROPERTY" },
  { value: "ONTOLOGY_METRIC", label: "ONTOLOGY_METRIC" },
  { value: "ONTOLOGY_JOIN", label: "ONTOLOGY_JOIN" },
  { value: "KPI_CATALOG", label: "KPI_CATALOG" },
  { value: "FEATURE_DEFINITION", label: "FEATURE_DEFINITION" },
  { value: "ENTITY_MAPPING", label: "ENTITY_MAPPING" },
  { value: "DATA_SOURCE", label: "DATA_SOURCE" },
  { value: "AGENT_DEFINITION", label: "AGENT_DEFINITION" },
  { value: "AGENT_TOOL_CONFIG", label: "AGENT_TOOL_CONFIG" },
];

function buildFilterParams(source: FilterValues): AuditLogFilters {
  const params: AuditLogFilters = {};
  if (source.entityType) params.entityType = source.entityType;
  if (source.entityId) params.entityId = source.entityId;
  if (source.actor) params.actor = source.actor;
  if (source.actorDepartments) params.actorDepartments = source.actorDepartments;
  if (source.action) params.action = source.action;
  if (source.since) params.since = source.since;
  if (source.until) params.until = source.until;
  return params;
}

export default function AdminAuditPage(): JSX.Element {
  const { t } = useTranslation();
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [total, setTotal] = useState(0);
  const [filters, setFilters] = useState<FilterValues>(EMPTY_FILTERS);
  // 文本筛选防抖后的值；下拉/日期立即生效。
  const [debouncedText, setDebouncedText] = useState({
    actor: "",
    entityId: "",
    actorDepartments: "",
  });
  const debounceTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const requestSeq = useRef(0);
  const [exporting, setExporting] = useState(false);

  const { pagination, setPage, state: pageState } = useTablePagination({
    serverTotal: total,
  });

  const appliedFilters = useMemo<FilterValues>(
    () => ({
      entityType: filters.entityType,
      entityId: debouncedText.entityId,
      actor: debouncedText.actor,
      actorDepartments: debouncedText.actorDepartments,
      action: filters.action,
      since: filters.since,
      until: filters.until,
    }),
    [
      filters.entityType,
      filters.action,
      filters.since,
      filters.until,
      debouncedText,
    ],
  );

  useEffect(() => {
    const timer = setTimeout(() => {
      debounceTimer.current = null;
      setDebouncedText((prev) =>
        prev.actor === filters.actor &&
        prev.entityId === filters.entityId &&
        prev.actorDepartments === filters.actorDepartments
          ? prev
          : {
              actor: filters.actor,
              entityId: filters.entityId,
              actorDepartments: filters.actorDepartments,
            },
      );
    }, DEBOUNCE_MS);
    debounceTimer.current = timer;
    return () => {
      if (debounceTimer.current) {
        clearTimeout(debounceTimer.current);
        debounceTimer.current = null;
      }
    };
  }, [filters.actor, filters.entityId, filters.actorDepartments]);

  const load = useCallback(async () => {
    const seq = ++requestSeq.current;
    setLoading(true);
    setLoadError(null);
    try {
      const params: AuditLogFilters = {
        ...buildFilterParams(appliedFilters),
        limit: pageState.pageSize,
        offset: (pageState.current - 1) * pageState.pageSize,
      };
      const res = await listAuditLogs(params);
      if (seq !== requestSeq.current) return;
      setLogs(res.rows);
      setTotal(res.total);
    } catch (err) {
      if (seq !== requestSeq.current) return;
      const appErr = err as Error & { status?: number };
      if (appErr?.status === 403) {
        setLoadError(t("ui05.state.forbidden"));
      } else {
        setLoadError(appErr?.message || t("ui05.state.loadFailed"));
      }
      // 错误由 axios 拦截器提示
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  }, [appliedFilters, pageState.current, pageState.pageSize, t]);

  useEffect(() => {
    void load();
  }, [load]);

  const updateFilter = (key: keyof FilterValues, value: string) => {
    setFilters((prev) => ({ ...prev, [key]: value }));
    setPage(1);
  };

  const resetFilters = () => {
    if (debounceTimer.current) {
      clearTimeout(debounceTimer.current);
      debounceTimer.current = null;
    }
    setFilters(EMPTY_FILTERS);
    setDebouncedText({ actor: "", entityId: "", actorDepartments: "" });
    setPage(1);
  };

  const handleRefresh = () => {
    // 手动刷新：把当前输入立即应用，避免等待防抖。
    if (debounceTimer.current) {
      clearTimeout(debounceTimer.current);
      debounceTimer.current = null;
    }
    setDebouncedText({
      actor: filters.actor,
      entityId: filters.entityId,
      actorDepartments: filters.actorDepartments,
    });
  };

  const hasFilters = Boolean(
    filters.entityType ||
      filters.entityId ||
      filters.actor ||
      filters.actorDepartments ||
      filters.action ||
      filters.since ||
      filters.until,
  );

  const secondaryCount =
    (filters.entityId ? 1 : 0) + (filters.actorDepartments ? 1 : 0);

  const handleExport = async (format: "csv" | "json") => {
    if (exporting) return;
    setExporting(true);
    try {
      const params = buildFilterParams(appliedFilters);
      const blob = await exportAuditLogs(params, format);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = format === "csv" ? "audit.csv" : "audit.jsonl";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      const detail = err instanceof Error ? err.message : String(err);
      void message.error(
        detail
          ? `${t("ui05.audit.exportFailed")}：${detail}`
          : t("ui05.audit.exportFailed"),
      );
    } finally {
      setExporting(false);
    }
  };

  const exportMenuItems: MenuProps["items"] = [
    {
      key: "csv",
      label: t("audit.export.csv"),
      disabled: exporting,
      onClick: () => void handleExport("csv"),
    },
    {
      key: "json",
      label: t("audit.export.json"),
      disabled: exporting,
      onClick: () => void handleExport("json"),
    },
  ];

  const columns = [
    {
      title: t("audit.columns.id"),
      dataIndex: "id",
      width: 70,
    },
    {
      title: t("audit.columns.entityType"),
      dataIndex: "entityType",
      width: 160,
    },
    {
      title: t("audit.columns.entityId"),
      dataIndex: "entityId",
      width: 90,
      render: (v: number | null) =>
        v === null || v === undefined ? t("common.dash") : v,
    },
    {
      title: t("audit.columns.action"),
      dataIndex: "action",
      width: 90,
      render: (v: string) => (
        <Tag color={ACTION_TAG_COLOR[v] ?? "default"}>{v}</Tag>
      ),
    },
    {
      title: t("audit.columns.actor"),
      dataIndex: "actor",
      width: 140,
      ellipsis: { showTitle: false },
      render: (v: string) => (
        <Tooltip placement="topLeft" title={v}>
          {v}
        </Tooltip>
      ),
    },
    {
      title: t("audit.columns.actorDepartments"),
      dataIndex: "actorDepartments",
      width: 140,
      ellipsis: { showTitle: false },
      render: (v: string | null) =>
        v ? (
          <Tooltip placement="topLeft" title={v}>
            {v}
          </Tooltip>
        ) : (
          t("common.dash")
        ),
    },
    {
      title: t("audit.columns.createdAt"),
      dataIndex: "createdAt",
      width: 180,
      render: (v: string) => {
        const d = new Date(v);
        return isNaN(d.getTime()) ? v : d.toLocaleString();
      },
    },
  ];

  const preStyle: CSSProperties = {
    background: "var(--color-bg-hover, #f5f5f5)",
    color: "var(--color-text)",
    padding: 8,
    borderRadius: 4,
    marginTop: 4,
    fontSize: 12,
    maxHeight: 200,
    overflow: "auto",
  };

  // 展开行：展示 before_json / after_json
  const expandedRowRender = (record: AuditLog) => (
    <div style={{ padding: "0 0 8px 0" }}>
      {record.beforeJson != null && (
        <div style={{ marginBottom: 8 }}>
          <strong>{t("audit.columns.beforeJson")}:</strong>
          <pre style={preStyle}>
            {JSON.stringify(record.beforeJson, null, 2)}
          </pre>
        </div>
      )}
      {record.afterJson != null && (
        <div>
          <strong>{t("audit.columns.afterJson")}:</strong>
          <pre style={preStyle}>
            {JSON.stringify(record.afterJson, null, 2)}
          </pre>
        </div>
      )}
      {record.beforeJson == null && record.afterJson == null && (
        <span style={{ color: "var(--color-text-tertiary, #999)" }}>
          {t("audit.noChanges")}
        </span>
      )}
    </div>
  );

  const rangeValue: [Dayjs | null, Dayjs | null] | null =
    filters.since || filters.until
      ? [
          filters.since ? dayjs(filters.since) : null,
          filters.until ? dayjs(filters.until) : null,
        ]
      : null;

  const handleRangeChange = (
    _val: unknown,
    dateStrings: [string, string],
  ) => {
    setFilters((prev) => ({
      ...prev,
      since: dateStrings[0] ?? "",
      until: dateStrings[1] ?? "",
    }));
    setPage(1);
  };

  const emptyText = (
    <ListEmptyState
      hasFilters={hasFilters}
      noMatchText={t("ui05.state.noMatch")}
      noDataText={t("ui05.state.noData")}
      clearText={t("ui05.state.clearFilters")}
      onClear={resetFilters}
      testIdPrefix="audit"
    />
  );

  return (
    <>
      <PageHeader
        title={t("appLayout.menu.adminAudit")}
        actions={
          <Space wrap>
            <Dropdown
              menu={{ items: exportMenuItems }}
              trigger={["click"]}
              disabled={exporting}
            >
              <Button
                icon={<DownloadOutlined />}
                loading={exporting}
                disabled={exporting}
              >
                {t("audit.export.button")}
              </Button>
            </Dropdown>
            <Button icon={<ReloadOutlined />} onClick={handleRefresh}>
              {t("common.refresh")}
            </Button>
          </Space>
        }
        toolbar={
          <Space wrap>
            <Select
              allowClear
              placeholder={t("audit.filters.entityType")}
              style={{ width: 180, maxWidth: "100%" }}
              options={ENTITY_TYPE_OPTIONS}
              value={filters.entityType ? filters.entityType : undefined}
              onChange={(v) => updateFilter("entityType", v ?? "")}
            />
            <Select
              allowClear
              placeholder={t("audit.filters.action")}
              style={{ width: 120, maxWidth: "100%" }}
              options={ACTION_OPTIONS}
              value={filters.action ? filters.action : undefined}
              onChange={(v) => updateFilter("action", v ?? "")}
            />
            <DatePicker.RangePicker
              showTime
              value={rangeValue}
              onChange={handleRangeChange}
              placeholder={[t("audit.filters.since"), t("audit.filters.until")]}
              style={{ width: 340, maxWidth: "100%" }}
            />
            <Input
              allowClear
              placeholder={t("audit.filters.actor")}
              style={{ width: 160, maxWidth: "100%" }}
              value={filters.actor}
              onChange={(e) => updateFilter("actor", e.target.value)}
            />
            <Popover
              trigger={["click"]}
              placement="bottomLeft"
              content={
                <Space direction="vertical" style={{ width: 240 }}>
                  <Input
                    allowClear
                    placeholder={t("audit.filters.entityId")}
                    value={filters.entityId}
                    onChange={(e) => updateFilter("entityId", e.target.value)}
                  />
                  <Input
                    allowClear
                    placeholder={t("audit.filters.actorDepartments")}
                    value={filters.actorDepartments}
                    onChange={(e) =>
                      updateFilter("actorDepartments", e.target.value)
                    }
                  />
                </Space>
              }
            >
              <Button>
                {secondaryCount > 0
                  ? t("ui05.filter.moreCount", { count: secondaryCount })
                  : t("ui05.filter.more")}
              </Button>
            </Popover>
            <Button
              icon={<ReloadOutlined />}
              disabled={!hasFilters}
              onClick={resetFilters}
            >
              {t("forms.ontology.filter.reset")}
            </Button>
          </Space>
        }
      />

      {loadError && (
        <ListErrorAlert
          message={t("ui05.state.loadFailed")}
          detail={loadError}
          retryText={t("ui05.state.retry")}
          onRetry={() => void load()}
        />
      )}

      <Table
        rowKey="id"
        loading={loading}
        dataSource={logs}
        columns={columns}
        expandable={{
          expandedRowRender,
          columnTitle: t("audit.expandChanges"),
          columnWidth: 60,
        }}
        pagination={pagination}
        scroll={{ x: 930 }}
        locale={{ emptyText }}
      />
    </>
  );
}
