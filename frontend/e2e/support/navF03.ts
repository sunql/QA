/**
 * NAV-F03 交互补验共享定义与执行脚手架（非 spec，不被 vitest 收集）。
 *
 * 纪律：只访问真实前端与真实后端，禁止 page.route / mock / 静态 HTML / 改 DOM。
 * 本文件随实现分批补全；骨架先固化 19 场景 × 2 视口清单。
 */
import type { Browser } from "@playwright/test";

export interface ScenarioDef {
  id: string;
  name: string;
  path: string;
  perspective: "business" | "technical" | "default";
  hidden: boolean;
  code: string;
  checkKind: "app-entry" | "field-filter-detail";
}

export interface ViewportDef {
  label: string;
  width: number;
  height: number;
}

export const VIEWPORTS: readonly ViewportDef[] = [
  { label: "1440x900", width: 1440, height: 900 },
  { label: "1920x1080", width: 1920, height: 1080 },
];

export const SCENARIOS: readonly ScenarioDef[] = [
  { id: "V11", name: "Agent 注册/管理", path: "/agents", perspective: "default", hidden: false, code: "item.agents", checkKind: "app-entry" },
  { id: "V12", name: "Agent 运行", path: "/agents/run", perspective: "default", hidden: false, code: "item.agentRuntime", checkKind: "app-entry" },
  { id: "V13", name: "Agent 编排", path: "/agent-orchestrations", perspective: "default", hidden: false, code: "item.agentOrchestration", checkKind: "app-entry" },
  { id: "V14", name: "Agent 任务", path: "/agent-tasks", perspective: "default", hidden: false, code: "item.agentTasks", checkKind: "app-entry" },
  { id: "V15", name: "研究分析", path: "/research", perspective: "default", hidden: true, code: "item.researchSession", checkKind: "app-entry" },
  { id: "V16", name: "研究对比", path: "/research/compare", perspective: "default", hidden: true, code: "item.researchCompare", checkKind: "app-entry" },
  { id: "V30", name: "业务域管理", path: "/data-domains", perspective: "business", hidden: false, code: "item.dataDomains", checkKind: "field-filter-detail" },
  { id: "V33", name: "指标治理", path: "/kpi-governance", perspective: "business", hidden: true, code: "item.kpiGovernance", checkKind: "field-filter-detail" },
  { id: "V35", name: "本地数据初始化", path: "/local-import", perspective: "technical", hidden: false, code: "item.localImport", checkKind: "field-filter-detail" },
  { id: "V37", name: "本体属性管理", path: "/ontology-properties", perspective: "technical", hidden: false, code: "item.ontologyProperties", checkKind: "field-filter-detail" },
  { id: "V38", name: "本体发现", path: "/discovery-review", perspective: "technical", hidden: false, code: "item.discoveryReview", checkKind: "field-filter-detail" },
  { id: "V39", name: "语义发布", path: "/semantic-release", perspective: "technical", hidden: false, code: "item.semanticRelease", checkKind: "field-filter-detail" },
  { id: "V40", name: "Feature 目录", path: "/features", perspective: "technical", hidden: false, code: "item.features", checkKind: "field-filter-detail" },
  { id: "V41", name: "编码映射", path: "/entity-mapping", perspective: "technical", hidden: false, code: "item.entityMapping", checkKind: "field-filter-detail" },
  { id: "V42", name: "Feature 规则", path: "/admin/feature-rules", perspective: "technical", hidden: false, code: "item.adminFeatureRules", checkKind: "field-filter-detail" },
  { id: "V43", name: "数据质量管理", path: "/data-quality", perspective: "technical", hidden: false, code: "item.dataQuality", checkKind: "field-filter-detail" },
  { id: "V44", name: "规则参数", path: "/data-quality/rule-params", perspective: "technical", hidden: true, code: "item.dataQualityRuleParams", checkKind: "field-filter-detail" },
  { id: "V45", name: "质量生成", path: "/data-quality/generate", perspective: "technical", hidden: true, code: "item.dataQualityGenerate", checkKind: "field-filter-detail" },
  { id: "V46", name: "质量报告", path: "/data-quality/reports", perspective: "technical", hidden: true, code: "item.dataQualityReport", checkKind: "field-filter-detail" },
];

export async function runScenarioRow(
  _browser: Browser,
  scenario: ScenarioDef,
  viewport: ViewportDef,
): Promise<void> {
  throw new Error(`NAV-F03 骨架：${scenario.id} ${viewport.label} 交互实现待补`);
}
