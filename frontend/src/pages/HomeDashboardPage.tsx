/**
 * 默认首页（工作台）—— 批 6 T7 空壳（T8 替换为完整页面）。
 * 路由 `/home`；`<Route index>` 已指到这里（登录后的落地页）。
 */
import { useTranslation } from "../i18n";

export default function HomeDashboardPage() {
  const { t } = useTranslation();
  return (
    <div>
      <h1>{t("menu.item.home")}</h1>
      <p>{t("home.skeleton.placeholder")}</p>
    </div>
  );
}
