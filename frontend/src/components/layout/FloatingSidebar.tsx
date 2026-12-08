/** 悬浮双层侧边栏：72px 图标轨 + 240px 二级面板（或浮层）。
 *
 * - 展开态：面板停靠，宽度 312px；
 * - 图标轨态：宽度固定 72px，点击/悬停时浮层**覆盖工作区**而不改变宽度；
 * - 分组展开状态只在本次页面生命周期内有效（mount 重置为默认集合）。
 */
import { useEffect, useRef, useState } from "react";

import { useTranslation } from "../../i18n";
import type { ResponsiveMode } from "../../hooks/useResponsiveLayout";
import {
  resolveInitialExpandedSections,
} from "../../navigation/navigationAdapter";
import { useAuthStore } from "../../stores/authStore";
import type { MenuItem, MenuSection } from "../../types/menuConfig";
import ModuleRail from "./ModuleRail";
import SecondaryNav from "./SecondaryNav";
import UserDock from "./UserDock";
import styles from "./layout.module.css";

const HOVER_CLOSE_DELAY_MS = 150;

interface FloatingSidebarProps {
  mode: Exclude<ResponsiveMode, "drawer">;
  canHoverExpand: boolean;
  sections: MenuSection[];
  loading: boolean;
  error: string | null;
  activeSection: MenuSection | null;
  activeItem: MenuItem | null;
  favoriteCodes?: readonly string[];
  onToggleFavorite?: (code: string) => void;
  onRetry: () => void;
  onNavigate: (path: string) => void;
}

export default function FloatingSidebar({
  mode,
  canHoverExpand,
  sections,
  loading,
  error,
  activeSection,
  activeItem,
  favoriteCodes,
  onToggleFavorite,
  onRetry,
  onNavigate,
}: FloatingSidebarProps) {
  const { t } = useTranslation();
  const activeSectionCode = activeSection?.code ?? null;
  const activeItemCode = activeItem?.code ?? null;

  const [expandedCodes, setExpandedCodes] = useState<string[]>([]);
  const [panelOpen, setPanelOpen] = useState(false);
  const initializedRef = useRef(false);
  // 换人信号：AppLayout 不会因换人重挂，必须在这里清掉上一位用户手动展开的分组。
  const userId = useAuthStore((state) => state.user?.id ?? null);
  const closeTimerRef = useRef<number | null>(null);
  const shouldFocusRef = useRef(false);
  const lastTriggerRef = useRef<HTMLElement | null>(null);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const flyoutRef = useRef<HTMLDivElement | null>(null);

  // 换人 ⇒ 丢弃上一位用户的手动展开集合，让下面的初始化逻辑重新跑一遍。
  // （声明在初始化 effect 之前：同一 commit 内先重置，再按默认集合初始化。）
  useEffect(() => {
    initializedRef.current = false;
    setExpandedCodes([]);
  }, [userId]);

  // mount / 换人后的菜单首次到达时初始化默认展开集合；之后路由切换追加当前模块。
  useEffect(() => {
    if (sections.length === 0) return;
    if (!initializedRef.current) {
      initializedRef.current = true;
      setExpandedCodes(resolveInitialExpandedSections(sections, activeSectionCode));
      return;
    }
    if (
      activeSectionCode !== null &&
      sections.some((section) => section.code === activeSectionCode)
    ) {
      setExpandedCodes((previous) =>
        previous.includes(activeSectionCode)
          ? previous
          : [...previous, activeSectionCode],
      );
    }
  }, [sections, activeSectionCode, userId]);

  useEffect(() => {
    if (mode === "expanded") setPanelOpen(false);
  }, [mode]);

  useEffect(
    () => () => {
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
      }
    },
    [],
  );

  useEffect(() => {
    if (!panelOpen) return;

    const handleKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== "Escape") return;
      setPanelOpen(false);
      lastTriggerRef.current?.focus();
    };
    const handlePointerDown = (event: MouseEvent): void => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setPanelOpen(false);
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    document.addEventListener("mousedown", handlePointerDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("mousedown", handlePointerDown);
    };
  }, [panelOpen]);

  useEffect(() => {
    if (panelOpen && shouldFocusRef.current) {
      shouldFocusRef.current = false;
      flyoutRef.current?.focus();
    }
  }, [panelOpen]);

  const clearCloseTimer = (): void => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
  };

  const openPanel = (focusPanel: boolean): void => {
    clearCloseTimer();
    shouldFocusRef.current = focusPanel;
    setPanelOpen(true);
  };

  const handleHoverEnter = (): void => {
    if (mode === "rail" && canHoverExpand) openPanel(false);
  };

  const handleHoverLeave = (): void => {
    if (mode !== "rail" || !canHoverExpand) return;
    clearCloseTimer();
    closeTimerRef.current = window.setTimeout(
      () => setPanelOpen(false),
      HOVER_CLOSE_DELAY_MS,
    );
  };

  const expandSection = (sectionCode: string): void => {
    setExpandedCodes((previous) =>
      previous.includes(sectionCode)
        ? previous
        : [...previous, sectionCode],
    );
  };

  const handleSectionClick = (
    sectionCode: string,
    trigger: HTMLElement,
  ): void => {
    lastTriggerRef.current = trigger;
    if (mode === "expanded") {
      expandSection(sectionCode);
      return;
    }
    expandSection(sectionCode);
    if (mode === "overlay" && panelOpen) return;
    openPanel(true);
  };

  const handleToggleSection = (sectionCode: string): void => {
    setExpandedCodes((previous) =>
      previous.includes(sectionCode)
        ? previous.filter((code) => code !== sectionCode)
        : [...previous, sectionCode],
    );
  };

  const handleNavigate = (path: string): void => {
    onNavigate(path);
    setPanelOpen(false);
  };

  const railStatus =
    loading || sections.length > 0
      ? null
      : error !== null
        ? "error"
        : "empty";
  // 状态（失败/空授权）不自动弹浮层遮挡工作区：图标轨上的状态按钮是入口。
  const flyoutVisible = mode !== "expanded" && panelOpen;
  const collapsed = mode !== "expanded";

  const secondaryNavProps = {
    sections,
    loading,
    error,
    activeItemCode,
    expandedCodes,
    favoriteCodes,
    onToggleFavorite,
    onToggleSection: handleToggleSection,
    onNavigate: handleNavigate,
    onRetry,
  };

  return (
    <div
      ref={rootRef}
      className={styles.floatingSidebar}
      data-mode={mode === "expanded" ? "expanded" : "rail"}
      onMouseEnter={handleHoverEnter}
      onMouseLeave={handleHoverLeave}
    >
      <div className={styles.sidebarBody}>
        <ModuleRail
          sections={sections}
          activeSectionCode={activeSectionCode}
          loading={loading}
          status={railStatus}
          onSectionClick={handleSectionClick}
          onStatusClick={(trigger) => {
            lastTriggerRef.current = trigger;
            openPanel(true);
          }}
        />
        {mode === "expanded" && (
          <SecondaryNav variant="docked" {...secondaryNavProps} />
        )}
      </div>

      <UserDock collapsed={collapsed} />

      {flyoutVisible && (
        <div
          ref={flyoutRef}
          className={styles.navFlyout}
          tabIndex={-1}
          role="dialog"
          aria-modal="false"
          aria-label={t("appLayout.secondaryNav")}
        >
          <SecondaryNav variant="flyout" {...secondaryNavProps} />
        </div>
      )}

    </div>
  );
}
