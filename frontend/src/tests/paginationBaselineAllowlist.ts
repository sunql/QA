/** 现存硬编码分页的基线白名单（只减不增）。
 *
 * 2026-12-02 通用分页模板落地时登记：这些文件仍在用 `pagination={{ ... }}`，
 * 属**存量欠账**，逐批迁移。每移除一处就从本清单删除该行（或递减该文件的计数）。
 * 新写列表一律禁止硬编码 ⇒ 守卫测试断言「命中集合 ⊆ 本清单」。
 *
 * ## 值 = 该文件内硬编码分页的**处数**（不是文件数）
 *
 * 早期版本这里是 `readonly string[]`（文件级白名单），审查指出两个漏洞：
 *   1. 文件级判据下，**白名单内**的文件新加一处硬编码不被检出
 *      （dev 在已白名单的 `pages/DataQualityPage.tsx` 里再写一张
 *      `<Table pagination={{ pageSize: 10 }} />` ⇒ 守卫全绿，新欠账静默堆积）；
 *   2. 白名单只减不增是**软约束**——没人盯着就会变成"永远不过期的许愿池"。
 * ⇒ 改为 `Record<string, number>`：文件 → 该文件内硬编码处数。
 * 守卫据此断言两条：
 *   (a) 命中文件集合 == 白名单键集合（既拦新增文件，也拦过期条目）；
 *   (b) 每个文件的硬编码处数 == 白名单记录的值（拦「白名单文件内新增处数」）。
 *
 * ## 路径口径
 *
 * 相对 `frontend/src/` 的仓库相对路径（`pages/...` / `components/...`），
 * 与守卫测试里 `relative(SRC, file)` 的输出一致。
 *
 * ## 扫描口径
 *
 * 只扫 `pages/**` 与 `components/**` 的 `.tsx`；**不含 `utils/`**
 * （`useTablePagination.ts` 的 docstring 里有字面量 `pagination={{ pageSize: N }}`，
 * 含进来会假红）。检测用正则 `/pagination=\{\s*\{/`（含空白变体，
 * 堵 `pagination={ { ... } }` 这类合法 JSX 的绕过）。
 * `pagination={false}`（弹窗内小表，属"不翻页"的另一语义）显式豁免，
 * 不进违规集合。
 *
 * ## 迁移理由分类
 *
 *   - admin 批量表（行数可控，改动风险低）→ 优先迁移
 *   - 大数据量服务端分页页 → 需同时接后端 limit/offset，另批
 *   - 弹窗/内嵌小表 → 评估是否该用 pagination={false}（另一语义）
 *
 * 计数由扫描脚本算准（2026-12-02 基线：38 个文件 / 44 处），勿手数。
 */
