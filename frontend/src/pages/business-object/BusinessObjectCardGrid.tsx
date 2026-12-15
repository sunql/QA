/** 业务对象卡片视图（ONT-01 双视图的「卡片」一侧）。
 *
 * 设计口径（与列表视图**同一份数据、同一套过滤**，只换呈现）：
 * - 顶部：主域色带 + 主域 code；
 * - 主体：名称 + code（code 为链接，语义与列表视图一致 ⇒ 可进详情页）；
 * - 描述：两行省略（CSS `-webkit-line-clamp`），缺失时给占位文案；
 * - 底部标签行：未绑本体类 ⇒ 「待完善」；图标签；附域；
 * - 右上角：hover 才出现的「编辑 / 删除」图标按钮（与列表视图操作列同能力）。
 *
 * 抽成独立文件的原因：页面文件已 600+ 行，卡片渲染 + 样式单列一处更易维护。
 */

import { DeleteOutlined, EditOutlined } from "@ant-design/icons";
import { Button, Card, Popconfirm, Tag, Tooltip } from "antd";
import { useTranslation } from "react-i18next";
import type { BusinessObject } from "../../types/businessObject";
import styles from "./BusinessObjectCardGrid.module.css";

interface BusinessObjectCardGridProps {
  rows: BusinessObject[];
  /** 打开编辑弹窗（与列表视图的「编辑」共用同一处理函数） */
  onEdit: (row: BusinessObject) => void;
  /** 删除（code） */
  onDelete: (code: string) => void;
  /** 进入详情页 */
  onOpenDetail: (row: BusinessObject) => void;
}

export default function BusinessObjectCardGrid({
  rows,
  onEdit,
  onDelete,
  onOpenDetail,
}: BusinessObjectCardGridProps) {
  const { t } = useTranslation();

  return (
    <div className={styles.grid} data-testid="ont01-card-grid">
      {rows.map((row) => {
        const attachedDomains = row.attachedDomainIds ?? [];
        return (
          <Card
            key={row.code}
            size="small"
            hoverable
            className={styles.card}
            data-testid={`ont01-card-item-${row.code}`}
            onClick={() => onOpenDetail(row)}
          >
            <div className={styles.header}>
              <span className={styles.domainBar} aria-hidden="true" />
              <span className={styles.domain}>{row.primaryDomainId || "—"}</span>
              <div className={styles.actions}>
                <Tooltip title={t("common.edit")}>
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
                  onConfirm={() => onDelete(row.code)}
                >
                  <Tooltip title={t("common.delete")}>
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
            </div>

            <a
              href={`/business-objects/${encodeURIComponent(row.code)}`}
              className={styles.name}
              data-testid={`ont01-link-${row.code}`}
              data-ont01-code={row.code}
              onClick={(event) => {
                event.preventDefault();
                event.stopPropagation();
                onOpenDetail(row);
              }}
            >
              {row.name}
              <span className={styles.code}>{row.code}</span>
            </a>

            <div className={styles.description}>
              {row.description || t("businessObject.card.noDescription")}
            </div>

            <div className={styles.tags}>
              {row.headerClassId == null ? (
                <Tag color="warning">{t("businessObject.card.pendingBinding")}</Tag>
              ) : null}
              {row.graphLabel ? <Tag>{row.graphLabel}</Tag> : null}
              {attachedDomains.map((domain) => (
                <Tag key={domain} color="blue">
                  {domain}
                </Tag>
              ))}
            </div>
          </Card>
        );
      })}
    </div>
  );
}
