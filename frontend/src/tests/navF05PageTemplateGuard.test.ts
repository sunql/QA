/**
 * NAV-F05 · 批次 1 余 24 页 + 批次 2 5 页 模板整改守卫（C 线）。
 *
 * 为什么用源码级扫描：本批是结构性模板口径（唯一 PageHeader h1、去页面根
 * 重复 24/16 padding、横滚页局部 scroll.x），源码扫描一眼看全，避免逐页造
 * 数据渲染；真实宽度/字号/边距由真实浏览器实测
 * `docs/nav/evidence/NAV-F05/nav_f05_measure_c.mjs` 度量。
 */
import { describe, expect, it } from "vitest";
import { readFileSync, existsSync } from "node:fs";
import { resolve } from "node:path";

const PAGE_DIR = resolve(__dirname, "..", "pages");

/** 批次 1 余 22 个页面文件（含 DataQualityPage 一文件三路由的 2 个嵌入页）。 */
const BATCH1_PAGE_FILES = [
  "AdminFeatureRulesPage.tsx",
  "AgentTaskPage.tsx",
  "AgentRegistryPage.tsx",
  "AgentRuntimePage.tsx",
  "DataQualityPage.tsx",
  "DataQualityReportComparePage.tsx",
  "DataQualityReportCreatePage.tsx",
  "DataQualityRuleParamsPage.tsx",
  "DataQualityRuleBatchCreatePage.tsx",
  "OntologyDiscoveryPage.tsx",
  "EntityMappingPage.tsx",
  "FeatureCatalogPage.tsx",
  "KpiCatalogPage.tsx",
  "KpiGovernancePage.tsx",
  "LocalImportInitPage.tsx",
  "object-workbench/ObjectWorkbenchListPage.tsx",
  "OntologyPropertyAdminPage.tsx",
  "ProcurementBindingsPage.tsx",
  "research/ResearchListPage.tsx",
  "research/ResearchHistoryPage.tsx",
  "SemanticReleasePage.tsx",
  // V73 详情分支实际实现（BusinessObjectPage 只做分支委托）
  "object-workbench/ObjectWorkbenchIntro.tsx",
];

/** 批次 2 5 页中的 4 个标准模板页（/home 保持自有问候 h1，不接 PageHeader）。 */
const BATCH2_PAGE_FILES = [
  "AdminWikiConflictsPage.tsx",
  "AdminWikiSuggestionsPage.tsx",
  "AdminWikiCoveragePage.tsx",
  "WorkInstructionReviewPage.tsx",
];

function readPage(rel: string): string {
  return readFileSync(resolve(PAGE_DIR, rel), "utf-8");
}

