/** 业务对象卡片视图（ONT-01 双视图的「卡片」一侧，UI-03 V31 原型对齐；C01 收口）。
 *
 * 信息层级（与原型一致）：
 * - 名称前：按对象类型区分的图标（供应商 / 物料 / 订单 / 到货 / 未知兜底）；
 * - 名称（长名称省略，可聚焦 tooltip 查看完整值；对象码仅在技术视角显示）；
 * - 下面依次：业务域（中文名；域码仅在技术视角显示）→ 真实状态（中文标签）
 *   → 责任部门 / 责任人（**各自独立**，缺哪项哪项「待维护」）；
 * - 次要信息：描述（两行省略 + 可聚焦 tooltip）、图标签、关联域（可聚焦 tooltip）；
 * - 右上角：hover / 聚焦显形的「编辑 / 删除」操作（触屏常显）。
 *
 * 可达性：整卡可点进详情 ⇒ role="link" + tabIndex + Enter；操作区阻止冒泡
 * （点击与键盘）避免同时触发卡片跳转。
 *
 * ⚠️ 不得把 `enabled` / 责任完整性 / 关联本体解释为已发布：状态只取真实
 *    `publishStatus`（B01 契约），缺失显示「待维护」（见 businessObjectCardMeta.ts）。
 * ⚠️ C01：业务视角不展示对象码 / 域码（UI-V08 §3.2 放详情技术区）；
 *    技术视角两者照旧保留。图标签是有用业务标识，两个视角都保留。
 */

import {
  AppstoreOutlined,
  CodeSandboxOutlined,
  DeleteOutlined,
  EditOutlined,
  InboxOutlined,
  ProfileOutlined,
  ShopOutlined,
} from "@ant-design/icons";
import { Button, Popconfirm, Tag, Tooltip } from "antd";
import type { ComponentType, KeyboardEvent, MouseEvent } from "react";
import { useTranslation } from "../../i18n";
import type { BusinessObject } from "../../types/businessObject";
import type { OntologyClass } from "../../types/ontology";
import CardSurface from "../../components/common/CardSurface";
import { explainDomain } from "./businessObjectLabels";
import {
  businessObjectStatusColor,
  formatBusinessObjectStatus,
  readBusinessObjectCardMeta,
} from "./businessObjectCardMeta";
import {
  isTechnicalFieldVisible,
  type BusinessObjectFieldScope,
} from "./businessObjectFieldVisibility";
import {
  resolveBusinessObjectKind,
  type BusinessObjectKind,
} from "./businessObjectKind";
import styles from "./BusinessObjectCardGrid.module.css";

interface BusinessObjectCardGridProps {
  rows: BusinessObject[];
  /** 数据域 code → 中文名（卡片里「中文名（技术视角附原始 code）」）。 */
  nameByCode: ReadonlyMap<string, string>;
  /** 是否具备维护权（无则**不展示**编辑 / 删除入口，与列表视图同口径）。 */
  canMaintain: boolean;
  /** 打开编辑弹窗（与列表视图的「编辑」共用同一处理函数） */
  onEdit: (row: BusinessObject) => void;
  /** 删除（code） */
  onDelete: (code: string) => void;
  /** 进入详情页 */
  onOpenDetail: (row: BusinessObject) => void;
  /** 详情链接的查询后缀（如 ?perspective=business），保持同对象上下文 */
  detailSearch?: string;
  /** 业务 / 技术字段作用域（缺省 technical ⇒ 保持旧口径，字段全在）。 */
  fieldScope?: BusinessObjectFieldScope;
  /** 头表类索引（用于对象类型图标识别；缺省仅用对象自身字段）。 */
  classById?: ReadonlyMap<number, OntologyClass>;
}

const KIND_ICONS: Record<BusinessObjectKind, ComponentType> = {
  supplier: ShopOutlined,
  material: CodeSandboxOutlined,
  order: ProfileOutlined,
  receipt: InboxOutlined,
  unknown: AppstoreOutlined,
};

function stopActionEvent(event: MouseEvent | KeyboardEvent): void {
  event.stopPropagation();
}

