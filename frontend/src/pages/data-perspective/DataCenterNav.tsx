/**
 * NAV-05 · 数据中心分组导航（局部组件，供 NAV-03 外壳挂载）。
 *
 * - 只渲染服务端契约导航响应里**当前视角已授权**的分组与叶子（投影不复制实体）；
 * - 单视角只显示该视角分组；无权（空导航）显示明确空态，不伪造菜单；
 * - 业务治理（P1）：无独立接口时保留真实工作台/有权入口并说明受限动作。
 */
import type { ReactNode } from "react";
import { useTranslation } from "../../i18n";
import {
  appendPerspective,
  flattenDataCenterLeaves,
  leafHrefWithPerspective,
  listDataCenterGroups,
  type DataPerspective,
  type NavigationResponse,
  type ProjectedLeaf,
} from "./dataPerspective";
import { useDataPerspective } from "./DataPerspectiveContext";
import { QUALITY_FALLBACK_PATH } from "../../utils/governanceQualityLink";

export interface DataCenterNavProps {
  navigation?: NavigationResponse | null;
  perspective?: DataPerspective | null;
  activePath?: string;
  activeTab?: string | null;
  onNavigate?: (href: string) => void;
  showP1Shortcuts?: boolean;
}

const GROUP_LABEL_FALLBACK: Record<string, string> = {
  "group.data.business.architecture": "nav05.groups.businessArchitecture",
  "group.data.business.semantics": "nav05.groups.businessSemantics",
  "group.data.business.metrics": "nav05.groups.businessMetrics",
  "group.data.business.workbench": "nav05.groups.businessWorkbench",
  "group.data.business.governance": "nav05.groups.businessGovernance",
  "group.data.tech.ingest": "nav05.groups.techIngest",
  "group.data.tech.ontology": "nav05.groups.techOntology",
  "group.data.tech.ontologyGov": "nav05.groups.techOntologyGov",
  "group.data.tech.semantics": "nav05.groups.techSemantics",
  "group.data.tech.quality": "nav05.groups.techQuality",
  "group.data.tech.lineage": "nav05.groups.techLineage",
};

type Translate = (key: string, vars?: Record<string, string | number | boolean>) => string;

function translateLabel(t: Translate, labelKey: string, fallbackKey?: string): string {
  if (labelKey) {
    // 无点号的文案（如「业务对象」）视为字面中文，直接展示；
    // 带点号的是 i18n key，缺词条时回退到 NAV-05 按钮文案表。
    if (!labelKey.includes(".")) return labelKey;
    const translated = t(labelKey);
    if (translated && translated !== labelKey) return translated;
  }
  if (fallbackKey) return t(fallbackKey);
  return labelKey;
}

function groupLabel(t: Translate, code: string, labelKey: string): string {
  return translateLabel(t, labelKey, GROUP_LABEL_FALLBACK[code]);
}

function leafLabel(t: Translate, leaf: ProjectedLeaf): string {
  return translateLabel(
    t,
    leaf.labelKey,
    `nav05.leaves.${leaf.code}`,
  );
}

function normalized(path: string): string {
  if (!path) return "/";
  return path.length > 1 && path.endsWith("/") ? path.replace(/\/+$/, "") : path;
}

function leafMatchesPath(leaf: ProjectedLeaf, activePath: string): boolean {
  const current = normalized(activePath);
  const target = normalized(leaf.path);
  if (target === "/") return true;
  return current === target || current.startsWith(`${target}/`);
}

function isLeafActive(
  leaf: ProjectedLeaf,
  activePath: string | undefined,
  activeTab: string | null | undefined,
): boolean {
  if (!activePath) return false;
  if (!leafMatchesPath(leaf, activePath)) return false;
  const allowedTabs = leaf.allowedQuery.tab;
  const queryTab = leaf.query.tab;
  if (queryTab) {
    return queryTab === (activeTab ?? "class");
  }
  if (allowedTabs && activeTab) {
    return allowedTabs.includes(activeTab);
  }
  return true;
}

interface P1ShortcutsProps {
  t: Translate;
  perspective: DataPerspective;
  leaves: ProjectedLeaf[];
  onNavigate?: (href: string) => void;
}

const P1_ENTRY_LABEL: Record<string, string> = {
  "item.objectWorkbench": "nav05.nav.p1EntryWorkbench",
  "item.kpiGovernance": "nav05.nav.p1EntryKpiGovernance",
  "item.semanticRelease": "nav05.nav.p1EntrySemanticRelease",
};

function findLeaf(leaves: ProjectedLeaf[], code: string): ProjectedLeaf | null {
  return leaves.find((leaf) => leaf.code === code) ?? null;
}

function NavAnchor(props: {
  href: string;
  testId: string;
  onNavigate?: (href: string) => void;
  children: ReactNode;
}): JSX.Element {
  const { href, testId, onNavigate, children } = props;
  return (
    <a
      href={href}
      data-testid={testId}
      onClick={(event) => {
        if (!onNavigate) return;
        event.preventDefault();
        onNavigate(href);
      }}
    >
      {children}
    </a>
  );
}

