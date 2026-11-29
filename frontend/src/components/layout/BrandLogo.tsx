/** 侧边栏品牌标识（40×40）。
 *
 * 品牌名是运行时参数（system_config → brandingStore），不是 i18n 字面量：
 * - 展开态按当前语言取中文名/英文名；
 * - 图标轨态取缩写（宽度只放得下 2–4 个字符）。
 */
import { useTranslation } from "../../i18n";
import { useBrandingStore } from "../../stores/brandingStore";
import styles from "./layout.module.css";

interface BrandLogoProps {
  variant: "expanded" | "rail";
}

export default function BrandLogo({ variant }: BrandLogoProps) {
  const { locale } = useTranslation();
  const branding = useBrandingStore((state) => state.branding);
  const label =
    locale === "en-US" ? branding.brandNameEn : branding.brandName;
  const shortName = branding.brandShortName;

  if (variant === "rail") {
    return (
      <div
        className={styles.brandMark}
        title={label}
        aria-label={label}
        data-brand-variant="rail"
      >
        {shortName}
      </div>
    );
  }

  return (
    <div className={styles.brandExpanded} data-brand-variant="expanded">
      <div className={styles.brandMark} aria-hidden="true">
        {shortName}
      </div>
      <span className={styles.brandLabel} title={label}>
        {label}
      </span>
    </div>
  );
}
