/**
 * NAV-05 · 数据中心视角切换器（局部组件，可独立挂载）。
 *
 * - 单视角（仅业务 / 仅技术 / 无权）**不渲染**切换器；
 * - 双视角可切换；切换前若 `isDirty()` 为真，先弹确认，取消则留在当前视角；
 * - 文案走 i18n（nav05.perspective.*）。
 */
import { useState } from "react";
import { Modal, Segmented } from "antd";
import { useTranslation } from "../../i18n";
import type { DataPerspective } from "./dataPerspective";
import { useDataPerspective } from "./DataPerspectiveContext";

export interface PerspectiveSwitcherProps {
  /** 脏表单守卫：返回 true 时切换前弹出确认。 */
  isDirty?: () => boolean;
}

export default function PerspectiveSwitcher({
  isDirty,
}: PerspectiveSwitcherProps): JSX.Element | null {
  const { t } = useTranslation();
  const { availablePerspectives, perspective, switchTo } = useDataPerspective();
  const [pendingTarget, setPendingTarget] = useState<DataPerspective | null>(null);

  if (availablePerspectives.length <= 1) return null;

  const options = availablePerspectives.map((item) => ({
    value: item,
    label:
      item === "business"
        ? t("nav05.perspective.business")
        : t("nav05.perspective.technical"),
  }));

  const requestSwitch = (target: DataPerspective) => {
    if (target === perspective) return;
    if (isDirty?.()) {
      setPendingTarget(target);
      return;
    }
    switchTo(target);
  };

  const confirmSwitch = () => {
    const target = pendingTarget;
    setPendingTarget(null);
    if (target) switchTo(target);
  };

  return (
    <>
      <span data-testid="nav05-perspective-switcher">
        <Segmented
          aria-label={t("nav05.perspective.switcherLabel")}
          value={perspective ?? availablePerspectives[0]}
          options={options}
          onChange={(value) => requestSwitch(value as DataPerspective)}
        />
      </span>
      <Modal
        open={pendingTarget !== null}
        title={t("nav05.perspective.dirtyTitle")}
        okText={t("nav05.perspective.dirtyOk")}
        cancelText={t("nav05.perspective.dirtyCancel")}
        onOk={confirmSwitch}
        onCancel={() => setPendingTarget(null)}
        destroyOnHidden
      >
        {t("nav05.perspective.dirtyContent")}
      </Modal>
    </>
  );
}
