/** UI-V07 · V31 业务对象页的**搜索与筛选栏**（页面标题行之下的一行）。
 *
 * 相对旧实现的三点变化（任务书 UI-V07 §3.2 / §3.3）：
 * - 搜索框不再是固定 240px，而是**宽搜索占剩余宽度**（flex 撑满）；
 * - 三段独立换行（新建/域按钮/搜索）合并成**一行**：域选择 + 宽搜索在左，
 *   状态 / 视图 / 数量靠右；20 个数据域不再换行 ⇒ 域选择器是可搜索单选；
 * - 窄屏（<1024px）把筛选控件收进「筛选面板」，390 下不裁切。
 *
 * 数据域筛选从「一排按钮」改成下拉是**必做项**：20 个域铺开会把工具栏撑成两行，
 * 卡片首屏就被推到 260px 目标之外。
 */

import { useMemo, useState } from "react";
import { Button, Drawer, Input, Segmented, Select, Tooltip } from "antd";

import { useTranslation } from "../../i18n";
import type { DataDomain } from "../../types/dataDomain";
import {
  BUSINESS_OBJECT_GROUP_DIMENSIONS,
  type BusinessObjectGroupDimension,
} from "./businessObjectGrouping";
import { BO_UI_TEXT, renderUiText } from "./businessObjectUiText";
import { useNarrowViewport } from "./useNarrowViewport";
import styles from "./BusinessObjectToolbar.module.css";

/** 「全部域」在 Select 里的内部取值（真实数据域 code 是大写，不会撞上）。 */
const ALL_DOMAINS_VALUE = "__ALL_DOMAINS__";

export interface DomainOption {
  value: string;
  label: string;
}

/** 域下拉的候选项：首项是「全部域」，其余是已启用的数据域（中文名 + 原始 code）。 */
export function buildDomainOptions(
  domains: DataDomain[],
  allLabel: string,
): DomainOption[] {
  return [
    { value: ALL_DOMAINS_VALUE, label: allLabel },
    ...domains.map((item) => ({ value: item.code, label: item.name })),
  ];
}

/** 域下拉的搜索匹配：中文名与原始 code 都可搜（找不到中文名时按 code 也能选中）。 */
export function matchesDomain(
  input: string,
  option?: { label?: unknown; value?: unknown },
): boolean {
  const needle = input.trim().toLowerCase();
  if (!needle) return true;
  const label = typeof option?.label === "string" ? option.label : "";
  const value = String(option?.value ?? "");
  return (
    label.toLowerCase().includes(needle) ||
    value.toLowerCase().includes(needle)
  );
}

interface BusinessObjectToolbarProps {
  /** 已启用的数据域（可搜索单选的下拉候选）。 */
  domains: DataDomain[];
  /** 当前视图。 */
  view: "list" | "card";
  /** 当前数据域筛选（空 = 全部）。 */
  domain: string;
  /** 当前状态筛选。 */
  status: string;
  /** 当前搜索关键词。 */
  searchInput: string;
  /** 当前筛选后的条数。 */
  total: number;
  /** 是否展示条数（加载中 / 出错时**不展示**，避免显示假零）。 */
  showTotal: boolean;
  /** 分组维度（缺省 `none` = 不分组）。 */
  group?: BusinessObjectGroupDimension;
  onGroupChange?: (group: BusinessObjectGroupDimension) => void;
  onViewChange: (view: "list" | "card") => void;
  onDomainChange: (domain: string) => void;
  onStatusChange: (status: string) => void;
  onSearchChange: (value: string) => void;
}

interface SearchFieldProps {
  value: string;
  onChange: (value: string) => void;
}

interface DomainSelectProps {
  domains: DataDomain[];
  domain: string;
  onDomainChange: (domain: string) => void;
}

interface StatusSelectProps {
  status: string;
  onStatusChange: (status: string) => void;
}

interface ViewSwitchProps {
  view: "list" | "card";
  onViewChange: (view: "list" | "card") => void;
}

