/** 流程待办卡：最多若干条明细 + 截止标签。
 *
 * 降级语义（不可混同）：
 * - `available === false`（用户未实名 / 查询异常）⇒ 「需使用正式账号查看待办」
 * - `available === true` 且 `items` 为空 ⇒ 「暂无待办」
 */
import { Card } from "antd";

import { useTranslation } from "../../i18n";
import styles from "../../pages/HomeDashboardPage.module.css";
import type { HomeApprovals } from "../../types/home";
import { formatDueLabel, renderHomeText } from "./homeFormat";

interface HomeApprovalsCardProps {
  approvals: HomeApprovals;
}

export default function HomeApprovalsCard({
  approvals,
}: HomeApprovalsCardProps): JSX.Element {
  const { t } = useTranslation();

  const showEmpty = approvals.available && approvals.items.length === 0;
  const showUnavailable = !approvals.available;

  return (
    <div data-testid="home-approvals-card">
      <Card size="small" title={t("home.sections.approvals")}>
        {showUnavailable && (
          <p className={styles.emptyText}>{t("home.approvals.unavailable")}</p>
        )}
        {showEmpty && (
          <p className={styles.emptyText}>{t("home.approvals.empty")}</p>
        )}
        {approvals.available && approvals.items.length > 0 && (
          <>
            <ul className={styles.approvalList}>
              {approvals.items.map((item) => (
                <li key={item.id} className={styles.approvalItem}>
                  <a className={styles.approvalTitle} href={item.linkUrl}>
                    {item.title}
                  </a>
                  <span className={styles.approvalDue}>
                    {renderHomeText(formatDueLabel(item.dueAt), t)}
                  </span>
                </li>
              ))}
            </ul>
            {approvals.total > approvals.items.length && (
              <p className={styles.emptyText}>
                {t("common.totalItems", { total: approvals.total })}
              </p>
            )}
          </>
        )}
      </Card>
    </div>
  );
}
