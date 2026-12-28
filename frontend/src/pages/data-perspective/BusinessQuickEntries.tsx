/**
 * NAV-05 · 业务治理快捷入口（P1 · 仅业务视角，复用真实工作台/有权页面）。
 *
 * 任务书 P1：责任人、治理任务、指标定义快捷入口。当前无独立接口/路由（P-03）⇒
 * 不建空路由，只保留真实入口并说明受限动作与未完成原因：
 * - 责任人：对象工作台「权限治理」分区的主类责任部门（缺失显示「待维护」）；
 * - 治理任务：按导航授权只列真实待办/治理入口（含 GOV-01 质量治理联查）；
 * - 指标定义：与指标目录同页（item.kpiCatalog，P-02），不复制指标实体。
 */
import { useTranslation } from "../../i18n";
import {
  appendPerspective,
  findProjectedLeaf,
  isCodeAuthorized,
  leafHrefWithPerspective,
  type DataPerspective,
  type NavigationResponse,
} from "./dataPerspective";
import { useDataPerspective } from "./DataPerspectiveContext";
import { QUALITY_FALLBACK_PATH } from "../../utils/governanceQualityLink";

export interface BusinessQuickEntriesProps {
  navigation?: NavigationResponse | null;
  perspective?: DataPerspective | null;
  /** 当前对象的主类责任部门（缺失 ⇒ 待维护）。 */
  ownerName?: string | null;
  /** 工作台切换分区（责任人管理 → 权限治理）。 */
  onSelectWorkbenchSection?: (section: "governance" | "releaseGovernance") => void;
  onNavigate?: (href: string) => void;
}

export default function BusinessQuickEntries({
  navigation,
  perspective,
  ownerName,
  onSelectWorkbenchSection,
  onNavigate,
}: BusinessQuickEntriesProps): JSX.Element | null {
  const { t } = useTranslation();
  const context = useDataPerspective();
  const nav = navigation !== undefined ? navigation : context.navigation;
  const active =
    perspective !== undefined ? perspective : context.perspective;
  if (active !== "business") return null;

  const ownerDisplay = ownerName?.trim() || t("nav05.objectCard.pending");
  const metricAuth = nav ? isCodeAuthorized(nav, "business", "item.kpiCatalog") : false;
  const metricLeaf = nav ? findProjectedLeaf(nav, "business", "item.kpiCatalog") : null;

  const governanceEntries: { key: string; labelKey: string; href: string }[] = [];
  const addLeafEntry = (code: string, labelKey: string) => {
    if (!nav) return;
    const leaf = findProjectedLeaf(nav, "business", code);
    if (!leaf) return;
    governanceEntries.push({
      key: code,
      labelKey,
      href: leafHrefWithPerspective(leaf, "business"),
    });
  };
  addLeafEntry("item.kpiGovernance", "nav05.nav.p1EntryKpiGovernance");
  addLeafEntry("item.semanticRelease", "nav05.nav.p1EntrySemanticRelease");
  if (isCodeAuthorized(nav, "business", "item.dataQuality")) {
    governanceEntries.push({
      key: "item.dataQuality",
      labelKey: "nav05.nav.p1QualityGovernance",
      href: appendPerspective(QUALITY_FALLBACK_PATH, "business"),
    });
  }

  return (
    <div data-testid="nav05-workbench-quick-entries">
      <strong>{t("nav05.workbench.quickEntriesTitle")}</strong>
      <div>{t("nav05.workbench.quickEntriesNote")}</div>
      <div data-testid="nav05-quick-owner">
        <span>{t("nav05.workbench.quickOwnerLabel")}</span>
        <span>{ownerDisplay}</span>
        {onSelectWorkbenchSection && ownerName ? (
          <button
            type="button"
            onClick={() => onSelectWorkbenchSection("governance")}
          >
            {t("nav05.workbench.quickOwnerAction")}
          </button>
        ) : null}
      </div>
      <div data-testid="nav05-quick-governance">
        <span>{t("nav05.workbench.quickGovernanceLabel")}</span>
        {governanceEntries.length > 0 ? (
          governanceEntries.map((entry) => (
            <a
              key={entry.key}
              href={entry.href}
              data-testid={`nav05-quick-governance-${entry.key}`}
              onClick={(event) => {
                if (!onNavigate) return;
                event.preventDefault();
                onNavigate(entry.href);
              }}
            >
              {t(entry.labelKey)}
            </a>
          ))
        ) : (
          <span>{t("nav05.nav.p1GovernanceTaskHint")}</span>
        )}
        <span>{t("nav05.workbench.quickRestricted")}</span>
      </div>
      <div data-testid="nav05-quick-metric">
        <span>{t("nav05.workbench.quickMetricLabel")}</span>
        {metricAuth && metricLeaf ? (
          <a
            href={leafHrefWithPerspective(metricLeaf, "business")}
            data-testid="nav05-quick-metric-link"
            onClick={(event) => {
              if (!onNavigate) return;
              event.preventDefault();
              onNavigate(leafHrefWithPerspective(metricLeaf, "business"));
            }}
          >
            {t("nav05.workbench.quickMetricAction")}
          </a>
        ) : (
          <span>{t("nav05.nav.noAuthorizedEntry")}</span>
        )}
        <span>{t("nav05.nav.p1MetricDefinitionHint")}</span>
      </div>
    </div>
  );
}
