/** 数据中心视角切换（业务/技术）——内置兜底，可由 C 线插槽覆盖。
 *
 * 单视角中心不渲染（契约 §5.3 D4）；按钮使用 aria-pressed 表达当前视角。
 *
 * DEV-07：这是**唯一**的视角切换入口（七中心壳内页内切换器让位，UI-V04 §3.3/§5）。
 * 切换前先问页内登记的脏表单守卫（`hasUnsavedChanges`）⇒ 有未保存修改时弹确认，
 * 取消则留在当前视角，避免移除页内入口后丢失未保存保护。
 */
import { useState } from "react";
import { Modal } from "antd";
import { useTranslation } from "../../i18n";
import type { NavPerspective } from "../../types/menuConfig";
import type { DataPerspectiveSwitchProps } from "../../navigation/navigationSlots";
import { useDataPerspective } from "../../pages/data-perspective/DataPerspectiveContext";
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
  const { hasUnsavedChanges } = useDataPerspective();
  const [pendingTarget, setPendingTarget] = useState<NavPerspective | null>(
    null,
  );
  if (availablePerspectives.length <= 1) return null;

  const requestChange = (target: NavPerspective): void => {
    if (target === perspective) return;
    if (hasUnsavedChanges()) {
      setPendingTarget(target);
      return;
    }
    onChange(target);
  };

  const confirmChange = (): void => {
    const target = pendingTarget;
    setPendingTarget(null);
    if (target) onChange(target);
  };

  return (
    <>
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
              onClick={() => requestChange(item)}
            >
              {label}
            </button>
          );
        })}
      </div>
      <Modal
        open={pendingTarget !== null}
        title={t("nav05.perspective.dirtyTitle")}
        okText={t("nav05.perspective.dirtyOk")}
        cancelText={t("nav05.perspective.dirtyCancel")}
        onOk={confirmChange}
        onCancel={() => setPendingTarget(null)}
        destroyOnHidden
      >
        {t("nav05.perspective.dirtyContent")}
      </Modal>
    </>
  );
}
