import { useEffect, useState, useCallback, useMemo } from "react";
import {
  Alert,
  Table,
  Button,
  Space,
  Tag,
  Tooltip,
  Popconfirm,
  message,
} from "antd";
import { PlusOutlined, ReloadOutlined } from "@ant-design/icons";
import {
  listKpis,
  deleteKpi,
  syncMissingKpi,
  resyncKpiEmbedding,
} from "../api/kpiCatalog";
import { listMetrics } from "../api/ontology";
import type { MetricStatus, OntologyMetric } from "../types/ontology";
import type { KpiCatalog, KpiStatus } from "../types/kpiCatalog";
import { useTranslation } from "../i18n";
import PageHeader from "../components/layout/PageHeader";
import KpiCatalogFormModal from "../components/kpi/KpiCatalogFormModal";
import { useAuthStore } from "../stores/authStore";
import { useDatasourceOptions, datasourceName } from "../hooks/useDatasourceOptions";
import { useTablePagination } from "../utils/useTablePagination";
import FilterBar from "../components/ontology/FilterBar";
import type { FilterField } from "../components/ontology/FilterBar";
import { contains, matchSelect } from "../utils/ontologyFilter";
import type { FilterValues } from "../utils/ontologyFilter";
import { useDataPerspective } from "./data-perspective/DataPerspectiveContext";
import PerspectiveSwitcher from "./data-perspective/PerspectiveSwitcher";
import { hasOpenDialog } from "./data-perspective/dialogDirty";

/** 状态 Tag 配色（Phase 4.1）。 */
const KPI_STATUS_TAG_COLOR: Record<KpiStatus, string> = {
  DRAFT: "default",
  PUBLISHED: "green",
  DEPRECATED: "orange",
};

/** 本体指标状态 Tag 配色（位于「技术形态挂靠」列）。 */
/** 列宽合计：200+220+240+120+80+160+120+200+90+110+240 = 1780（NAV-F05 局部横滚）。 */
const KPI_CATALOG_TABLE_SCROLL_X = 1780;

const METRIC_STATUS_TAG_COLOR: Record<MetricStatus, string> = {
  DRAFT: "default",
  PUBLISHED: "green",
};