describe("NAV-F05 模板整改守卫（C 线批次 1/2）", () => {
  it("所有目标页面文件存在（防空扫描假绿）", () => {
    for (const rel of [...BATCH1_PAGE_FILES, ...BATCH2_PAGE_FILES]) {
      expect(existsSync(resolve(PAGE_DIR, rel)), `${rel} 不存在`).toBe(true);
    }
  });

  it.each([...BATCH1_PAGE_FILES, ...BATCH2_PAGE_FILES])(
    "%s 接入共享 PageHeader 且无页面根 padding: 24/16",
    (rel) => {
      const src = readPage(rel);
      expect(src, `${rel} 未导入 PageHeader`).toMatch(
        /import PageHeader from ["'][^"']*PageHeader["']/,
      );
      expect(src, `${rel} 未使用 PageHeader`).toContain("<PageHeader");
      // 页面根/容器重复 padding（24/16）已移除；只允许零散内联小间距（8/12/60 等）
      expect(src, `${rel} 仍存在根 padding: 24/16`).not.toMatch(
        /padding:\s*(24|16)\b/,
      );
    },
  );

  it("DataQualityPage 收敛三层 72：去掉 Tabs 左右 24 与嵌入页根 24", () => {
    const page = readPage("DataQualityPage.tsx");
    expect(page).toContain('title={t("pages.dataQuality")}');
    expect(page).not.toContain('padding: "8px 24px"');
    expect(page).toMatch(/scroll=\{\{\s*x:\s*DATA_QUALITY_RULES_SCROLL_X/);
    // 嵌入页跟随容器 PageHeader（不各自再造 h1），只去根 24 + 局部滚动
    const gen = readPage("DataQualityRuleGeneratePage.tsx");
    expect(gen).not.toMatch(/padding:\s*24\b/);
    expect(gen).not.toContain("<PageHeader");
    const reports = readPage("DataQualityReportListPage.tsx");
    expect(reports).not.toMatch(/padding:\s*24\b/);
    expect(reports).not.toContain("<PageHeader");
    expect(reports).toMatch(/scroll=\{\{\s*x:\s*REPORT_LIST_TABLE_SCROLL_X/);
  });

  it("此前横滚页使用显式列宽合计的局部 scroll.x（不用 max-content）", () => {
    expect(readPage("AgentRegistryPage.tsx")).toMatch(/scroll=\{\{\s*x:\s*AGENT_REGISTRY_TABLE_SCROLL_X/);
    expect(readPage("FeatureCatalogPage.tsx")).toMatch(/scroll=\{\{\s*x:\s*FEATURE_TABLE_SCROLL_X/);
    expect(readPage("DataQualityRuleParamsPage.tsx")).toMatch(/scroll=\{\{\s*x:\s*RULE_PARAMS_TABLE_SCROLL_X/);
    const kpi = readPage("KpiCatalogPage.tsx");
    expect(kpi).toMatch(/scroll=\{\{\s*x:\s*KPI_CATALOG_TABLE_SCROLL_X/);
    expect(kpi).toContain("const KPI_CATALOG_TABLE_SCROLL_X = 1780;");
    for (const rel of [
      "AgentRegistryPage.tsx",
      "FeatureCatalogPage.tsx",
      "DataQualityRuleParamsPage.tsx",
      "KpiCatalogPage.tsx",
      "DataQualityPage.tsx",
      "DataQualityReportListPage.tsx",
    ]) {
      expect(readPage(rel), `${rel} 不应使用 max-content 撑宽`).not.toMatch(
        /scroll=\{\{\s*x:\s*["']max-content["']/,
      );
    }
  });

  it("共享翻译 3 个新 key 被消费且未改 i18n 文件（由 A 锁定）", () => {
    expect(readPage("FeatureCatalogPage.tsx")).toContain('t("feature.title")');
    expect(readPage("EntityMappingPage.tsx")).toContain('t("entityMapping.title")');
    const compare = readPage("DataQualityReportComparePage.tsx");
    expect(compare).toContain('t("dataQuality.reports.compare.title")');
    expect(compare).not.toContain(">报告对比<");
  });

  it("/home 只去双留白：保持自有问候 h1（不接 PageHeader），.page 无 padding", () => {
    const home = readPage("HomeDashboardPage.tsx");
    expect(home).not.toContain("<PageHeader");
    expect(home).toContain("HomeGreetingBar");
    const css = readFileSync(resolve(PAGE_DIR, "HomeDashboardPage.module.css"), "utf-8");
    const pageBlock = css.match(/\.page\s*\{[^}]*\}/)?.[0] ?? "";
    expect(pageBlock).toContain("gap: 16px");
    expect(pageBlock).not.toMatch(/padding:\s*24px/);
  });

  it("V73 只改详情分支：BusinessObjectPage 列表分支 PageHeader 保持原样", () => {
    const page = readPage("BusinessObjectPage.tsx");
    expect(page).toContain("<PageHeader");
    expect(page).toContain('title={t("businessObject.title")}');
    expect(readPage("object-workbench/ObjectWorkbenchIntro.tsx")).toContain("<PageHeader");
    expect(readPage("object-workbench/ObjectWorkbenchPage.tsx")).not.toMatch(
      /style=\{\{\s*padding:\s*24\s*\}\}/,
    );
  });
});
