/** 业务对象卡片视图（ONT-01 双视图的「卡片」一侧，UI-03 V31 原型对齐）。
 *
 * 信息层级（与原型一致）：
 * - 名称前：统一线性对象图标；
 * - 名称（长名称/编码省略，可聚焦 tooltip 查看完整值）；
 * - 下面依次：业务域 → 真实状态（中文标签）→ 责任信息（有值一行，无值待维护）；
 * - 次要信息：描述（两行省略 + 可聚焦 tooltip）、图标签、关联域（可聚焦 tooltip）；
 * - 右上角：hover / 聚焦显形的「编辑 / 删除」操作（触屏常显）。
 *
 * 可达性：整卡可点进详情 ⇒ role="link" + tabIndex + Enter；操作区阻止冒泡
 * （点击与键盘）避免同时触发卡片跳转。
 *
 * ⚠️ 不得把 `enabled` 直接解释为已发布：状态只取真实 status/publishStatus 字段，
 *    缺失显示「待维护」（见 businessObjectCardMeta.ts）。
 */

import { AppstoreOutlined, DeleteOutlined, EditOutlined } from "@ant-design/icons";
import { Button, Popconfirm, Tag, Tooltip } from "antd";
import type { KeyboardEvent, MouseEvent } from "react";
import { useTranslation } from "../../i18n";
import type { BusinessObject } from "../../types/businessObject";
import CardSurface from "../../components/common/CardSurface";
import { explainDomain } from "./businessObjectLabels";
import {
  businessObjectStatusColor,
  formatBusinessObjectStatus,
  readBusinessObjectCardMeta,
} from "./businessObjectCardMeta";
import styles from "./BusinessObjectCardGrid.module.css";

interface BusinessObjectCardGridProps {
  rows: BusinessObject[];
  /** 数据域 code → 中文名（卡片里「中文名 + 原始 code」并排）。 */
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
}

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
}: BusinessObjectCardGridProps): JSX.Element {
  const { t } = useTranslation();

  return (
    <div className={styles.grid} data-testid="ont01-card-grid">
      {rows.map((row) => {
        const attachedCodes = row.attachedDomainIds ?? [];
        const openDetail = () => onOpenDetail(row);
        const primaryDomain = row.primaryDomainId
          ? explainDomain(row.primaryDomainId, nameByCode, t)
          : { label: t("nav05.objectCard.pending"), raw: "" };
        const cardMeta = readBusinessObjectCardMeta(row);
        const responsibility =
          cardMeta.responsibility ?? t("nav05.objectCard.pending");
        const statusLabel = formatBusinessObjectStatus(cardMeta.status, t);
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
        const titleTooltip = `${displayName} · ${row.code}`;
        const primaryDomainTitle =
          primaryDomain.raw && primaryDomain.raw !== primaryDomain.label
            ? `${primaryDomain.label}（${primaryDomain.raw}）`
            : primaryDomain.label;

        return (
          <CardSurface
            key={row.code}
            className={styles.card}
            data-testid={`ont01-card-item-${row.code}`}
            role="link"
            tabIndex={0}
            aria-label={t("businessObject.card.openDetail", { code: row.code })}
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
                aria-hidden="true"
              >
                <AppstoreOutlined />
              </span>
              <div className={styles.titleRow}>
                <Tooltip
                  title={
                    <span>
                      {displayName}
                      <br />
                      {row.code}
                    </span>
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
                    <span className={styles.code}>{row.code}</span>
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
                {primaryDomain.raw && primaryDomain.raw !== primaryDomain.label ? (
                  <span className={styles.domainCode}>{primaryDomain.raw}</span>
                ) : null}
              </span>
            </div>

            <div
              className={styles.statusRow}
              data-testid={`ont01-card-status-${row.code}`}
              title={`${t("nav05.objectCard.status")}：${statusLabel}`}
            >
              <Tag color={businessObjectStatusColor(cardMeta.status)}>
                {statusLabel}
              </Tag>
            </div>

            <div
              className={styles.responsibility}
              data-testid={`ont01-card-responsibility-${row.code}`}
              title={`${t("nav05.objectCard.responsibility")}：${responsibility}`}
            >
              <span className={styles.responsibilityLabel}>
                {t("nav05.objectCard.responsibility")}：
              </span>
              <span className={styles.responsibilityValue}>{responsibility}</span>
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
                    {explained.raw && explained.raw !== explained.label ? (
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