export const PAGINATION_BASELINE_ALLOWLIST: Readonly<Record<string, number>> = {
  // ── admin 批量表（行数可控，改动风险低）→ 优先迁移 ─────────────────
  "pages/AdminOrganizationsPage.tsx": 1, // admin 组织列表：client 分页，pageSize 20
  "pages/AdminRolesPage.tsx": 1, // admin 角色列表：client 分页，pageSize 20
  "pages/AdminToolsPage.tsx": 1, // admin 工具列表：client 分页，pageSize 20
  "pages/AdminUsersPage.tsx": 1, // admin 用户列表：client 分页，pageSize 20
  "pages/AgentRegistryPage.tsx": 1, // Agent 注册表：client 分页，pageSize 20
  "pages/DatasourcePage.tsx": 1, // 数据源列表：client 分页，pageSize 10
  "pages/EmbeddingProvidersPage.tsx": 1, // 嵌入供应商列表：client 分页，pageSize 10
  "pages/ModelConfigPage.tsx": 1, // 模型配置列表：client 分页，pageSize 10

  // ── 服务端分页（自带 current/pageSize/total/onChange，需接后端 total）→ 另批 ──
  "pages/AdminWikiConflictsPage.tsx": 1, // wiki 冲突：服务端分页（current/pageSize/total 自管）
  "pages/AdminWikiSuggestionsPage.tsx": 1, // wiki 建议：服务端分页（current/pageSize/total 自管）
  "pages/DataQualityReportListPage.tsx": 1, // 质量报表列表：服务端分页（current/pageSize/total 自管）
  "pages/ReportsPage.tsx": 1, // 报表：服务端分页（total 来自后端，pageSize 50）
  "pages/DataQualityRuleParamsPage.tsx": 1, // 规则参数：自管 pageSize state（pageSizeOptions 20/50/100/200/500，与模板档位不同）
  "pages/LineagePage.tsx": 1, // 血缘：自管 pageSize state（pageSizeOptions 20/50/100/200/500，与模板档位不同）
  "pages/DataQualityPage.tsx": 3, // 数据质量 3 处：规则主表（自管 pageSize state）+ 批量结果弹窗内表 + 评分表

  // ── 大数据量 / 特殊语义表 → 另批评估 ───────────────────────────────
  "pages/DataQualityReportComparePage.tsx": 1, // 报告对比页的规则对比表（同页维度对比表已用 pagination={false}）
  "pages/DataQualityReportCreatePage.tsx": 1, // 报告创建向导第 2 步的组合规则表：向导步骤语义
  "pages/DataQualityReportDetailPage.tsx": 1, // 报告详情内嵌的规则表：与详情同屏展示
  "pages/DataQualityReportPublicSharePage.tsx": 1, // 报告公开分享页：对外只读页，不套后台模板
  "pages/MilvusVectorsPage.tsx": 1, // Milvus 向量列表：showSizeChanger:false，行数大、服务端取数
  "pages/Neo4jGraphPage.tsx": 1, // Neo4j 图浏览：showSizeChanger:false，图数据量大、取数逻辑特殊
  "pages/ProcurementBindingsPage.tsx": 1, // 采购绑定列表：showSizeChanger:false，业务域列表
  "pages/ProcurementChasePage.tsx": 1, // 采购追踪列表：业务域列表
  "pages/ProcurementKnowledgePage.tsx": 1, // 采购知识列表：业务域列表
  "pages/ProcurementRfqPage.tsx": 1, // 采购询价列表：showSizeChanger:false，业务域列表
  "pages/UsagePage.tsx": 2, // 用量统计 2 处：会话列表 + 会话 token 用量表（口径各自不同）
  "pages/SemanticReleasePage.tsx": 2, // 语义发布 2 处：主表（服务端 current/total）+ 内嵌核对表
  "pages/AdminWikiCoveragePage.tsx": 1, // wiki 覆盖率：映射表（同页缺口表已用 pagination={false}）

  // ── 弹窗/卡片/向导内嵌小表 → 评估是否该用 pagination={false}（另一语义）──
  "pages/OntologyPage.tsx": 1, // 搜索弹窗内结果表 ⇒ 另一语义（应评估 pagination={false}，与 components/entity-mapping/BulkImportModal.tsx 同类）
  "components/entity-mapping/BulkImportModal.tsx": 2, // 实体映射批量导入弹窗内的两张表（预览 + 结果）：弹窗内联
  "components/localImport/PreviewStep.tsx": 2, // 本地导入向导预览步骤的两张表（classTable + joinTable）：向导步骤内联
  "components/localImport/RuleConfigStep.tsx": 1, // 本地导入向导规则配置步骤表：向导步骤内联
  "components/dq/RuleBatchStepPreview.tsx": 1, // 数据质量向导的批次预览表：向导步骤内联
  "components/chat/ChartRenderer.tsx": 1, // chat 卡片内的图表数据表：随消息内联渲染
  "components/chat/GraphTraversalCard.tsx": 1, // chat 卡片内的图遍历结果表：showSizeChanger:false，随消息内联渲染
  "components/copilot/PendingDeliveryResultCard.tsx": 1, // copilot 卡片内的待到货结果表：随消息内联渲染
  "components/graph/GraphTraversalPanel.tsx": 1, // 图遍历面板内的结果表：showSizeChanger:false，面板内联
  "components/ViolationSampleTable.tsx": 1, // 违规样本表：showSizeChanger:false，独立内嵌组件，非列表页
};
