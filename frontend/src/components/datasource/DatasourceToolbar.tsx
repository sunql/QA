/** UI-05：数据源列表筛选工具栏（关键词 + 类型 + 状态 + 重置，靠左/窄屏换行）。 */
import { Button, Input, Select, Space } from "antd";
import { useTranslation } from "../../i18n";
import type { DataSourceType } from "../../types/datasource";

export type DatasourceStatusFilter = "" | "active" | "inactive";

export interface DatasourceToolbarProps {
  keyword: string;
  typeFilter: string;
  statusFilter: DatasourceStatusFilter;
  typeOptions: { value: DataSourceType; label: string }[];
  hasFilters: boolean;
  onKeywordChange: (value: string) => void;
  onTypeChange: (value: string) => void;
  onStatusChange: (value: DatasourceStatusFilter) => void;
  onReset: () => void;
}

export default function DatasourceToolbar({
  keyword,
  typeFilter,
  statusFilter,
  typeOptions,
  hasFilters,
  onKeywordChange,
  onTypeChange,
  onStatusChange,
  onReset,
}: DatasourceToolbarProps): JSX.Element {
  const { t } = useTranslation();
  const statusOptions = [
    { value: "active", label: t("ui05.filter.active") },
    { value: "inactive", label: t("ui05.filter.inactive") },
  ];
  return (
    <Space wrap>
      <Input
        allowClear
        aria-label={t("ui05.filter.keyword")}
        placeholder={t("ui05.datasource.searchPlaceholder")}
        style={{ width: 260, maxWidth: "100%" }}
        value={keyword}
        onChange={(e) => onKeywordChange(e.target.value)}
      />
      <Select
        allowClear
        data-testid="datasource-type-filter"
        aria-label={t("ui05.filter.type")}
        placeholder={t("ui05.filter.type")}
        style={{ width: 160, maxWidth: "100%" }}
        options={typeOptions}
        value={typeFilter || undefined}
        onChange={(v) => onTypeChange(v ?? "")}
      />
      <Select
        allowClear
        data-testid="datasource-status-filter"
        aria-label={t("ui05.filter.status")}
        placeholder={t("ui05.filter.status")}
        style={{ width: 140, maxWidth: "100%" }}
        options={statusOptions}
        value={statusFilter || undefined}
        onChange={(v) => onStatusChange((v ?? "") as DatasourceStatusFilter)}
      />
      <Button disabled={!hasFilters} onClick={onReset}>
        {t("ui05.filter.reset")}
      </Button>
    </Space>
  );
}