function P1Shortcuts({
  t,
  perspective,
  leaves,
  onNavigate,
}: P1ShortcutsProps): JSX.Element {
  const workbench = findLeaf(leaves, "item.objectWorkbench");
  const kpiCatalog = findLeaf(leaves, "item.kpiCatalog");
  const governanceEntries: { code: string; labelKey: string; href: string }[] = [];
  for (const code of [
    "item.objectWorkbench",
    "item.kpiGovernance",
    "item.semanticRelease",
    "item.dataQuality",
  ]) {
    const leaf = findLeaf(leaves, code);
    if (!leaf) continue;
    if (code === "item.dataQuality") {
      governanceEntries.push({
        code,
        labelKey: "nav05.nav.p1QualityGovernance",
        href: appendPerspective(QUALITY_FALLBACK_PATH, perspective),
      });
    } else {
      governanceEntries.push({
        code,
        labelKey: P1_ENTRY_LABEL[code] ?? code,
        href: leafHrefWithPerspective(leaf, perspective),
      });
    }
  }

  return (
    <div data-testid="nav05-p1-shortcuts">
      <span data-testid="nav05-p1-badge">{t("nav05.nav.p1Badge")}</span>
      <div data-testid="nav05-p1-owner">
        {workbench ? (
          <NavAnchor
            href={leafHrefWithPerspective(workbench, perspective)}
            testId="nav05-p1-owner-link"
            onNavigate={onNavigate}
          >
            {t("nav05.nav.p1Owner")}
          </NavAnchor>
        ) : (
          <span>{t("nav05.nav.p1Owner")}</span>
        )}
        <span>{t("nav05.nav.p1OwnerHint")}</span>
      </div>
      <div data-testid="nav05-p1-governanceTasks">
        <span>{t("nav05.nav.p1GovernanceTask")}</span>
        {governanceEntries.length > 0 ? (
          governanceEntries.map((entry) => (
            <NavAnchor
              key={entry.code}
              href={entry.href}
              testId={`nav05-p1-governance-${entry.code}`}
              onNavigate={onNavigate}
            >
              {t(entry.labelKey)}
            </NavAnchor>
          ))
        ) : (
          <span>{t("nav05.nav.noAuthorizedEntry")}</span>
        )}
        <span>{t("nav05.nav.p1GovernanceTaskHint")}</span>
      </div>
      <div data-testid="nav05-p1-metricDefinition">
        {kpiCatalog ? (
          <NavAnchor
            href={leafHrefWithPerspective(kpiCatalog, perspective)}
            testId="nav05-p1-metricDefinition-link"
            onNavigate={onNavigate}
          >
            {t("nav05.nav.p1MetricDefinition")}
          </NavAnchor>
        ) : (
          <span>{t("nav05.nav.p1MetricDefinition")}</span>
        )}
        <span>{t("nav05.nav.p1MetricDefinitionHint")}</span>
      </div>
      <span>{t("nav05.nav.p1Restricted")}</span>
    </div>
  );
}

export default function DataCenterNav({
  navigation,
  perspective,
  activePath,
  activeTab,
  onNavigate,
  showP1Shortcuts = true,
}: DataCenterNavProps): JSX.Element | null {
  const { t } = useTranslation();
  const context = useDataPerspective();
  const nav = navigation !== undefined ? navigation : context.navigation;
  const activePerspective =
    perspective !== undefined ? perspective : context.perspective;

  if (!nav) return null;

  const groups = listDataCenterGroups(nav, activePerspective);
  const leaves = flattenDataCenterLeaves(nav, activePerspective);
  const hasGovernanceGroup = groups.some(
    (group) => group.code === "group.data.business.governance",
  );
  const showP1 =
    activePerspective === "business" && showP1Shortcuts;

  if (groups.length === 0) {
    return (
      <div data-testid="nav05-nav-empty" role="status">
        {t("nav05.nav.empty")}
      </div>
    );
  }

  return (
    <nav aria-label={t("nav05.nav.label")} data-testid="nav05-data-center-nav">
      {groups.map((group) => (
        <section
          key={group.code || "ungrouped"}
          data-testid={`nav05-group-${group.code || "ungrouped"}`}
        >
          {group.code ? (
            <h4>{groupLabel(t, group.code, group.labelKey)}</h4>
          ) : null}
          <ul>
            {group.leaves.map((leaf) => (
              <li key={`${leaf.presentationId}-${leaf.code}`}>
                <NavAnchor
                  href={leafHrefWithPerspective(leaf, activePerspective)}
                  testId={`nav05-leaf-${leaf.code}`}
                  onNavigate={onNavigate}
                >
                  <span
                    aria-current={
                      isLeafActive(leaf, activePath, activeTab) ? "page" : undefined
                    }
                  >
                    {leafLabel(t, leaf)}
                  </span>
                </NavAnchor>
              </li>
            ))}
          </ul>
          {showP1 &&
          group.code === "group.data.business.governance" &&
          leaves.length > 0 ? (
            <P1Shortcuts
              t={t}
              perspective={activePerspective}
              leaves={leaves}
              onNavigate={onNavigate}
            />
          ) : null}
        </section>
      ))}
      {showP1 && !hasGovernanceGroup ? (
        <section data-testid="nav05-group-group.data.business.governance">
          <h4>{t("nav05.groups.businessGovernance")}</h4>
          <P1Shortcuts
            t={t}
            perspective={activePerspective}
            leaves={leaves}
            onNavigate={onNavigate}
          />
        </section>
      ) : null}
    </nav>
  );
}
