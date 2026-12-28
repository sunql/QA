import { Routes, Route, Navigate } from "react-router-dom";
import { App as AntApp } from "antd";
import { useEffect } from "react";
// `AntdApp` 由 ThemedRoot 包好（main.tsx → ThemedRoot → AntdApp），
// 这里只是 useApp() 拿实例来注入到 httpClient 拦截器；不要再嵌套一层。
import AppLayout from "./components/common/AppLayout";
import DefaultLandingRedirect from "./components/common/DefaultLandingRedirect";
import RequireAuth from "./components/common/RequireAuth";
import {
  DEFAULT_NAVIGATION_SLOTS,
  NavigationSlotsProvider,
} from "./navigation/navigationSlots";
import {
  ApplicationsRouteElement,
  ProcurementRootRouteElement,
  ProcurementRouteLayout,
} from "./navigation/navigationRouteElements";
import LoginPage from "./pages/LoginPage";
import ChangePasswordPage from "./pages/ChangePasswordPage";
import ModelConfigPage from "./pages/ModelConfigPage";
import EmbeddingProvidersPage from "./pages/EmbeddingProvidersPage";
import ChatPage from "./pages/ChatPage";
import OntologyPage from "./pages/OntologyPage";
import DatasourcePage from "./pages/DatasourcePage";
import LocalImportInitPage from "./pages/LocalImportInitPage";
import DataQualityPage from "./pages/DataQualityPage";
import DataQualityReportCreatePage from "./pages/DataQualityReportCreatePage";
import DataQualityReportDetailPage from "./pages/DataQualityReportDetailPage";
import DataQualityReportComparePage from "./pages/DataQualityReportComparePage";
import DataQualityReportPublicSharePage from "./pages/DataQualityReportPublicSharePage";
import DataQualityRuleBatchCreatePage from "./pages/DataQualityRuleBatchCreatePage";
import { DataQualityRuleParamsPage } from "./pages/DataQualityRuleParamsPage";
import KpiCatalogPage from "./pages/KpiCatalogPage";
import KpiGovernancePage from "./pages/KpiGovernancePage";
import FeatureCatalogPage from "./pages/FeatureCatalogPage";
import LineagePage from "./pages/LineagePage";
import EntityMappingPage from "./pages/EntityMappingPage";
import UsagePage from "./pages/UsagePage";
import ServiceStatusPage from "./pages/ServiceStatusPage";
import OpsDashboardPage from "./pages/OpsDashboardPage";
import Neo4jGraphPage from "./pages/Neo4jGraphPage";
import MilvusVectorsPage from "./pages/MilvusVectorsPage";
import AgentRegistryPage from "./pages/AgentRegistryPage";
import AgentRuntimePage from "./pages/AgentRuntimePage";
import AgentOrchestrationPage from "./pages/AgentOrchestrationPage";
import AgentTaskPage from "./pages/AgentTaskPage";
import AdminAuditPage from "./pages/AdminAuditPage";
import AdminToolsPage from "./pages/AdminToolsPage";
import AdminFeatureRulesPage from "./pages/AdminFeatureRulesPage";
import AdminUsersPage from "./pages/AdminUsersPage";
import AdminRolesPage from "./pages/AdminRolesPage";
import AdminOrganizationsPage from "./pages/AdminOrganizationsPage";
import AdminWikiCategoriesPage from "./pages/AdminWikiCategoriesPage";
import AdminMenusPage from "./pages/AdminMenusPage";
import AdminSystemConfigPage from "./pages/AdminSystemConfigPage";
import AiApplicationsPage from "./pages/AiApplicationsPage";
import ProfilePage from "./pages/ProfilePage";
import AdminWikiImportPage from "./pages/AdminWikiImportPage";
import AdminWikiPagesPage from "./pages/AdminWikiPagesPage";
import WikiChatPage from "./pages/WikiChatPage";
import AdminWikiConflictsPage from "./pages/AdminWikiConflictsPage";
import AdminWikiSuggestionsPage from "./pages/AdminWikiSuggestionsPage";
import AdminWikiCoveragePage from "./pages/AdminWikiCoveragePage";
import AdminWikiGraphPage from "./pages/AdminWikiGraphPage";
import { WikiLinksPage } from "./pages/WikiLinksPage";
import ResearchListPage from "./pages/research/ResearchListPage";
import ResearchHistoryPage from "./pages/research/ResearchHistoryPage";
import ResearchSessionPage from "./pages/research/ResearchSessionPage";
import ResearchReportPage from "./pages/research/ResearchReportPage";
import ResearchComparePage from "./pages/research/ResearchComparePage";
import BusinessObjectPage from "./pages/BusinessObjectPage";
import ObjectWorkbenchListPage from "./pages/object-workbench/ObjectWorkbenchListPage";
import DataDomainPage from "./pages/DataDomainPage";
import WorkflowInstancesPage from "./pages/WorkflowInstancesPage";
import ProcurementRfqPage from "./pages/ProcurementRfqPage";
import ProcurementChasePage from "./pages/ProcurementChasePage";
import ProcurementBindingsPage from "./pages/ProcurementBindingsPage";
import ProcurementKnowledgePage from "./pages/ProcurementKnowledgePage";
import ProcurementAgentCatalogPage from "./pages/ProcurementAgentCatalogPage";
import ProcurementCopilotPage from "./pages/ProcurementCopilotPage";
import ProcurementPendingDeliveryPage from "./pages/ProcurementPendingDeliveryPage";
import SemanticReleasePage from "./pages/SemanticReleasePage";
import OntologyDiscoveryPage from "./pages/OntologyDiscoveryPage";
import WorkflowApprovalsPage from "./pages/WorkflowApprovalsPage";
import WorkflowDefinitionsPage from "./pages/WorkflowDefinitionsPage";
import DocumentsPage from "./pages/DocumentsPage";
import DocumentPreviewPage from "./pages/DocumentPreviewPage";
import DictionaryConfigPage from "./pages/DictionaryConfigPage";
import WorkInstructionReviewPage from "./pages/WorkInstructionReviewPage";
import ContractClauseReviewPage from "./pages/ContractClauseReviewPage";
import DocumentRelationReviewPage from "./pages/DocumentRelationReviewPage";
import RetrievalEvalPage from "./pages/RetrievalEvalPage";
import OntologyPropertyAdminPage from "./pages/OntologyPropertyAdminPage";
import HomeDashboardPage from "./pages/HomeDashboardPage";
import { setMessageApi } from "./api/client";
import { useRestoreUser } from "./hooks/useRestoreUser";
import { useBrandingStore } from "./stores/brandingStore";

