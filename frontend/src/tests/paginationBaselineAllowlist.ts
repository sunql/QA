/** 现存硬编码分页的基线白名单（只减不增）。
 *
 * 2026-12-02 通用分页模板落地时登记：这些文件仍在用 `pagination={{ ... }}`，
 * 属**存量欠账**，逐批迁移。每移除一处就从本清单删除该行。
 * 新写列表一律禁止硬编码 ⇒ 守卫测试断言「命中集合 ⊆ 本清单」。
 *
 * 路径口径：相对 `frontend/src/` 的仓库相对路径（`pages/...` / `components/...`），
 * 与守卫测试里 `relative(SRC, file)` 的输出一致。
 *
 * 扫描口径：只扫 `pages/**` 与 `components/**` 的 `.tsx`；
 * **不含 `utils/`**（`useTablePagination.ts` 的 docstring 里有字面量
 * `pagination={{ pageSize: N }}`，含进来会假红）。
 * `pagination={false}`（弹窗内小表，属"不翻页"的另一语义）显式豁免，不进违规集合。
 *
 * 迁移理由分类：
 *   - admin 批量表（行数可控，改动风险低）→ 优先迁移
 *   - 大数据量服务端分页页 → 需同时接后端 limit/offset，另批
 *   - 弹窗/内嵌小表 → 评估是否该用 pagination={false}（另一语义）
 */
export const PAGINATION_BASELINE_ALLOWLIST: readonly string[] = [
  // ── admin 批量表（行数可控，改动风险低）→ 优先迁移 ───────────────
  "pages/AdminOrganizationsPage.tsx", // admin 组织列表：client 分页，pageSize 20
  "pages/AdminRolesPage.tsx", // admin 角色列表：client 分页，pageSize 20
  "pages/AdminToolsPage.tsx", // admin 工具列表：client 分页，pageSize 20
  "pages/AdminUsersPage.tsx", // admin 用户列表：client 分页，pageSize 20
  "pages/AdminWikiCoveragePage.tsx", // wiki 覆盖率列表：client 分页，pageSize 10（showSizeChanger 关）
  "pages/AgentRegistryPage.tsx", // Agent 注册表：client 分页，pageSize 20
  "pages/DatasourcePage.tsx", // 数据源列表：client 分页，pageSize 10
  "pages/EmbeddingProvidersPage.tsx", // 嵌入供应商列表：client 分页，pageSize 10
  "pages/ModelConfigPage.tsx", // 模型配置列表：client 分页，pageSize 10

  // ── 服务端分页（自带 current/pageSize/total/onChange，需接后端 total）→ 另批 ──
  "pages/AdminWikiConflictsPage.tsx", // wiki 冲突：服务端分页（current/pageSize/total 自管）
  "pages/AdminWikiSuggestionsPage.tsx", // wiki 建议：服务端分页（current/pageSize/total 自管）
  "pages/DataQualityPage.tsx", // 数据质量：自管 pageSize state + 报表列表，行数大
  "pages/DataQualityReportListPage.tsx", // 质量报表列表：服务端分页（current/pageSize/total 自管）
  "pages/DataQualityRuleParamsPage.tsx", // 规则参数：自管 pageSize state（带 pageSizeOptions）
  "pages/LineagePage.tsx", // 血缘：自管 pageSize state（带 pageSizeOptions）
  "pages/ReportsPage.tsx", // 报表：服务端分页（total 来自后端，pageSize 50）
  "pages/SemanticReleasePage.tsx", // 语义发布：服务端分页 + 内嵌子表两处

  // ── 大数据量 / 特殊语义表 → 另批评估 ────────────────────────────
  "pages/DataQualityReportComparePage.tsx", // 报告对比页：对比态表，行数不可控
  "pages/DataQualityReportCreatePage.tsx", // 报告创建向导内的表：向导步骤语义
  "pages/DataQualityReportDetailPage.tsx", // 报告详情内嵌表：与详情同屏展示
  "pages/DataQualityReportPublicSharePage.tsx", // 报告公开分享页：对外只读页，不套后台模板
  "pages/MilvusVectorsPage.tsx", // Milvus 向量列表：行数大、服务端取数
  "pages/Neo4jGraphPage.tsx", // Neo4j 图浏览：图数据量大，取数逻辑特殊
  "pages/OntologyPage.tsx", // 本体主页表格：与本体管理各 tab 口径耦合，另批评估
  "pages/ProcurementBindingsPage.tsx", // 采购绑定列表：业务域列表，另批
  "pages/ProcurementChasePage.tsx", // 采购追踪列表：业务域列表，另批
  "pages/ProcurementKnowledgePage.tsx", // 采购知识列表：业务域列表，另批
  "pages/ProcurementRfqPage.tsx", // 采购询价列表：业务域列表，另批
  "pages/UsagePage.tsx", // 用量统计：两处表，口径各自不同

  // ── 弹窗/卡片/向导内嵌小表 → 评估是否该用 pagination={false}（另一语义）──
  "components/chat/ChartRenderer.tsx", // chat 卡片内的图表数据表：随消息内联渲染
  "components/chat/GraphTraversalCard.tsx", // chat 卡片内的图遍历结果表：随消息内联渲染
  "components/copilot/PendingDeliveryResultCard.tsx", // copilot 卡片内的待到货结果表：随消息内联渲染
  "components/dq/RuleBatchStepPreview.tsx", // 数据质量向导的批次预览表：向导步骤内联
  "components/entity-mapping/BulkImportModal.tsx", // 实体映射批量导入弹窗内的两张表：弹窗内联
  "components/graph/GraphTraversalPanel.tsx", // 图遍历面板内的结果表：面板内联
  "components/localImport/PreviewStep.tsx", // 本地导入向导预览步骤的两张表：向导步骤内联
  "components/localImport/RuleConfigStep.tsx", // 本地导入向导规则配置步骤表：向导步骤内联
  "components/ViolationSampleTable.tsx", // 违规样本表：独立内嵌组件，非列表页
];