interface GroupSelectProps {
  group: BusinessObjectGroupDimension;
  onGroupChange: (group: BusinessObjectGroupDimension) => void;
}

interface TotalNodeProps {
  total: number;
  showTotal: boolean;
}

/** 窄屏形态用同一套筛选状态与回调，只是排布不同。 */
type NarrowToolbarProps = BusinessObjectToolbarProps;

function TotalNode({ total, showTotal }: TotalNodeProps): JSX.Element | null {
  const { t } = useTranslation();
  // 加载中 / 出错时**不展示**条数，避免显示假零（沿用改前口径）
  if (!showTotal) return null;
  return (
    <span className={styles.total} data-testid="ont01-total">
      {t("businessObject.filters.total", { count: total })}
    </span>
  );
}

function SearchField({ value, onChange }: SearchFieldProps): JSX.Element {
  const { t } = useTranslation();
  return (
    <div className={styles.searchSlot}>
      <Tooltip title={t("businessObject.actionHint.search")}>
        <Input
          allowClear
          placeholder={t("businessObject.filters.searchPlaceholder")}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          data-testid="bizobj-search"
        />
      </Tooltip>
    </div>
  );
}

function DomainSelect({
  domains,
  domain,
  onDomainChange,
}: DomainSelectProps): JSX.Element {
  const { t } = useTranslation();
  const options = useMemo(
    () =>
      buildDomainOptions(domains, t("businessObject.filters.allDomains")),
    [domains, t],
  );

  return (
    <div className={styles.domainSlot} data-testid="bizobj-domain-select">
      <Tooltip title={t("businessObject.actionHint.domain")}>
        <Select
          showSearch
          allowClear
          value={domain === "" ? ALL_DOMAINS_VALUE : domain}
          options={options}
          placeholder={t("businessObject.filters.allDomains")}
          filterOption={(input, option) => matchesDomain(input, option)}
          onChange={(value) =>
            onDomainChange(value === ALL_DOMAINS_VALUE ? "" : String(value ?? ""))
          }
        />
      </Tooltip>
    </div>
  );
}

function StatusSelect({
  status,
  onStatusChange,
}: StatusSelectProps): JSX.Element {
  const { t } = useTranslation();
  return (
    <div className={styles.statusSlot} data-testid="bizobj-status-select">
      <Tooltip title={t("businessObject.actionHint.status")}>
        <Select
          value={status}
          options={[
            { value: "all", label: t("businessObject.filters.allStatus") },
            { value: "bound", label: t("businessObject.filters.bound") },
            { value: "unbound", label: t("businessObject.filters.unbound") },
          ]}
          onChange={(value) => onStatusChange(String(value))}
        />
      </Tooltip>
    </div>
  );
}

/** 分组维度选择：不分组 / 对象类型 / 责任部门 / 责任人。 */
function GroupSelect({ group, onGroupChange }: GroupSelectProps): JSX.Element {
  const { t, locale } = useTranslation();
  const options = useMemo(
    () =>
      BUSINESS_OBJECT_GROUP_DIMENSIONS.map((dimension) => ({
        value: dimension,
        label:
          dimension === "none"
            ? renderUiText(t, locale, BO_UI_TEXT.groupNone)
            : dimension === "type"
              ? renderUiText(t, locale, BO_UI_TEXT.groupType)
              : dimension === "department"
                ? renderUiText(t, locale, BO_UI_TEXT.groupDepartment)
                : renderUiText(t, locale, BO_UI_TEXT.groupUser),
      })),
    [t, locale],
  );
  const label = renderUiText(t, locale, BO_UI_TEXT.groupLabel);
  return (
    <div className={styles.groupSlot} data-testid="bizobj-group-select">
      <Tooltip title={label}>
        <Select
          value={group}
          options={options}
          aria-label={label}
          onChange={(value) =>
            onGroupChange(value as BusinessObjectGroupDimension)
          }
        />
      </Tooltip>
    </div>
  );
}

