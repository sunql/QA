/** 近期提问卡：Copilot / chat 两源合并（后端已按提问时间倒序），
 * 每条带来源标签（CHAT / COPILOT）并链接回对应会话。
 */
import { Card, Tag } from "antd";

import { useTranslation } from "../../i18n";
import styles from "../../pages/HomeDashboardPage.module.css";
import type { HomeRecentQuestion } from "../../types/home";
import { formatRelativeTime, renderHomeText } from "./homeFormat";

const SOURCE_LABEL_KEYS: Readonly<Record<string, string>> = {
  CHAT: "home.recent.source.chat",
  COPILOT: "home.recent.source.copilot",
};

interface HomeRecentQuestionsCardProps {
  items: HomeRecentQuestion[];
}

export default function HomeRecentQuestionsCard({
  items,
}: HomeRecentQuestionsCardProps): JSX.Element {
  const { t } = useTranslation();

  const sourceLabel = (source: string): string => {
    const key = SOURCE_LABEL_KEYS[source];
    return key ? t(key) : source;
  };

  return (
    <div data-testid="home-recent-questions-card">
      <Card size="small" title={t("home.sections.recentQuestions")}>
        {items.length === 0 ? (
          <p className={styles.emptyText}>{t("home.recent.empty")}</p>
        ) : (
          <ul className={styles.recentList}>
            {items.map((item, index) => (
              <li
                key={`${item.source}-${item.askedAt}-${index}`}
                className={styles.recentItem}
              >
                <a className={styles.recentQuestion} href={item.linkUrl}>
                  {item.question}
                </a>
                <div className={styles.recentMeta}>
                  <Tag>{sourceLabel(item.source)}</Tag>
                  <span>{renderHomeText(formatRelativeTime(item.askedAt), t)}</span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
