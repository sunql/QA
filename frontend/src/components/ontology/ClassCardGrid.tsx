/** 本体类**卡片视图**（V1.2 计划 §3.1）。
 *
 * 与列表视图**同一份数据来源**（后端分组端点一次给全量：分组 + 计数 + 卡片），
 * 只换呈现：
 * - 两种分组维度：**按对象类型** / **按责任部门 + 责任人**（两级）；
 * - 组标题可展开 / 收起；标题带类数量；
 * - 「仅看待维护」筛选 + **去重后**的待维护类数（同一类缺多项只计一次）；
 * - 卡片显示类名称、类编码、对象类型、责任部门、责任人、维护状态；
 * - 有写权限的用户点「去维护」→ 打开现有类编辑表单并定位首个缺项。
 *
 * ⚠️ 组标题文案走 i18n（服务端只给 kind + key）——「待维护」类标题必须有中英文两份。
 */

import { useMemo, useState } from "react";
import { Badge, Button, Checkbox, Empty, Segmented, Space, Spin, Tag, Tooltip } from "antd";
import { DownOutlined, RightOutlined, ToolOutlined } from "@ant-design/icons";
import { useTranslation } from "react-i18next";
import type {
  ClassGroupingDimension,
  ClassMissingField,
  OntologyClassCard,
  OntologyClassGroup,
  OntologyClassGrouping,
} from "../../types/ontologyClassGrouping";
import { contains } from "../../utils/ontologyFilter";
import type { FilterValues } from "../../utils/ontologyFilter";
import styles from "./ClassCardGrid.module.css";

/** 每组默认展示的卡片数（超出部分按「显示更多」增量展开 —— 计划 W1「分页加载卡片」）。 */
const GROUP_PAGE_SIZE = 12;

export interface ClassCardGridProps {
  grouping: OntologyClassGrouping | null;
  dimension: ClassGroupingDimension;
  onDimensionChange: (dimension: ClassGroupingDimension) => void;
  onlyPending: boolean;
  onOnlyPendingChange: (onlyPending: boolean) => void;
  /** 是否有写权限（无写权限 ⇒ 不显示「去维护」） */
  canEdit: boolean;
  /** 点「去维护」：带上首个缺项，让表单定位到该字段 */
  onMaintain: (card: OntologyClassCard, field: ClassMissingField) => void;
  /** 分组数据加载中 */
  loading?: boolean;
  /** **当前筛选条件**（列表视图同一套）⇒ 切换视图时沿用（计划 §3.1） */
  filters?: FilterValues;
  /** 点卡片标题 ⇒ 进入类详情（计划 §3.1「标题进入类详情」）；未传则标题不可点 */
  onOpenDetail?: (card: OntologyClassCard) => void;
}

/** 缺项 → i18n key 的映射（顺序 = 提示顺序：类型 → 部门 → 责任人）。 */
const MISSING_LABEL_KEYS: Record<ClassMissingField, string> = {
  objectType: "ontologyClassCard.missing.objectType",
  department: "ontologyClassCard.missing.department",
  user: "ontologyClassCard.missing.user",
};

