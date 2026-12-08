/** <768px 的 Drawer 导航内容：全部分组的二级导航 + 底部用户区。 */
import { useEffect, useRef, useState } from "react";

import {
  resolveInitialExpandedSections,
} from "../../navigation/navigationAdapter";
import { useAuthStore } from "../../stores/authStore";
import type { MenuItem, MenuSection } from "../../types/menuConfig";
import SecondaryNav from "./SecondaryNav";
import UserDock from "./UserDock";
import styles from "./layout.module.css";

interface MobileNavigationProps {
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

export default function MobileNavigation({
  sections,
  loading,
  error,
  activeSection,
  activeItem,
  favoriteCodes,
  onToggleFavorite,
  onRetry,
  onNavigate,
}: MobileNavigationProps) {
  const activeSectionCode = activeSection?.code ?? null;
  const [expandedCodes, setExpandedCodes] = useState<string[]>([]);
  const initializedRef = useRef(false);
  // Drawer 内容可能跨换人保持挂载：同样清掉上一位用户的手动展开分组。
  const userId = useAuthStore((state) => state.user?.id ?? null);

  useEffect(() => {
    initializedRef.current = false;
    setExpandedCodes([]);
  }, [userId]);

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

  const handleToggleSection = (sectionCode: string): void => {
    setExpandedCodes((previous) =>
      previous.includes(sectionCode)
        ? previous.filter((code) => code !== sectionCode)
        : [...previous, sectionCode],
    );
  };

  return (
    <div className={styles.mobileNav}>
      <div className={styles.mobileNavBody}>
        <SecondaryNav
          variant="drawer"
          sections={sections}
          loading={loading}
          error={error}
          activeItemCode={activeItem?.code ?? null}
          expandedCodes={expandedCodes}
          favoriteCodes={favoriteCodes}
          onToggleFavorite={onToggleFavorite}
          onToggleSection={handleToggleSection}
          onNavigate={onNavigate}
          onRetry={onRetry}
        />
      </div>
      <UserDock collapsed={false} />
    </div>
  );
}