export default function BusinessObjectCardGrid({
  rows,
  nameByCode,
  canMaintain,
  onEdit,
  onDelete,
  onOpenDetail,
  detailSearch = "",
  fieldScope = "technical",
  classById,
}: BusinessObjectCardGridProps): JSX.Element {
  const { t } = useTranslation();
  const showTechnical = isTechnicalFieldVisible(fieldScope);

  return (
    <div className={styles.grid} data-testid="ont01-card-grid">
      {rows.map((row) => {
        const attachedCodes = row.attachedDomainIds ?? [];
        const openDetail = () => onOpenDetail(row);
        const primaryDomain = row.primaryDomainId
          ? explainDomain(row.primaryDomainId, nameByCode, t)
          : { label: t("nav05.objectCard.pending"), raw: "" };
        const cardMeta = readBusinessObjectCardMeta(row);
        const departmentLabel = cardMeta.department ?? t("nav05.objectCard.pending");
        const userLabel = cardMeta.user ?? t("nav05.objectCard.pending");
        const statusLabel = formatBusinessObjectStatus(cardMeta.status, t);
        const statusTitle = cardMeta.releaseVersion
          ? `${t("nav05.objectCard.status")}：${statusLabel} · ${cardMeta.releaseVersion}`
          : `${t("nav05.objectCard.status")}：${statusLabel}`;
        const displayName = row.name?.trim() || t("nav05.objectCard.nameFallback");
        const descriptionText =
          row.description || t("businessObject.card.noDescription");
        const attachedDomains = attachedCodes.map((code) => ({
          code,
          ...explainDomain(code, nameByCode, t),
        }));
        const attachedFullText = attachedDomains
          .map((item) =>
            item.raw && item.raw !== item.label
              ? `${item.label}（${item.raw}）`
              : item.label,
          )
          .join("、");
        const titleTooltip = showTechnical
          ? `${displayName} · ${row.code}`
          : displayName;
        const primaryDomainTitle =
          showTechnical &&
          primaryDomain.raw &&
          primaryDomain.raw !== primaryDomain.label
            ? `${primaryDomain.label}（${primaryDomain.raw}）`
            : primaryDomain.label;
        const linkedClass =
          row.headerClassId != null && classById
            ? classById.get(row.headerClassId)
            : undefined;
        const kind = resolveBusinessObjectKind({
          code: row.code,
          name: row.name,
          graphLabel: row.graphLabel,
          className: linkedClass?.className,
          classAlias: linkedClass?.classAlias,
        });
        const KindIcon = KIND_ICONS[kind];

        return (
          <CardSurface
            key={row.code}
            className={styles.card}
            data-testid={`ont01-card-item-${row.code}`}
            role="link"
            tabIndex={0}
            aria-label={t("businessObject.card.openDetail", {
              code: showTechnical ? row.code : displayName,
            })}
            onClick={openDetail}
            onKeyDown={(event: KeyboardEvent<HTMLElement>) => {
              // 只响应卡片自身焦点；按钮/链接等子控件自行处理
              if (event.target !== event.currentTarget) return;
              if (event.key === "Enter") {
                event.preventDefault();
                openDetail();
              }
            }}
          >
            <div className={styles.header}>
              <span
                className={styles.icon}
                data-testid={`ont01-card-icon-${row.code}`}
                data-kind={kind}
                aria-hidden="true"
              >
                <KindIcon />
              </span>
              <div className={styles.titleRow}>
                <Tooltip
                  title={
                    showTechnical ? (
                      <span>
                        {displayName}
                        <br />
                        {row.code}
                      </span>
                    ) : (
                      displayName
                    )
                  }
                >
                  <a
                    href={`/business-objects/${encodeURIComponent(row.code)}${detailSearch}`}
                    className={styles.name}
                    data-testid={`ont01-link-${row.code}`}
                    data-ont01-code={row.code}
                    title={titleTooltip}
                    onClick={(event) => {
                      // ⌘/Ctrl 点击 = 新标签页打开：交给浏览器默认行为
                      if (event.metaKey || event.ctrlKey || event.shiftKey) return;
                      event.preventDefault();
                      event.stopPropagation();
                      openDetail();
                    }}
                  >
                    <span className={styles.nameText}>{displayName}</span>
                    {showTechnical ? (
                      <span className={styles.code}>{row.code}</span>
                    ) : null}
                  </a>
                </Tooltip>
              </div>
              {canMaintain ? (
                <div
                  className={styles.actions}
                  onClick={stopActionEvent}
                  onKeyDown={stopActionEvent}
                >
                  <Tooltip title={t("businessObject.actionHint.edit")}>
                    <Button
                      type="text"
                      size="small"
                      icon={<EditOutlined />}
                      aria-label={t("businessObject.card.editAction")}
                      data-testid={`ont01-card-edit-${row.code}`}
                      onClick={(event) => {
                        event.stopPropagation();
                        onEdit(row);
                      }}
                    />
                  </Tooltip>
                  <Popconfirm
                    title={t("businessObject.modal.confirmDelete", { code: row.code })}
                    description={t("businessObject.modal.deleteConfirmHint")}
                    onConfirm={() => onDelete(row.code)}
                  >
                    <Tooltip title={t("businessObject.actionHint.delete")}>
                      <Button
                        type="text"
                        size="small"
                        danger
                        icon={<DeleteOutlined />}
                        aria-label={t("businessObject.card.deleteAction")}
                        data-testid={`ont01-card-delete-${row.code}`}
                        onClick={(event) => event.stopPropagation()}
                      />
                    </Tooltip>
                  </Popconfirm>
                </div>
              ) : null}
            </div>

            <div className={styles.domainRow}>
              <span
                className={styles.domain}
                data-testid={`ont01-card-domain-${row.code}`}
                title={primaryDomainTitle}
              >
                {primaryDomain.label}
                {showTechnical &&
                primaryDomain.raw &&
                primaryDomain.raw !== primaryDomain.label ? (
                  <span className={styles.domainCode}>{primaryDomain.raw}</span>
                ) : null}
              </span>
            </div>

            <div
              className={styles.statusRow}
              data-testid={`ont01-card-status-${row.code}`}
              title={statusTitle}
            >
              <Tag color={businessObjectStatusColor(cardMeta.status)}>
                {statusLabel}
              </Tag>
            </div>

            <div
              className={styles.responsibility}
              data-testid={`ont01-card-responsibility-${row.code}`}
            >
              <div
                className={styles.responsibilityRow}
                data-testid={`ont01-card-department-${row.code}`}
                title={`${t("nav05.objectCard.responsibleDepartment")}：${departmentLabel}`}
              >
                <span className={styles.responsibilityLabel}>
                  {t("nav05.objectCard.responsibleDepartment")}：
                </span>
                <span className={styles.responsibilityValue}>{departmentLabel}</span>
              </div>
              <div
                className={styles.responsibilityRow}
                data-testid={`ont01-card-user-${row.code}`}
                title={`${t("nav05.objectCard.responsibility")}：${userLabel}`}
              >
                <span className={styles.responsibilityLabel}>
                  {t("nav05.objectCard.responsibility")}：
                </span>
                <span className={styles.responsibilityValue}>{userLabel}</span>
              </div>
            </div>

            <Tooltip title={descriptionText}>
              <div
                className={styles.description}
                data-testid={`ont01-card-description-${row.code}`}
                tabIndex={0}
                title={descriptionText}
              >
                {descriptionText}
              </div>
            </Tooltip>

            <Tooltip
              title={attachedFullText || t("nav05.objectCard.attachedDomains")}
            >
              <div
                className={styles.tags}
                data-testid={`ont01-card-attached-${row.code}`}
                tabIndex={attachedCodes.length > 0 ? 0 : undefined}
              >
                {row.headerClassId == null ? (
                  <Tag color="warning">{t("businessObject.card.pendingBinding")}</Tag>
                ) : null}
                {row.graphLabel ? (
                  <Tooltip title={t("businessObject.colHint.graphLabel")}>
                    <Tag>
                      <span className={styles.tagHint}>
                        {t("businessObject.identifiers.graphLabel")}
                      </span>
                      {` ${row.graphLabel}`}
                    </Tag>
                  </Tooltip>
                ) : null}
                {attachedDomains.map((explained) => (
                  <Tag key={explained.code} color="blue">
                    {explained.label}
                    {showTechnical &&
                    explained.raw &&
                    explained.raw !== explained.label ? (
                      <span className={styles.tagHint}>{` ${explained.raw}`}</span>
                    ) : null}
                  </Tag>
                ))}
              </div>
            </Tooltip>
          </CardSurface>
        );
      })}
    </div>
  );
}
