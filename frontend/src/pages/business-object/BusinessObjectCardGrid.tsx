/** 业务对象卡片视图（ONT-01 双视图的「卡片」一侧）。
 *
 * 设计口径（与列表视图**同一份数据、同一套过滤**，只换呈现）：
 * - 顶部：主色条（装饰）+ 主数据域（中文名 + 原始 code）；
 * - 主体：名称 + code（code 为链接，语义与列表视图一致 ⇒ 可进详情页）；
 * - 描述：两行省略（CSS `-webkit-line-clamp`），缺失时给占位文案；
 * - 底部标签行：未绑本体类 ⇒ 「待完善」；图标签（本体类名）；附域；
 * - 右上角：hover 才出现的「编辑 / 删除」图标按钮（与列表视图操作列同能力）。
 *
 * 可达性：整卡可点进详情 ⇒ 卡片本身必须可聚焦（role/tabIndex/aria-label）+ Enter 键可达；
 * 触屏没有 hover 态 ⇒ 操作区在 `@media (hover: none)` 下常显（见 CSS module）。
 *
 * 抽成独立文件的原因：页面文件已 600+ 行，卡片渲染 + 样式单列一处更易维护。
 */

import { DeleteOutlined, EditOutlined } from "@ant-design/icons";
import { Button, Card, Popconfirm, Space, Tag, Tooltip, Typography } from "antd";
import type { KeyboardEvent } from "react";
import { useTranslation } from "../../i18n";
import type { BusinessObject } from "../../types/businessObject";
import { explainDomain } from "./businessObjectLabels";
import styles from "./BusinessObjectCardGrid.module.css";

const { Text } = Typography;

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
}

export default function BusinessObjectCardGrid({
  rows,
  nameByCode,
  canMaintain,
  onEdit,
  onDelete,
  onOpenDetail,
}: BusinessObjectCardGridProps): JSX.Element {
  const { t } = useTranslation();

  return (
    <div className={styles.grid} data-testid="ont01-card-grid">
      {rows.map((row) => {
        const attachedDomains = row.attachedDomainIds ?? [];
        const openDetail = () => onOpenDetail(row);
        const primaryDomain = explainDomain(
          row.primaryDomainId ?? "",
          nameByCode,
          t,
        );
        return (
          <Card
            key={row.code}
            size="small"
            hoverable
            className={styles.card}
            data-testid={`ont01-card-item-${row.code}`}
            role="link"
            tabIndex={0}
            aria-label={t("businessObject.card.openDetail", { code: row.code })}
            onClick={openDetail}
            onKeyDown={(event: KeyboardEvent<HTMLElement>) => {
              if (event.key === "Enter") {
                event.preventDefault();
                openDetail();
              }
            }}
          >
            <div className={styles.header}>
              <span className={styles.domainBar} aria-hidden="true" />
              <Space direction="vertical" size={0}>
                <span className={styles.domain}>{primaryDomain.label}</span>
                {primaryDomain.raw && primaryDomain.raw !== primaryDomain.label ? (
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {primaryDomain.raw}
                  </Text>
                ) : null}
              </Space>
              {canMaintain ? (
                <div className={styles.actions}>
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

            <a
              href={`/business-objects/${encodeURIComponent(row.code)}`}
              className={styles.name}
              data-testid={`ont01-link-${row.code}`}
              data-ont01-code={row.code}
              onClick={(event) => {
                // ⌘/Ctrl 点击 = 新标签页打开：交给浏览器默认行为
                if (event.metaKey || event.ctrlKey || event.shiftKey) return;
                event.preventDefault();
                event.stopPropagation();
                openDetail();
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
              {row.graphLabel ? (
                <Tooltip title={t("businessObject.colHint.graphLabel")}>
                  <Tag>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {t("businessObject.identifiers.graphLabel")}
                    </Text>
                    {` ${row.graphLabel}`}
                  </Tag>
                </Tooltip>
              ) : null}
              {attachedDomains.map((code) => {
                const explained = explainDomain(code, nameByCode, t);
                return (
                  <Tag key={code} color="blue">
                    {explained.label}
                    {explained.raw && explained.raw !== explained.label ? (
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {` ${explained.raw}`}
                      </Text>
                    ) : null}
                  </Tag>
                );
              })}
            </div>
          </Card>
        );
      })}
    </div>
  );
}
