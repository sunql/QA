/** 默认首页（工作台）—— 登录后的落地页（`/home`，`<Route index>` 指到这里）。
 *
 * 数据编排（≤200 行）：
 * - `overview` 一次拉齐问候 / 指标 / 待办 / 近期提问 / 本体资产 / 收藏；
 *   失败 ⇒ 整页错误态 + 重试（不白屏）。
 * - `copilot-cards` 独立请求、独立降级：该端点失败只影响该卡。
 * - 收藏 ⭐ 切换走 `PUT /home/favorites`（全量覆盖），成功后用返回码列表
 *   替换本地状态（不可变更新）；失败保留原状态并提示。
 * - 菜单项来自 `useMenuConfig`（与侧栏同一来源），展平为全部可见叶菜单。
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Button, Col, Row, message } from "antd";

import {
  fetchHomeCopilotCards,
  fetchHomeOverview,
} from "../api/home";
import HomeApprovalsCard from "../components/home/HomeApprovalsCard";
import HomeCopilotCards from "../components/home/HomeCopilotCards";
import HomeFavoritesCard from "../components/home/HomeFavoritesCard";
import HomeGreetingBar from "../components/home/HomeGreetingBar";
import HomeMetricsRow from "../components/home/HomeMetricsRow";
import HomeMyApplicationsCard from "../components/home/HomeMyApplicationsCard";
import HomeOntologyAssetsCard from "../components/home/HomeOntologyAssetsCard";
import HomeRecentQuestionsCard from "../components/home/HomeRecentQuestionsCard";
import { useHomeFavorites } from "../hooks/useHomeFavorites";
import { useMenuConfig } from "../hooks/useMenuConfig";
import { useTranslation } from "../i18n";
import { flattenMenuItems } from "../navigation/navigationAdapter";
import type { HomeCopilotCard, HomeOverview } from "../types/home";
import styles from "./HomeDashboardPage.module.css";

function toErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export default function HomeDashboardPage(): JSX.Element {
  const { t } = useTranslation();
  const menu = useMenuConfig();
  const menuItems = useMemo(
    () => flattenMenuItems(menu.sections),
    [menu.sections],
  );

  const [overview, setOverview] = useState<HomeOverview | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  // 收藏与侧栏 ☆ 共用同一 store：overview 的首份快照作为初始值注入，
  // 任一处的切换都会同步两处（T9）。
  const {
    codes: favoriteCodes,
    loaded: favoritesLoaded,
    setCodes: setFavoriteCodes,
    toggle: toggleFavorite,
  } = useHomeFavorites();
  const [cards, setCards] = useState<HomeCopilotCard[]>([]);
  const [cardsLoading, setCardsLoading] = useState(true);
  const [cardsError, setCardsError] = useState<string | null>(null);

  const loadOverview = useCallback(async (): Promise<void> => {
    try {
      const result = await fetchHomeOverview();
      setOverview(result);
      setLoadError(null);
    } catch (error) {
      setLoadError(toErrorMessage(error));
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  // overview 是首页收藏的权威首份快照（与 GET /home/favorites 同口径）：
  // 成功后尝试注入共享 store。store 的 setCodes **只接受首份快照**——若已有本地
  // 状态（ensureLoaded 已完成 / 用户刚切换过 / 正在拉取），这次注入会被忽略，
  // 不会用 overview 的旧快照覆盖用户的本地操作（2026-12-08 终审 IMPORTANT-4）。
  useEffect(() => {
    if (overview) setFavoriteCodes(overview.favorites);
  }, [overview, setFavoriteCodes]);

  useEffect(() => {
    let cancelled = false;
    setCardsLoading(true);

    fetchHomeCopilotCards()
      .then((result) => {
        if (cancelled) return;
        setCards(result.cards);
        setCardsError(null);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setCardsError(toErrorMessage(error));
      })
      .finally(() => {
        if (!cancelled) setCardsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const handleToggleFavorite = useCallback(
    async (code: string): Promise<void> => {
      try {
        await toggleFavorite(code);
      } catch (error) {
        message.error(
          `${t("home.favorites.saveError")} ${toErrorMessage(error)}`,
        );
      }
    },
    [toggleFavorite, t],
  );

  if (loadError) {
    return (
      <div className={styles.errorBox} data-testid="home-load-error">
        <p>{t("home.loadError")}</p>
        <Button onClick={() => void loadOverview()}>{t("common.retry")}</Button>
      </div>
    );
  }

  if (!overview) {
    return (
      <div className={styles.loadingBox} data-testid="home-loading">
        {t("home.loading")}
      </div>
    );
  }

  return (
    <div className={styles.page}>
      <HomeGreetingBar greeting={overview.greeting} />
      <HomeMetricsRow
        metrics={overview.metrics}
        approvalsAvailable={overview.approvals.available}
      />
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <HomeFavoritesCard
            codes={favoritesLoaded ? favoriteCodes : overview.favorites}
            menuItems={menuItems}
            onToggle={(code) => void handleToggleFavorite(code)}
          />
        </Col>
        <Col xs={24} lg={12}>
          <HomeApprovalsCard approvals={overview.approvals} />
        </Col>
        <Col xs={24} lg={12}>
          <HomeRecentQuestionsCard items={overview.recentQuestions} />
        </Col>
        <Col xs={24} lg={12}>
          <HomeMyApplicationsCard />
        </Col>
        <Col xs={24} lg={12}>
          <HomeCopilotCards
            cards={cards}
            loading={cardsLoading}
            error={cardsError}
          />
        </Col>
      </Row>
      <HomeOntologyAssetsCard assets={overview.ontologyAssets} />
    </div>
  );
}
