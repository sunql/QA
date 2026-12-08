/** 常用智能体卡（当前为「到货跟踪」）。
 *
 * 独立降级：`loading` ⇒ 骨架屏；`error` ⇒ 整卡「数据源不可用」；
 * 单卡 `error` ⇒ 只降级该卡；`scope === "NONE"` ⇒ 引导文案，不渲染空表；
 * `scope === "ALL"` ⇒ 数据 + 「全部数据」标签；`scope === "MY_CHASE_DRAFTS"` ⇒ 数据 +
 * 「我的催货单范围」标签（两种范围都显式标注，避免用户误读合计口径）。
 *
 * 到货率 `arrivalRate` 已是百分数（82.5 = 82.5%）⇒ 直接交给 formatPercent，
 * 不得再 ×100。
 */
import type { ReactNode } from "react";
import { Card, Empty, Skeleton, Table, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";

import { useTranslation } from "../../i18n";
import styles from "../../pages/HomeDashboardPage.module.css";
import type { HomeCopilotCard, HomeCopilotSupplier } from "../../types/home";
import { formatCount, formatPercent } from "./homeFormat";

const SCOPE_ALL = "ALL";
const SCOPE_MY_CHASE_DRAFTS = "MY_CHASE_DRAFTS";
const SCOPE_NONE = "NONE";

interface HomeCopilotCardsProps {
  cards: HomeCopilotCard[];
  loading: boolean;
  error: string | null;
}

interface CardShellProps {
  children: ReactNode;
  testId?: string;
}

function CardShell({ children, testId }: CardShellProps): JSX.Element {
  return (
    <div data-testid={testId} className={styles.copilotCard}>
      <Card size="small">{children}</Card>
    </div>
  );
}

export default function HomeCopilotCards({
  cards,
  loading,
  error,
}: HomeCopilotCardsProps): JSX.Element {
  const { t } = useTranslation();

  const columns: ColumnsType<HomeCopilotSupplier> = [
    {
      title: t("home.copilot.columns.supplier"),
      key: "supplier",
      render: (_value: unknown, record) =>
        record.supplierName ?? record.supplierCode,
    },
    {
      title: t("home.copilot.columns.arrivalRate"),
      key: "arrivalRate",
      align: "right",
      render: (_value: unknown, record) => formatPercent(record.arrivalRate),
    },
    {
      title: t("home.copilot.columns.overdueCount"),
      key: "overdueCount",
      align: "right",
      render: (_value: unknown, record) => formatCount(record.overdueCount),
    },
  ];

  if (loading) {
    return (
      <CardShell testId="home-copilot-cards">
        <Skeleton active />
      </CardShell>
    );
  }

  if (error) {
    return (
      <CardShell testId="home-copilot-cards">
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={t("home.copilot.unavailable")}
        />
      </CardShell>
    );
  }

  if (cards.length === 0) {
    return (
      <CardShell testId="home-copilot-cards">
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={t("home.copilot.none")}
        />
      </CardShell>
    );
  }

  return (
    <div data-testid="home-copilot-cards">
      {cards.map((card) => (
        <div key={`${card.type}-${card.title}`} className={styles.copilotCard}>
          <Card
            size="small"
            title={
              <span className={styles.ontologyHeader}>
                <span>{card.title}</span>
                {(card.scope === SCOPE_ALL ||
                  card.scope === SCOPE_MY_CHASE_DRAFTS) && (
                  <Tag color="blue">
                    {card.scopeLabel || t("home.copilot.scopeTag")}
                  </Tag>
                )}
              </span>
            }
          >
            {card.error ? (
              <span data-testid="home-copilot-unavailable">
                {t("home.copilot.unavailable")}
              </span>
            ) : card.scope === SCOPE_NONE ? (
              <p
                className={styles.emptyText}
                data-testid="home-copilot-guidance"
              >
                {t("home.copilot.noChaseDrafts")}
              </p>
            ) : card.summary.length === 0 ? (
              <p className={styles.emptyText} data-testid="home-copilot-guidance">
                {t("home.copilot.none")}
              </p>
            ) : (
              <Table<HomeCopilotSupplier>
                size="small"
                pagination={false}
                rowKey="supplierCode"
                columns={columns}
                dataSource={card.summary}
                summary={() => (
                  <Table.Summary.Row>
                    <Table.Summary.Cell index={0}>
                      {t("home.copilot.totalRow")}
                    </Table.Summary.Cell>
                    <Table.Summary.Cell index={1} align="right">
                      {formatPercent(card.total.arrivalRate)}
                    </Table.Summary.Cell>
                    <Table.Summary.Cell index={2} align="right">
                      {formatCount(card.total.overdueCount)}
                    </Table.Summary.Cell>
                  </Table.Summary.Row>
                )}
              />
            )}
            {card.asOf && (
              <p className={styles.ontologyNote}>
                {t("home.copilot.asOf", { date: card.asOf })}
              </p>
            )}
          </Card>
        </div>
      ))}
    </div>
  );
}
