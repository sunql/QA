/**
 * NAV-05 · 数据中心视角切换器（局部组件，可独立挂载）。
 *
 * - 单视角（仅业务 / 仅技术 / 无权）**不渲染**切换器；
 * - 双视角可切换；切换前若 `isDirty()` 为真，先弹确认，取消则留在当前视角；
 * - 文案走 i18n（nav05.perspective.*）。
 *
 * DEV-07：七中心壳内视角切换入口唯一在二级栏导航（UI-V04 §3.3/§5），
 * 页内切换器此时让位（不渲染），但把脏表单守卫登记到视角上下文，
 * 由导航切换器在切换前弹同样的「未保存确认」⇒ 不丢未保存保护。
 */
import { useEffect, useRef, useState } from "react";
import { Modal, Segmented } from "antd";
import { useTranslation } from "../../i18n";
import type { DataPerspective } from "./dataPerspective";
import { useDataPerspective } from "./DataPerspectiveContext";
import { useShellProvidesPerspectiveSwitch } from "./useShellPerspectiveSwitch";

export interface PerspectiveSwitcherProps {
  /** 脏表单守卫：返回 true 时切换前弹出确认。 */
  isDirty?: () => boolean;
}

export default function PerspectiveSwitcher({
  isDirty,
}: PerspectiveSwitcherProps): JSX.Element | null {
  const { t } = useTranslation();
  const { availablePerspectives, perspective, switchTo, registerDirtyChecker } =
    useDataPerspective();
  const [pendingTarget, setPendingTarget] = useState<DataPerspective | null>(
    null,
  );
  const isDirtyRef = useRef<(() => boolean) | undefined>(isDirty);
  const isShellProvided = useShellProvidesPerspectiveSwitch();

  useEffect(() => {
    isDirtyRef.current = isDirty;
  }, [isDirty]);

  // 让位给二级栏导航时：把脏表单守卫委托给导航切换器（切换前仍弹确认）。
  useEffect(() => {
    if (!isShellProvided) return undefined;
    return registerDirtyChecker(() => isDirtyRef.current?.() ?? false);
  }, [isShellProvided, registerDirtyChecker]);

  if (availablePerspectives.length <= 1) return null;
  if (isShellProvided) return null;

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