export default function ClassCardGrid({
  grouping,
  dimension,
  onDimensionChange,
  onlyPending,
  onOnlyPendingChange,
  canEdit,
  onMaintain,
  loading = false,
  filters = {},
  onOpenDetail,
}: ClassCardGridProps): JSX.Element {
  const { t, i18n } = useTranslation();
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  // 每组已展开的卡片数（增量分页）
  const [shown, setShown] = useState<Record<string, number>>({});

  const cardsById = useMemo(() => {
    const map = new Map<number, OntologyClassCard>();
    (grouping?.classes ?? []).forEach((card) => map.set(card.id, card));
    return map;
  }, [grouping]);

  /**
   * 可见卡片 = 「仅看待维护」∩ **当前筛选条件**（与列表视图同一套
   * 类名/别名/源表/描述 子串匹配）⇒ 切换视图不丢筛选（计划 §3.1：
   * 「切换视图沿用当前搜索条件、筛选范围及访问权限」）。
   */
  const visibleCards = useMemo(() => {
    const all = grouping?.classes ?? [];
    const byPending = onlyPending
      ? all.filter((card) => card.missingFields.length > 0)
      : all;
    return byPending.filter(
      (card) =>
        contains(card.className, filters.className ?? "") &&
        contains(card.classAlias, filters.classAlias ?? "") &&
        contains(card.sourceTable, filters.sourceTable ?? "") &&
        contains(card.description, filters.description ?? ""),
    );
  }, [grouping, onlyPending, filters]);

  const visibleIds = useMemo(
    () => new Set(visibleCards.map((card) => card.id)),
    [visibleCards],
  );

  /** 组内取卡片（受「仅看待维护」影响）。 */
  const cardsOf = (classIds: number[]): OntologyClassCard[] =>
    classIds
      .filter((id) => visibleIds.has(id))
      .map((id) => cardsById.get(id))
      .filter((card): card is OntologyClassCard => card !== undefined);

  /**
   * 组标题：
   * - 类型组 ⇒ 用**枚举的中文名**（与表单「对象类型」下拉一致：主数据 Master /
   *   交易单据 Transaction / …）—— 服务端只给 `key`（枚举值）；
   * - 部门组 ⇒ 用服务端解析出的部门显示名；
   * - 「待维护 …」组 ⇒ 固定 i18n 文案。
   */
  const groupTitle = (group: {
    kind: string;
    key?: string | null;
    label?: string | null;
  }): string => {
    if (group.kind === "pendingType") return t("ontologyClassCard.group.pendingType");
    if (group.kind === "pendingDepartment") return t("ontologyClassCard.group.pendingDepartment");
    if (group.kind === "pendingUser") return t("ontologyClassCard.group.pendingUser");
    if (group.label) return group.label;
    if (group.kind === "type" && group.key) {
      const i18nKey = `enums.objectType.${group.key}`;
      return i18n.exists(i18nKey) ? t(i18nKey) : group.key;
    }
    return group.key ?? t("ontologyClassCard.group.unnamedType");
  };

  /**
   * 组顺序：**已维护的组在上、缺项的组在下**（用户反馈：正常情况下已维护对象类型的
   * 应该在上面，缺少的可以放到下面显示）。
   * - 类型组按枚举固定序（主数据 → 交易单据 → 参考配置 → 事件）；
   * - 部门组按显示名排；「待维护 …」组一律最后。
   */
  const orderedGroups = useMemo(() => {
    const groups = [...(grouping?.groups ?? [])];
    const isPending = (kind: string) => kind.startsWith("pending");
    const typeOrder = ["Master", "Transaction", "Reference", "Event"];
    return groups.sort((a, b) => {
      const pendingDiff =
        (isPending(a.kind) ? 1 : 0) - (isPending(b.kind) ? 1 : 0);
      if (pendingDiff !== 0) return pendingDiff;
      if (a.kind === "type" && b.kind === "type") {
        const ia = typeOrder.indexOf(a.key ?? "");
        const ib = typeOrder.indexOf(b.key ?? "");
        return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
      }
      return (a.label ?? a.key ?? "").localeCompare(b.label ?? b.key ?? "");
    });
  }, [grouping]);

  const renderCard = (card: OntologyClassCard) => {
    const missing = card.missingFields;
    const firstMissing = missing[0];
    return (
      <div
        key={card.id}
        className={styles.card}
        data-testid={`ontology-class-card-${card.id}`}
        data-missing={missing.join(",")}
      >
        <div className={styles.cardHeader}>
          {onOpenDetail ? (
            <button
              type="button"
              className={`${styles.cardName} ${styles.cardNameLink}`}
              title={card.className}
              data-testid={`ontology-class-card-open-${card.id}`}
              onClick={() => onOpenDetail(card)}
            >
              {card.className}
            </button>
          ) : (
            <span className={styles.cardName} title={card.className}>
              {card.className}
            </span>
          )}
          {card.objectType ? (
            <Tag color="blue" data-testid={`ontology-class-card-type-${card.id}`}>
              {card.objectType}
            </Tag>
          ) : null}
        </div>
        <div className={styles.cardMeta}>
          <span className={styles.metaItem}>
            {t("ontologyClassCard.field.department")}：
            {card.responsibleDepartmentName ?? card.responsibleDepartment ?? "-"}
          </span>
          <span className={styles.metaItem}>
            {t("ontologyClassCard.field.user")}：
            {card.responsibleUserName ?? card.responsibleUser ?? "-"}
          </span>
        </div>
        <div className={styles.cardFooter}>
          {missing.length > 0 ? (
            <>
              <Tag color="warning" data-testid={`ontology-class-card-pending-${card.id}`}>
                {t("ontologyClassCard.pendingTag")}
              </Tag>
              <Tooltip
                title={missing
                  .map((field) => t(MISSING_LABEL_KEYS[field]))
                  .join("、")}
              >
                <span className={styles.missingHint}>
                  {missing.map((field) => t(MISSING_LABEL_KEYS[field])).join("、")}
                </span>
              </Tooltip>
            </>
          ) : (
            <Tag color="green">{t("ontologyClassCard.normalTag")}</Tag>
          )}
          {canEdit && firstMissing ? (
            <Button
              size="small"
              type="link"
              icon={<ToolOutlined />}
              data-testid={`ontology-class-card-maintain-${card.id}`}
              onClick={() => onMaintain(card, firstMissing)}
            >
              {t("ontologyClassCard.maintainAction")}
            </Button>
          ) : null}
        </div>
      </div>
    );
  };

  const renderGroup = (group: OntologyClassGroup) => {
    const groupKey = `${group.kind}:${group.key ?? ""}`;
    const isCollapsed = collapsed[groupKey] === true;
    const allCards = cardsOf(group.classIds);
    // 筛选后该组已无卡片 ⇒ 不渲染（组计数随之收敛）
    if (allCards.length === 0) return null;
    // 增量分页：默认展示前 N 张，「显示更多」再展开下一批
    const limit = shown[groupKey] ?? GROUP_PAGE_SIZE;
    const ownCards = allCards.slice(0, limit);
    const remaining = allCards.length - ownCards.length;
    const subgroups = group.subgroups ?? [];
    return (
      <section key={groupKey} className={styles.group} data-testid={`ontology-class-group-${groupKey}`}>
        <button
          type="button"
          className={styles.groupHeader}
          aria-expanded={!isCollapsed}
          data-testid={`ontology-class-group-toggle-${groupKey}`}
          onClick={() =>
            setCollapsed((prev) => ({ ...prev, [groupKey]: !isCollapsed }))
          }
        >
          {isCollapsed ? <RightOutlined /> : <DownOutlined />}
          <span className={styles.groupTitle}>{groupTitle(group)}</span>
          {/* ⚠️ 徽标 = **该组（筛选后）总数**，不是「当前已渲染几张」（D03 · V1.4）。
              分页只控制「渲染多少张」，不改变「一共有多少张」⇒
              计数与明细一致；否则 13 张的组会显示「12」而实际有 13 张。 */}
          <Badge
            count={allCards.length}
            overflowCount={999}
            data-testid={`ontology-class-group-count-${groupKey}`}
          />
        </button>
        {isCollapsed ? null : (
          <div className={styles.groupBody}>
            {subgroups.length > 0 ? (
              subgroups.map((sub) => {
                const subKey = `${groupKey}::${sub.kind}:${sub.key ?? ""}`;
                const subCards = cardsOf(sub.classIds);
                if (subCards.length === 0) return null;
                return (
                  <div
                    key={subKey}
                    className={styles.subgroup}
                    data-testid={`ontology-class-subgroup-${subKey}`}
                  >
                    <div className={styles.subgroupTitle}>
                      {groupTitle(sub)}
                      <Badge count={subCards.length} overflowCount={999} />
                    </div>
                    <div className={styles.grid}>{subCards.map(renderCard)}</div>
                  </div>
                );
              })
            ) : (
              <>
                <div className={styles.grid}>{ownCards.map(renderCard)}</div>
                {remaining > 0 ? (
                  <Button
                    size="small"
                    onClick={() =>
                      setShown((prev) => ({
                        ...prev,
                        [groupKey]: (prev[groupKey] ?? GROUP_PAGE_SIZE) + GROUP_PAGE_SIZE,
                      }))
                    }
                    data-testid={`ontology-class-load-more-${groupKey}`}
                  >
                    {t("ontologyClassCard.loadMore", { count: remaining })}
                  </Button>
                ) : null}
              </>
            )}
          </div>
        )}
      </section>
    );
  };

  if (loading && !grouping) {
    return <Spin />;
  }

  if (!grouping) {
    return <Empty description={t("ontologyClassCard.empty")} />;
  }

  return (
    <div className={styles.wrapper} data-testid="ontology-class-card-view">
      <div className={styles.toolbar}>
        <Segmented
          value={dimension}
          onChange={(value) => onDimensionChange(value as ClassGroupingDimension)}
          options={[
            { value: "type", label: t("ontologyClassCard.dimension.type") },
            { value: "owner", label: t("ontologyClassCard.dimension.owner") },
          ]}
          data-testid="ontology-class-dimension-switch"
        />
        <Space>
          <Checkbox
            checked={onlyPending}
            onChange={(event) => onOnlyPendingChange(event.target.checked)}
            data-testid="ontology-class-only-pending"
          >
            {t("ontologyClassCard.onlyPending")}
          </Checkbox>
          <Badge
            count={grouping.pendingCount}
            overflowCount={999}
            data-testid="ontology-class-pending-count"
          />
        </Space>
      </div>

      {visibleCards.length === 0 ? (
        <Empty description={t("ontologyClassCard.empty")} />
      ) : (
        orderedGroups.map(renderGroup)
      )}
    </div>
  );
}