function ViewSwitch({ view, onViewChange }: ViewSwitchProps): JSX.Element {
  const { t } = useTranslation();
  return (
    <Tooltip
      title={
        view === "list"
          ? t("businessObject.actionHint.list")
          : t("businessObject.actionHint.card")
      }
    >
      <Segmented
        value={view}
        options={[
          { label: t("businessObject.view.list"), value: "list" },
          { label: t("businessObject.view.card"), value: "card" },
        ]}
        onChange={(value) => onViewChange(value as "list" | "card")}
      />
    </Tooltip>
  );
}

/** 窄屏形态：行内只留「宽搜索 + 条数 + 筛选入口」，其余筛选控件收进抽屉面板。 */
function NarrowToolbar(props: NarrowToolbarProps): JSX.Element {
  const {
    domains,
    view,
    domain,
    status,
    searchInput,
    total,
    showTotal,
    group = "none",
    onGroupChange = () => undefined,
    onViewChange,
    onDomainChange,
    onStatusChange,
    onSearchChange,
  } = props;
  const [panelOpen, setPanelOpen] = useState(false);
  const { t } = useTranslation();

  return (
    <div className={styles.row} data-testid="bizobj-toolbar-row">
      <SearchField value={searchInput} onChange={onSearchChange} />
      {/* 条数留在行内（不藏进面板）：筛选面板一关就看不到「还有多少条」 */}
      <TotalNode total={total} showTotal={showTotal} />
      <Button
        className={styles.filterTrigger}
        onClick={() => setPanelOpen(true)}
        data-testid="bizobj-filter-trigger"
        aria-haspopup="dialog"
        aria-expanded={panelOpen}
      >
        {t("businessObject.filters.openPanel")}
      </Button>
      <Drawer
        open={panelOpen}
        onClose={() => setPanelOpen(false)}
        title={t("businessObject.filters.openPanel")}
        placement="bottom"
        height="auto"
        data-testid="bizobj-filter-panel"
      >
        <div className={styles.panelStack}>
          <DomainSelect
            domains={domains}
            domain={domain}
            onDomainChange={onDomainChange}
          />
          <StatusSelect status={status} onStatusChange={onStatusChange} />
          <GroupSelect group={group} onGroupChange={onGroupChange} />
          <ViewSwitch view={view} onViewChange={onViewChange} />
        </div>
      </Drawer>
    </div>
  );
}

export default function BusinessObjectToolbar(
  props: BusinessObjectToolbarProps,
): JSX.Element {
  const {
    domains,
    view,
    domain,
    status,
    searchInput,
    total,
    showTotal,
    group = "none",
    onGroupChange = () => undefined,
    onViewChange,
    onDomainChange,
    onStatusChange,
    onSearchChange,
  } = props;
  const isNarrow = useNarrowViewport();

  if (isNarrow) {
    return (
      <NarrowToolbar
        domains={domains}
        view={view}
        domain={domain}
        status={status}
        searchInput={searchInput}
        total={total}
        showTotal={showTotal}
        group={group}
        onGroupChange={onGroupChange}
        onViewChange={onViewChange}
        onDomainChange={onDomainChange}
        onStatusChange={onStatusChange}
        onSearchChange={onSearchChange}
      />
    );
  }

  return (
    <div className={styles.row} data-testid="bizobj-toolbar-row">
      <div className={styles.leftGroup}>
        <DomainSelect
          domains={domains}
          domain={domain}
          onDomainChange={onDomainChange}
        />
        <SearchField value={searchInput} onChange={onSearchChange} />
      </div>
      <div className={styles.rightGroup}>
        <StatusSelect status={status} onStatusChange={onStatusChange} />
        <GroupSelect group={group} onGroupChange={onGroupChange} />
        <ViewSwitch view={view} onViewChange={onViewChange} />
        <TotalNode total={total} showTotal={showTotal} />
      </div>
    </div>
  );
}
