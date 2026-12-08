/** 本体资产卡：按可见数据源列表 + 未归属桶 + 「全库合计」行。
 *
 * 口径（勿相加）：
 * - 合计行语义是**全库合计**（后端 `totals` 独立统计），不是各行相加；
 *   同名物理表跨数据源时同一类会被多行各记一次，`Σrows` 可能 > `totals`。
 * - 未归属桶 = 不绑定任何数据源的类（不含绑定在不可见数据源上的类）。
 */
import { Card, Empty, Table } from "antd";
import type { ColumnsType } from "antd/es/table";

import { useTranslation } from "../../i18n";
import styles from "../../pages/HomeDashboardPage.module.css";
import type {
  HomeOntologyAssetCounts,
  HomeOntologyAssets,
} from "../../types/home";
import { formatCount } from "./homeFormat";

const UNBOUND_ROW_KEY = "unbound";
const TOTALS_ROW_KEY = "totals";

type AssetRowKind = "datasource" | "unbound" | "totals";

interface AssetTableRow extends HomeOntologyAssetCounts {
  key: string;
  label: string;
  kind: AssetRowKind;
}

interface HomeOntologyAssetsCardProps {
  assets: HomeOntologyAssets;
}

export default function HomeOntologyAssetsCard({
  assets,
}: HomeOntologyAssetsCardProps): JSX.Element {
  const { t } = useTranslation();

  const columns: ColumnsType<AssetTableRow> = [
    {
      title: t("home.ontology.columns.datasource"),
      key: "datasource",
      render: (_value: unknown, record: AssetTableRow) =>
        record.kind === "datasource" ? record.label : <strong>{record.label}</strong>,
    },
    {
      title: t("home.ontology.columns.ontologyClass"),
      key: "classCount",
      align: "right",
      render: (_value: unknown, record: AssetTableRow) =>
        formatCount(record.classCount),
    },
    {
      title: t("home.ontology.columns.property"),
      key: "propertyCount",
      align: "right",
      render: (_value: unknown, record: AssetTableRow) =>
        formatCount(record.propertyCount),
    },
    {
      title: t("home.ontology.columns.metric"),
      key: "metricCount",
      align: "right",
      render: (_value: unknown, record: AssetTableRow) =>
        formatCount(record.metricCount),
    },
    {
      title: t("home.ontology.columns.kpi"),
      key: "kpiCount",
      align: "right",
      render: (_value: unknown, record: AssetTableRow) =>
        formatCount(record.kpiCount),
    },
    {
      title: t("home.ontology.columns.join"),
      key: "joinCount",
      align: "right",
      render: (_value: unknown, record: AssetTableRow) =>
        formatCount(record.joinCount),
    },
    {
      title: t("home.ontology.columns.relation"),
      key: "relationCount",
      align: "right",
      render: (_value: unknown, record: AssetTableRow) =>
        formatCount(record.relationCount),
    },
  ];

  const rows: AssetTableRow[] = [
    ...assets.rows.map((row) => ({
      key: `ds-${row.datasourceId}`,
      label: row.datasourceName,
      kind: "datasource" as const,
      classCount: row.classCount,
      propertyCount: row.propertyCount,
      metricCount: row.metricCount,
      kpiCount: row.kpiCount,
      joinCount: row.joinCount,
      relationCount: row.relationCount,
    })),
    {
      key: UNBOUND_ROW_KEY,
      label: t("home.ontology.unbound"),
      kind: "unbound" as const,
      ...assets.unbound,
    },
    {
      key: TOTALS_ROW_KEY,
      label: t("home.ontology.totals"),
      kind: "totals" as const,
      ...assets.totals,
    },
  ];

  const hasData = assets.rows.length > 0;

  return (
    <div data-testid="home-ontology-assets-card">
      <Card
        size="small"
        title={t("home.sections.ontologyAssets")}
        extra={
          <span className={styles.greetingMeta}>
            {t("home.ontology.datasourceCount", {
              count: assets.datasourceCount,
            })}
          </span>
        }
      >
        {!hasData ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={t("home.ontology.empty")}
          />
        ) : (
          <>
            <Table<AssetTableRow>
              size="small"
              pagination={false}
              rowKey="key"
              columns={columns}
              dataSource={rows}
            />
            <p className={styles.ontologyNote}>{t("home.ontology.sumNote")}</p>
          </>
        )}
      </Card>
    </div>
  );
}
