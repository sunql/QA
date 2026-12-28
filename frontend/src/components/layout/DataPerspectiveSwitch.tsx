/** 数据中心视角切换（业务/技术）——内置兜底，可由 C 线插槽覆盖。
 *
 * 单视角中心不渲染（契约 §5.3 D4）；按钮使用 aria-pressed 表达当前视角。
 */
import { useTranslation } from "../../i18n";
import type { NavPerspective } from "../../types/menuConfig";
import type { DataPerspectiveSwitchProps } from "../../navigation/navigationSlots";
import styles from "./centers.module.css";

const PERSPECTIVE_LABEL_KEYS: Record<NavPerspective, string> = {
  business: "appLayout.perspectiveBusiness",
  technical: "appLayout.perspectiveTechnical",
};

export default function DataPerspectiveSwitch({
  perspective,
  availablePerspectives,
  onChange,
}: DataPerspectiveSwitchProps): JSX.Element | null {
  const { t } = useTranslation();
  if (availablePerspectives.length <= 1) return null;
  return (
    <div
      className={styles.perspectiveSwitch}
      role="group"
      aria-label={t("appLayout.perspectiveSwitchLabel")}
      data-testid="perspective-switch"
    >
      {availablePerspectives.map((item) => {
        const label = t(PERSPECTIVE_LABEL_KEYS[item]);
        return (
          <button
            key={item}
            type="button"
            className={styles.perspectiveButton}
            data-perspective={item}
            data-active={perspective === item}
            aria-pressed={perspective === item}
            title={label}
            onClick={() => onChange(item)}
          >
            {label}
          </button>
        );
      })}
    </div>
  );
}