export default function App() {
  // 把 antd ``App`` 提供的 message 实例注入到 httpClient 拦截器。
  // 拦截器在 module load 时就生效、不在 React 树里，必须通过这种 holder
  // 模式让静态调用也能拿到带主题上下文的 message —— 否则 antd 会报
  // "Static function can not consume context like dynamic theme"。
  const { message } = AntApp.useApp();
  useEffect(() => {
    setMessageApi(message);
  }, [message]);

  // 品牌配置（feat-configurable-brand）：系统标题 / 名称是**运行时参数**
  // （system_config），启动时拉一次；取不到就保留前端兜底默认值（零闪烁）。
  const loadBranding = useBrandingStore((s) => s.loadBranding);
  const brandTitle = useBrandingStore((s) => s.branding.brandTitle);
  useEffect(() => {
    void loadBranding();
  }, [loadBranding]);
  // 浏览器标签页标题（index.html 的静态 <title> 只是 JS 加载前的兜底）。
  useEffect(() => {
    document.title = brandTitle;
  }, [brandTitle]);

  // 刷新恢复：persist 只存 token，不存 user（partialize）⇒ 直接刷新后
  // `user === null`，所有按角色收敛的写入口（词条/指标等）都会消失。
  useRestoreUser();
  return (
    <NavigationSlotsProvider slots={DEFAULT_NAVIGATION_SLOTS}>
      <Routes>
      {/* 公开路由：登录页不进 AppLayout */}
      <Route path="/login" element={<LoginPage />} />

      {/* 受保护路由：所有 AppLayout 子路由都被 RequireAuth 守卫 */}
      <Route element={<RequireAuth />}>
        <Route element={<AppLayout />}>
          <Route index element={<DefaultLandingRedirect />} />
        <Route path="models" element={<ModelConfigPage />} />
        <Route path="embeddings" element={<EmbeddingProvidersPage />} />
        <Route path="home" element={<HomeDashboardPage />} />
        <Route path="chat" element={<ChatPage />} />
        <Route path="ontology" element={<OntologyPage />} />
        <Route path="datasource" element={<DatasourcePage />} />
        <Route path="local-import" element={<LocalImportInitPage />} />
        <Route path="data-quality" element={<DataQualityPage />} />
        {/* 旧的独立路由重定向到 tab 参数（页面已下沉为 DataQualityPage 的 4 个 tab）。
            深链路由（reports/new / compare / share / :id）保留，从 tab 内导航进入。 */}
        <Route path="data-quality/generate" element={<Navigate to="/data-quality?tab=generate" replace />} />
        <Route path="data-quality/rules/batch-create" element={<DataQualityRuleBatchCreatePage />} />
        <Route path="data-quality/rule-params" element={<DataQualityRuleParamsPage />} />
        <Route path="data-quality/reports" element={<Navigate to="/data-quality?tab=reports" replace />} />
        <Route path="data-quality/reports/new" element={<DataQualityReportCreatePage />} />
        <Route path="data-quality/reports/compare" element={<DataQualityReportComparePage />} />
        <Route path="data-quality/reports/share/:token" element={<DataQualityReportPublicSharePage />} />
        <Route path="data-quality/reports/:id" element={<DataQualityReportDetailPage />} />
        <Route path="lineage" element={<LineagePage />} />
        <Route path="entity-mapping" element={<EntityMappingPage />} />
        <Route path="kpi-catalog" element={<KpiCatalogPage />} />
        <Route path="kpi-governance" element={<KpiGovernancePage />} />
        <Route path="features" element={<FeatureCatalogPage />} />
        <Route path="usage" element={<UsagePage />} />
        {/* 批 5c：运行看板（队列/耗时/失败/复核/证据/召回，admin-only 端点）。 */}
        <Route path="ops-dashboard" element={<OpsDashboardPage />} />
        <Route path="status" element={<ServiceStatusPage />} />
        <Route path="graph" element={<Neo4jGraphPage />} />
        <Route path="vectors" element={<MilvusVectorsPage />} />
        <Route path="agents/run" element={<AgentRuntimePage />} />
        <Route path="agents" element={<AgentRegistryPage />} />
        <Route path="agent-orchestrations" element={<AgentOrchestrationPage />} />
        <Route path="agent-tasks" element={<AgentTaskPage />} />
        <Route path="admin/audit" element={<AdminAuditPage />} />
        <Route path="admin/tools" element={<AdminToolsPage />} />
        <Route path="admin/feature-rules" element={<AdminFeatureRulesPage />} />
        <Route path="admin/users" element={<AdminUsersPage />} />
        <Route path="admin/roles" element={<AdminRolesPage />} />
        <Route path="admin/organizations" element={<AdminOrganizationsPage />} />
        <Route path="admin/menus" element={<AdminMenusPage />} />
        <Route path="admin/system-config" element={<AdminSystemConfigPage />} />
        <Route path="admin/ai-applications" element={<AiApplicationsPage />} />
        <Route path="wiki-chat" element={<WikiChatPage />} />
        <Route path="admin/wiki-pages" element={<AdminWikiPagesPage />} />
        <Route path="admin/wiki-import" element={<AdminWikiImportPage />} />
        <Route path="admin/wiki-conflicts" element={<AdminWikiConflictsPage />} />
        <Route path="admin/wiki-suggestions" element={<AdminWikiSuggestionsPage />} />
        <Route path="admin/wiki-coverage" element={<AdminWikiCoveragePage />} />
        <Route path="admin/wiki-graph" element={<AdminWikiGraphPage />} />
        <Route path="admin/wiki-links" element={<WikiLinksPage />} />
        <Route path="admin/wiki-categories" element={<AdminWikiCategoriesPage />} />
        <Route path="business-objects" element={<BusinessObjectPage />} />
        {/* ONT-02：对象工作台独立入口（落地页 → 点对象进工作台详情） */}
        <Route path="object-workbench" element={<ObjectWorkbenchListPage />} />
        {/* ONT-01 T04：详情深链（code 编码于 URL；详情组件归 ONT-02 后替换） */}
        <Route path="business-objects/:code" element={<BusinessObjectPage />} />
        <Route path="data-domains" element={<DataDomainPage />} />
        {/* NAV-09：应用目录路由（centers 传有效叶，legacy 回退旧菜单）。 */}
        <Route path="applications" element={<ApplicationsRouteElement />} />
        {/* NAV-09：采购协同根入口重定向（与 layout 同级以读取 AppLayout Outlet 上下文）。 */}
        <Route path="procurement" element={<ProcurementRootRouteElement />} />
        {/* NAV-09：采购协同无 path layout route；保留原七条字面量子路由。 */}
        <Route element={<ProcurementRouteLayout />}>
          <Route path="procurement/rfq" element={<ProcurementRfqPage />} />
          <Route path="procurement/chase" element={<ProcurementChasePage />} />
          <Route path="procurement/bindings" element={<ProcurementBindingsPage />} />
          <Route path="procurement/knowledge" element={<ProcurementKnowledgePage />} />
          <Route path="procurement/agents" element={<ProcurementAgentCatalogPage />} />
          <Route path="procurement/copilot" element={<ProcurementCopilotPage />} />
          <Route
            path="procurement/pending-delivery"
            element={<ProcurementPendingDeliveryPage />}
          />
        </Route>
        <Route path="workflow" element={<WorkflowInstancesPage />} />
        <Route path="workflow/approvals" element={<WorkflowApprovalsPage />} />
        <Route path="workflow/definitions" element={<WorkflowDefinitionsPage />} />
        <Route path="documents" element={<DocumentsPage />} />
        {/* 批 5d：引用点击分流后的可高亮预览页（iframe + #blk-* 定位）。 */}
        <Route path="preview" element={<DocumentPreviewPage />} />
        {/* 字典配置页（2026-12-02 通用分页 + 文档类型字典批次 Task 6）。 */}
        <Route path="dictionaries" element={<DictionaryConfigPage />} />
        {/* 批 2b-iii-b：作业指导书复核页（按 catalogId 深链，入口在文档目录行）。 */}
        <Route
          path="documents/workbook-review/:catalogId"
          element={<WorkInstructionReviewPage />}
        />
        {/* 批 4a：合同条款候选复核（admin-only 列表 + 确认/拒绝）。 */}
        <Route path="contract-clauses" element={<ContractClauseReviewPage />} />
        {/* 批 1 Task 1.3：文档↔本体自动关联待复核（admin-only）。 */}
        <Route
          path="admin/document-relations-review"
          element={<DocumentRelationReviewPage />}
        />
        <Route path="retrieval-evals" element={<RetrievalEvalPage />} />
        <Route path="ontology-properties" element={<OntologyPropertyAdminPage />} />
        <Route path="semantic-release" element={<SemanticReleasePage />} />
        <Route path="discovery-review" element={<OntologyDiscoveryPage />} />
        <Route path="profile" element={<ProfilePage />} />
        <Route path="change-password" element={<ChangePasswordPage />} />
        <Route path="research" element={<ResearchListPage />} />
        <Route path="research/history" element={<ResearchHistoryPage />} />
        <Route path="research/compare" element={<ResearchComparePage />} />
        <Route path="research/:id" element={<ResearchSessionPage />} />
        <Route path="research/:id/report" element={<ResearchReportPage />} />
        </Route>
      </Route>

      {/* 兜底：未知路径重定向到 /（登录态决定去向——未登录经 RequireAuth 落 /login）。
          fix/login-401-white-screen：没有兜底路由时未知路径（如旧的 /auth/login）
          一律白屏无提示。 */}
      <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </NavigationSlotsProvider>
  );
}
