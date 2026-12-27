/** <768px Drawer 导航：全部授权中心 + 所选中心的二级分组/叶子。 */
import { useEffect, useState } from "react";

import { useTranslation } from "../../i18n";
import {
  resolveCenterPerspective,
} from "../../navigation/centerNavigationAdapter";
import { translateNavLabel } from "../../navigation/navigationI18n";
import type { NavCenter, NavPerspective } from "../../types/menuConfig";
import CenterSecondaryNav from "./CenterSecondaryNav";
import styles from "./centers.module.css";

interface MobileCenterNavigationProps {
  centers: readonly NavCenter[];
  activeCenterCode: string | null;
  activeGroupCode: string | null;
  activeLeafCode: string | null;
  activePresentationId: string | null;
  activePerspective: NavPerspective | null;
  favoriteCodes?: readonly string[];
  onToggleFavorite?: (code: string) => void;
  onNavigate: (path: string) => void;
}

export default function MobileCenterNavigation({
  centers,
  activeCenterCode,
  activeGroupCode,
  activeLeafCode,
  activePresentationId,
  activePerspective,
  favoriteCodes,
  onToggleFavorite,
  onNavigate,
}: MobileCenterNavigationProps): JSX.Element {
  const { t } = useTranslation();
  const [selectedCode, setSelectedCode] = useState<string | null>(
    activeCenterCode ?? centers[0]?.code ?? null,
  );
  const [perspectiveByCenter, setPerspectiveByCenter] = useState<
    Record<string, NavPerspective>
  >({});

  useEffect(() => {
    if (activeCenterCode) setSelectedCode(activeCenterCode);
  }, [activeCenterCode]);

  const selectedCenter =
    centers.find((center) => center.code === selectedCode) ??
    centers[0] ??
    null;
  if (!selectedCenter) {
    return <div className={styles.mobileNav} data-testid="center-mobile-nav" />;
  }
  const preferred =
    perspectiveByCenter[selectedCenter.code] ??
    (selectedCenter.code === activeCenterCode ? activePerspective : null);
  const perspective = resolveCenterPerspective(selectedCenter, preferred);
  const isSelectedActive = selectedCenter.code === activeCenterCode;

  const handlePerspectiveChange = (next: NavPerspective): void => {
    setPerspectiveByCenter((previous) => ({
      ...previous,
      [selectedCenter.code]: next,
    }));
  };

  return (
    <div className={styles.mobileNav} data-testid="center-mobile-nav">
      <div className={styles.mobileCenters} role="list">
        {centers.map((center) => {
          const label = translateNavLabel(t, center.labelKey);
          const shortLabel = translateNavLabel(t, center.shortLabelKey);
          const selected = center.code === selectedCenter.code;
          return (
            <button
              key={center.code}
              type="button"
              className={styles.mobileCenterButton}
              data-mobile-center={center.code}
              data-active={selected}
              aria-current={center.code === activeCenterCode ? "page" : undefined}
              aria-pressed={selected}
              aria-label={label}
              onClick={() => setSelectedCode(center.code)}
            >
              <span aria-hidden="true">{shortLabel}</span>
            </button>
          );
        })}
      </div>
      <div className={styles.mobileNavBody}>
        <CenterSecondaryNav
          variant="drawer"
          center={selectedCenter}
          perspective={perspective}
          activeLeafCode={isSelectedActive ? activeLeafCode : null}
          activePresentationId={isSelectedActive ? activePresentationId : null}
          activeGroupCode={isSelectedActive ? activeGroupCode : null}
          favoriteCodes={favoriteCodes}
          onPerspectiveChange={handlePerspectiveChange}
          onToggleFavorite={onToggleFavorite}
          onNavigate={onNavigate}
          resetKey={String(activeCenterCode ?? "none")}
        />
      </div>
    </div>
  );
}
