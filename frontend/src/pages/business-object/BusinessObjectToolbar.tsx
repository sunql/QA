/** 业务对象页的**工具条**（动作按钮 + 视图切换 + 数据域筛选 + 搜索 / 状态筛选）。
 *
 * 拆成独立文件的理由：这三行控件与页面主逻辑（取数 / 详情 / 维护弹窗）无关，
 * 独立成组件后 `BusinessObjectPage` 只管数据与动作（也把页面函数压到可读长度）。
 *
 * ⚠️ 每个动作都带一句话说明（做什么 / 有无不可逆后果 / 冲突怎么办）——
 *    见《界面可用性与可理解性规范》§2.2。
 */

import { Button, Input, Segmented, Select, Space, Tooltip } from "antd";
import { useTranslation } from "../../i18n";
import type { DataDomain } from "../../types/dataDomain";

interface BusinessObjectToolbarProps {
  /** 是否具备维护权（无则不展示写入口）。 */
  canMaintain: boolean;
  /** 已启用的数据域（筛选按钮）。 */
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
  onCreate: () => void;
  onOpenModeling: () => void;
  onViewChange: (view: "list" | "card") => void;
  onDomainChange: (domain: string) => void;
  onStatusChange: (status: string) => void;
  onSearchChange: (value: string) => void;
}

export default function BusinessObjectToolbar(
  props: BusinessObjectToolbarProps,
): JSX.Element {
  const {
    canMaintain,
    domains,
    view,
    domain,
    status,
    searchInput,
    total,
    showTotal,
    onCreate,
    onOpenModeling,
    onViewChange,
    onDomainChange,
    onStatusChange,
    onSearchChange,
  } = props;
  const { t } = useTranslation();

  return (
    <>
      <Space style={{ marginBottom: 12 }} wrap>
        {canMaintain ? (
          <Tooltip title={t("businessObject.actionHint.create")}>
            <Button type="primary" onClick={onCreate}>
              {t("businessObject.newButton")}
            </Button>
          </Tooltip>
        ) : null}
        <Tooltip title={t("businessObject.actionHint.modeling")}>
          <Button onClick={onOpenModeling}>
            {t("objectWorkbench.list.newModeling")}
          </Button>
        </Tooltip>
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
      </Space>
      <Space style={{ marginBottom: 12 }} wrap>
        <Tooltip title={t("businessObject.actionHint.domain")}>
          <Button
            type={domain === "" ? "primary" : "default"}
            onClick={() => onDomainChange("")}
          >
            {t("businessObject.filters.allDomains")}
          </Button>
        </Tooltip>
        {domains.map((d) => (
          <Tooltip key={d.code} title={t("businessObject.actionHint.domain")}>
            <Button
              type={domain === d.code ? "primary" : "default"}
              onClick={() => onDomainChange(d.code)}
            >
              {d.name}
            </Button>
          </Tooltip>
        ))}
      </Space>
      <Space style={{ marginBottom: 12 }} wrap>
        <Tooltip title={t("businessObject.actionHint.search")}>
          <Input
            allowClear
            placeholder={t("businessObject.filters.searchPlaceholder")}
            value={searchInput}
            onChange={(e) => onSearchChange(e.target.value)}
            style={{ width: 240 }}
          />
        </Tooltip>
        <Tooltip title={t("businessObject.actionHint.status")}>
          <Select
            value={status}
            options={[
              { value: "all", label: t("businessObject.filters.allStatus") },
              { value: "bound", label: t("businessObject.filters.bound") },
              { value: "unbound", label: t("businessObject.filters.unbound") },
            ]}
            onChange={(value) => onStatusChange(String(value))}
            style={{ width: 180 }}
          />
        </Tooltip>
        {showTotal ? (
          <span data-testid="ont01-total">
            {t("businessObject.filters.total", { count: total })}
          </span>
        ) : null}
      </Space>
    </>
  );
}
