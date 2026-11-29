/** 72px 一级模块图标轨：品牌 Logo 顶部、section 图标、加载态。 */
import {
  ExclamationCircleOutlined,
  InboxOutlined,
} from "@ant-design/icons";
import { Spin, Tooltip } from "antd";

import { useTranslation } from "../../i18n";
import type { MenuSection } from "../../types/menuConfig";
import { renderIcon } from "../common/menuIcons";
import BrandLogo from "./BrandLogo";
import styles from "./layout.module.css";

interface ModuleRailProps {
  sections: MenuSection[];
  activeSectionCode: string | null;
  loading: boolean;
  /** 菜单不可用时的图标轨入口（点击打开状态浮层，而不是自动遮挡工作区）。 */
  status: "error" | "empty" | null;
  onSectionClick: (sectionCode: string, trigger: HTMLElement) => void;
  onStatusClick: (trigger: HTMLElement) => void;
}

export default function ModuleRail({
  sections,
  activeSectionCode,
  loading,
  status,
  onSectionClick,
  onStatusClick,
}: ModuleRailProps) {
  const { t } = useTranslation();

  return (
    <nav
      className={styles.moduleRail}
      aria-label={t("appLayout.primaryNav")}
    >
      <div className={styles.railBrand}>
        <BrandLogo variant="rail" />
      </div>

      {loading ? (
        <div className={styles.railStatus} role="status">
          <Spin size="small" />
        </div>
      ) : (
        <div className={styles.railItems}>
          {status !== null && (
            <Tooltip
              title={t(
                status === "error"
                  ? "appLayout.menuLoadFailed"
                  : "appLayout.menuEmpty",
              )}
              placement="right"
            >
              <button
                type="button"
                className={styles.railButton}
                data-rail-status={status}
                aria-label={t(
                  status === "error"
                    ? "appLayout.menuLoadFailed"
                    : "appLayout.menuEmpty",
                )}
                onClick={(event) => onStatusClick(event.currentTarget)}
              >
                {status === "error" ? (
                  <ExclamationCircleOutlined />
                ) : (
                  <InboxOutlined />
                )}
              </button>
            </Tooltip>
          )}
          {sections.map((section) => {
            const isActive = section.code === activeSectionCode;
            return (
              <Tooltip
                key={section.code}
                title={t(section.labelKey)}
                placement="right"
              >
                <button
                  type="button"
                  className={styles.railButton}
                  data-active={isActive}
                  data-rail-section={section.code}
                  aria-label={t(section.labelKey)}
                  aria-current={isActive ? "true" : undefined}
                  onClick={(event) =>
                    onSectionClick(section.code, event.currentTarget)
                  }
                >
                  {renderIcon(section.iconCode ?? undefined)}
                </button>
              </Tooltip>
            );
          })}
        </div>
      )}
    </nav>
  );
}
