/** 首页问候条：按当前小时选 morning / afternoon / evening 文案，
 * 右侧展示角色标签与后端下发的日期（避免前端时区与服务端日期不一致）。
 * UI-V13：在问候条右侧提供**可用问答入口**（`/chat`，通用问答）。
 */
import { CommentOutlined } from "@ant-design/icons";
import { Button, Tag } from "antd";
import { useNavigate } from "react-router-dom";

import { useTranslation } from "../../i18n";
import styles from "../../pages/HomeDashboardPage.module.css";
import type { HomeGreeting } from "../../types/home";

const MORNING_END_HOUR = 12;
const AFTERNOON_END_HOUR = 18;

type GreetingSlot = "morning" | "afternoon" | "evening";

interface HomeGreetingBarProps {
  greeting: HomeGreeting;
}

function resolveGreetingSlot(hour: number): GreetingSlot {
  if (hour < MORNING_END_HOUR) return "morning";
  if (hour < AFTERNOON_END_HOUR) return "afternoon";
  return "evening";
}

export default function HomeGreetingBar({
  greeting,
}: HomeGreetingBarProps): JSX.Element {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const slot = resolveGreetingSlot(new Date().getHours());

  return (
    <header className={styles.greetingBar} data-testid="home-greeting-bar">
      <h1 className={styles.greetingName}>
        {t(`home.greeting.${slot}`, { name: greeting.displayName })}
      </h1>
      <div className={styles.greetingActions}>
        <Button
          type="primary"
          icon={<CommentOutlined />}
          data-testid="home-qa-entry"
          onClick={() => navigate("/chat")}
        >
          {t("nav.centerShort.qa")}
        </Button>
        <div className={styles.greetingMeta}>
          {greeting.roleCodes.map((roleCode) => (
            <Tag key={roleCode}>{roleCode}</Tag>
          ))}
          <span>{t("home.greeting.dateLabel", { date: greeting.date })}</span>
        </div>
      </div>
    </header>
  );
}