export default function KpiCatalogPage() {
  const { t } = useTranslation();
  const { perspective } = useDataPerspective();
  // 写入口（新建/编辑/删除）一律 admin：KPI 名称与 semantic_keywords 决定
  // L1 匹配与 B3 契约注入方向（feat-kpi-match-v2 评审 HIGH-1）。后端同样强制。
  const user = useAuthStore((s) => s.user);
  const isAdmin = (user?.roles ?? []).includes("admin");
  const { pagination } = useTablePagination();
  const sources = useDatasourceOptions();
  const [kpis, setKpis] = useState<KpiCatalog[]>([]);
  const [metrics, setMetrics] = useState<OntologyMetric[]>([]);
  const [loading, setLoading] = useState(false);
  // 全量对账按钮加载态
  const [syncingAll, setSyncingAll] = useState(false);
  // 行级重建加载态（不可变更新：复制后增删）
  const [syncingIds, setSyncingIds] = useState<Set<number>>(new Set<number>());
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<KpiCatalog | null>(null);
  const [filters, setFilters] = useState<FilterValues>({});
  const updateFilter = useCallback(
    (k: string, v: string) => setFilters((prev) => ({ ...prev, [k]: v })),
    [],
  );
  const resetFilters = useCallback(() => setFilters({}), []);
  const filtered = useMemo(() => {
    return kpis.filter((k) => {
      if (!contains(k.kpiCode, filters.kpiCode ?? "")) return false;
      if (!contains(k.kpiName, filters.kpiName ?? "")) return false;
      if (!contains(k.owner, filters.owner ?? "")) return false;
      if (!matchSelect(filters.status ?? "", k.status)) return false;
      return true;
    });
  }, [kpis, filters]);
  const filterFields: FilterField[] = [
    { key: "kpiCode", label: t("kpiCatalog.columns.kpiCode") },
    { key: "kpiName", label: t("kpiCatalog.columns.kpiName") },
    { key: "owner", label: t("kpiCatalog.columns.owner") },
    { key: "status", label: t("kpiCatalog.columns.status"), type: "select" },
  ];

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setKpis(await listKpis());
    } catch {
      // 错误由拦截器提示
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // 指标列表与 KPI 列表互不依赖：一个失败不该影响另一个。
  const loadMetrics = useCallback(async () => {
    try {
      setMetrics(await listMetrics());
    } catch {
      // 错误已由 axios 拦截器 toast；此处降级为空列表，
      // 只影响「技术形态挂靠」列与「挂靠本体指标」下拉，不阻断页面其余部分。
      setMetrics([]);
    }
  }, []);

  useEffect(() => {
    void loadMetrics();
  }, [loadMetrics]);

  // 避免每行都 find
  const metricsById = useMemo(
    () => new Map(metrics.map((m) => [m.id, m])),
    [metrics],
  );

  // 表单初值必须是全新对象（tags 数组不得跨次打开共享实例）

  const openCreate = () => {
    setEditing(null);
    setModalOpen(true);
  };

  const openEdit = (record: KpiCatalog) => {
    setEditing(record);
    setModalOpen(true);
  };

  const handleDelete = async (id: number) => {
    try {
      await deleteKpi(id);
      void message.success(t("toast.deleted"));
      void load();
    } catch {
      // 错误由拦截器提示
    }
  };



  const columns = [
    { title: t("kpiCatalog.columns.kpiCode"), dataIndex: "kpiCode", width: 200 },
    { title: t("kpiCatalog.columns.kpiName"), dataIndex: "kpiName", width: 220 },
    {
      title: t("kpiCatalog.columns.businessDefinition"),
      dataIndex: "businessDefinition",
      width: 240,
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
    { title: t("kpiCatalog.columns.grain"), dataIndex: "grain", width: 120 },
    { title: t("kpiCatalog.columns.unit"), dataIndex: "unit", width: 80 },
    {
      title: t("kpiCatalog.columns.datasourceId"),
      dataIndex: "datasourceId",
      width: 160,
      render: (id: number | null) =>
        id ? (
          datasourceName(sources, id)
        ) : (
          <Tag color="default">{t("kpiCatalog.unbound")}</Tag>
        ),
    },
    { title: t("kpiCatalog.columns.owner"), dataIndex: "owner", width: 120 },
    {
      title: t("kpiCatalog.columns.metricId"),
      dataIndex: "metricId",
      width: 200,
      render: (id: number | null) => {
        if (!id) {
          return <Tag color="orange">{t("kpiCatalog.technical.unlinked")}</Tag>;
        }
        const metric = metricsById.get(id);
        if (!metric) {
          return <Tag color="default">{`ID:${id}`}</Tag>;
        }
        return (
          <Space size={4}>
            <span>{metric.metricName}</span>
            <Tag color={METRIC_STATUS_TAG_COLOR[metric.status]}>
              {t(`enums.metricStatus.${metric.status}`)}
            </Tag>
          </Space>
        );
      },
    },
    {
      title: t("kpiCatalog.columns.version"),
      dataIndex: "version",
      width: 90,
      render: (v: string, row: KpiCatalog) => (
        <span>
          {v}
          {row.revisionCount > 0 ? ` (+${row.revisionCount})` : ""}
        </span>
      ),
    },
    {
      title: t("kpiCatalog.columns.status"),
      dataIndex: "status",
      width: 110,
      render: (v: KpiStatus) => (
        <Tag color={KPI_STATUS_TAG_COLOR[v]}>{t(`enums.kpiStatus.${v}`)}</Tag>
      ),
    },
    // 非 admin 不渲染写操作列（后端同样 403）
    ...(isAdmin
      ? [
          {
            title: t("kpiCatalog.columns.actions"),
            width: 240,
            render: (_: unknown, record: KpiCatalog) => (
              <Space wrap>
                <Button size="small" onClick={() => openEdit(record)}>
                  {t("common.edit")}
                </Button>
                <Popconfirm
                  title={t("kpiCatalog.deleteConfirm")}
                  onConfirm={() => void handleDelete(record.id)}
                >
                  <Button size="small" danger>
                    {t("common.delete")}
                  </Button>
                </Popconfirm>
                <Button
                  size="small"
                  loading={syncingIds.has(record.id)}
                  onClick={async () => {
                    setSyncingIds((prev) => new Set(prev).add(record.id));
                    try {
                      await resyncKpiEmbedding(record.id);
                      void message.success(
                        t("kpiCatalog.resyncDone", { code: record.kpiCode }),
                      );
                    } catch (e) {
                      const err = e as Error & { status?: number };
                      if (err.status === 409) {
                        void message.error(t("kpiCatalog.resyncNotPublished"));
                      } else {
                        void message.error(t("kpiCatalog.resyncFailed"));
                      }
                    } finally {
                      setSyncingIds((prev) => {
                        const next = new Set(prev);
                        next.delete(record.id);
                        return next;
                      });
                    }
                  }}
                >
                  {t("kpiCatalog.resyncButton")}
                </Button>
              </Space>
            ),
          },
        ]
      : []),
  ];

  return (
    <>
      <PageHeader
        title={t("kpiCatalog.title")}
        actions={
          <Space wrap>
            <PerspectiveSwitcher isDirty={hasOpenDialog} />
            <Button icon={<ReloadOutlined />} onClick={() => void load()}>
              {t("common.refresh")}
            </Button>
            {isAdmin ? (
              <Button
                loading={syncingAll}
                onClick={async () => {
                  setSyncingAll(true);
                  try {
                    const r = await syncMissingKpi();
                    // C11：有失败即不得宣称「无缺失」——失败优先，否则降级读会把
                    // 「没能查出来」（计数全 0）报成绿色「已是最新」。
                    const missing =
                      r.vectorMissingCount +
                      r.graphMissingCount +
                      r.vectorOrphanCount;
                    if (r.failedCount > 0) {
                      void message.warning(
                        t("kpiCatalog.syncAllPartial", { failed: r.failedCount }),
                      );
                    } else if (missing === 0) {
                      void message.success(t("kpiCatalog.syncAllNone"));
                    } else {
                      void message.success(
                        t("kpiCatalog.syncAllDone", {
                          vector: r.vectorSyncedCount,
                          graph: r.graphSyncedCount,
                        }),
                      );
                    }
                  } catch {
                    void message.error(t("kpiCatalog.syncAllFailed"));
                  } finally {
                    setSyncingAll(false);
                  }
                }}
              >
                {t("kpiCatalog.syncAllButton")}
              </Button>
            ) : null}
            {isAdmin ? (
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                {t("kpiCatalog.newButton")}
              </Button>
            ) : null}
          </Space>
        }
      />
      {perspective === "business" ? (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("nav05.kpiCatalog.businessNoticeTitle")}
          description={t("nav05.kpiCatalog.businessNoticeDesc")}
        />
      ) : null}
      <FilterBar
        fields={filterFields}
        values={filters}
        onChange={updateFilter}
        onReset={resetFilters}
      />
      <Table
        rowKey="id"
        loading={loading}
        dataSource={filtered}
        columns={columns}
        pagination={pagination}
        scroll={{ x: KPI_CATALOG_TABLE_SCROLL_X }}
      />
      <KpiCatalogFormModal
        open={modalOpen}
        record={editing}
        onCancel={() => setModalOpen(false)}
        onSaved={() => {
          setModalOpen(false);
          void load();
        }}
      />
    </>
  );
}
