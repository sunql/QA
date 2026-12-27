// 对话 / NL2SQL / 图表渲染相关类型（对齐后端 ChatRequest / ChatResponse）

// 多轮对话意图：query/new_query 全新查询，refine/follow_up 需上一轮查询状态，
// clarify 概念解释（不进 NL2SQL），chitchat 闲聊；define/map/metric 为本体治理指令
// （定义指标 / 映射属性 / 列举指标，Phase 2 接入）
export type IntentType =
  | "query"
  | "chitchat"
  | "refine"
  | "follow_up"
  | "new_query"
  | "clarify"
  | "define"
  | "map"
  | "metric"
  | "supplier_360"
  | "supplier_risk"
  | "graph_reasoning"
  | "agent_run";

// 图表类型：由后端决策引擎产出（规则优先，LLM 只在规则歧义时给语义标签）。
// ⚠️ 新增值必须同步 `src/utils/chartContract.ts` 的 VALID_CHART_TYPES，否则运行时校验会把
// 它降级为 null（静默不渲染）。
// - `kpi` 不是 ECharts 图表：chartOption 是 `{kpi: {label, value, unit, delta}}`，
//   由 KpiCard 渲染（不是 ReactECharts）。
export type ChartType =
  | "table"
  | "bar"
  | "hbar"
  | "pie"
  | "donut"
  | "line"
  | "scatter"
  | "heatmap"
  | "kpi"
  | "combo"
  | "waterfall";

// 可视化输出策略（Task 7）：图之外的明细表负载。后端只在 TABLE 图型附带一份
// 原始明细表（columns + rows），其余图型为 null/absent。由 chartContract 收窄。
export interface TablePayload {
  columns: string[];
  rows: Record<string, unknown>[];
  // 仅当后端命中行数上限时存在（absent 时不归一成 false）
  truncated?: boolean;
  // 原始列名 → 表头显示名（可含单位）。缺键 = 回落原始列名；旧消息无此键。
  columnLabels?: Record<string, string>;
}

// 可视化输出策略（Task 7）：「为什么画这个图」的判断依据。code 为后端 ruleId
// （21 个之一，但后端可先发新 code，前端**不内置白名单**）；params 只放插值变量
// （rows 数字 / kind 字符串），文案在前端 i18n。由 chartContract 收窄。
export interface VisualRationale {
  code: string;
  params: Record<string, unknown>;
}

// 后端从问题中抽取的结构化查询实体（best-effort，任一字段可为空）
export interface ExtractedEntities {
  dimension?: string | null;
  metric?: string | null;
  chartType?: ChartType | null;
}

// ReAct 查询计划（对齐后端 QueryPlan.to_dict()）
export interface AggregationSpec {
  function: string;
  property: string;
  alias?: string | null;
  // 派生指标表达式（如占比：SUM(数量) / SUM(SUM(数量)) OVER ()）；存在时优先展示
  formula?: string | null;
}

export interface JoinSpec {
  sourceClass: string;
  targetClass: string;
  columns: string[];
}

export interface SortSpec {
  property: string;
  direction: "asc" | "desc";
}

export interface QueryPlan {
  target: string;
  selectedClasses: string[];
  selectedProperties: string[];
  conditions: string[];
  aggregations: AggregationSpec[];
  groupBy: string[];
  joins: JoinSpec[];
  sortBy: SortSpec[];
  rowLimit: number | null;
  // LLM 对问题的一句话理解（含术语→本体概念映射）；缺省为空
  interpretation?: string | null;
}

// 历史消息（客户端回传最近若干轮）
export interface HistoryMessage {
  role: "user" | "assistant";
  content: string;
}

// 相似历史问法（对齐后端 SimilarQuery，输入联想用）
export interface SimilarQuery {
  question: string;
  sql?: string | null;
  similarity: number;
}

// 发送消息请求
export interface ChatRequest {
  sessionId: string;
  question: string;
  datasourceId: number;
  history: HistoryMessage[];
  // 指定使用的模型 ID；undefined/null 表示自动路由
  modelId?: number | null;
  // 用户显式指定的图表类型；undefined/null 表示由系统按数据形状自动推荐
  chartType?: ChartType | null;
}

// 多步查询单个子步骤结果（对齐后端 StepResultRead，非流式响应 steps 数组项）
export interface StepResultRead {
  stepIndex: number;
  description: string;
  subQuestion: string;
  sql?: string | null;
  data?: Record<string, unknown>[] | null;
  summary?: string | null;
  error?: string | null;
  // 每步自己的图（决策引擎按该步的 columns/data/plan 各出一张；失败步骤为 null）
  chartType?: ChartType | null;
  chartOption?: Record<string, unknown> | null;
  // 每步的明细表负载 + 判断依据（0107；失败步骤为 null）
  tableOption?: TablePayload | null;
  visualRationale?: VisualRationale | null;
  // 每步的 NL2SQL 查询计划（供前端 QueryPlanCard 渲染）
  queryPlan?: QueryPlan | null;
}

// 多步子步骤的运行时状态（前端聚合，随流式事件推进）
export type StepStatus = "pending" | "running" | "done" | "error" | "compressed";

// 单个多步子步骤（含前端维护的状态与回填结果）
export interface MultiStepStep {
  stepIndex: number;
  description: string;
  subQuestion: string;
  // 汇总步骤不执行 SQL，仅产生最终对比结论
  aggregationOnly: boolean;
  status: StepStatus;
  sql?: string | null;
  summary?: string | null;
  error?: string | null;
  // 每步自己的图（多步每步出图）：由 step_result / 非流式 steps 回填
  chartType?: ChartType | null;
  chartOption?: Record<string, unknown> | null;
  // 每步的明细表负载 + 判断依据（0107）：由 step_result / 非流式 steps 回填
  tableOption?: TablePayload | null;
  visualRationale?: VisualRationale | null;
  // 每步的 NL2SQL 查询计划（供前端 QueryPlanCard 渲染）
  queryPlan?: QueryPlan | null;
  // 该步所属 run 的 id（multi_step_plan 事件盖章）；单步路径不落库 ⇒ undefined，
  // 也因此没有续跑按钮。
  runId?: string;
  // 被上下文压缩的步：徽章展示原始行数 → 保留行数（step_compressed 事件回填）
  originalRows?: number;
  compressedRows?: number;
}
// L4 执行轨迹单步（2026-10-31）：只含摘要，不含工具结果原文。
// status=ok 表示工具成功返回；status=error 时 error 字段带截断后的错误摘要。
export interface AgentTraceStep {
  index: number;
  iteration: number;
  tool: string;
  status: "ok" | "error";
  elapsedMs: number;
  args: Record<string, unknown>;
  resultSummary: Record<string, unknown>;
  error?: string;
}

// L4 执行轨迹快照（事后卡片）：后端 buildTrace 产出的完整结构。
// status 只可能来自 L4 loop 的终止原因 answered / max_iterations ——
// error 与 L2 降级路径不产轨迹（决策 4），故前端不建模这两种。
export interface AgentTrace {
  kind: "l4_agent_trace";
  status: "answered" | "max_iterations";
  iterations: number;
  totalMs: number;
  stepCount: number;
  steps: AgentTraceStep[];
  truncated?: boolean;
}

export interface AgentSuggestion {
  recommendedAgentCode: string;
  confidence: number;
  reason: string;
}

// 多步最终报告的分块（2026-10-31）：text 块是 Markdown 正文，chart 块只带
// stepIndex，图负载复用 steps[stepIndex]（不重复下发）。
export type ReportBlock =
  | { kind: "text"; content: string }
  | { kind: "chart"; stepIndex: number; title?: string | null };

// 后端对话响应（chartOption 为 ECharts option JSON）
export interface ChatResponse {
  answer: string;
  intent: IntentType;
  sql?: string | null;
  chartType?: ChartType | null;
  chartOption?: Record<string, unknown> | null;
  // 明细表负载 + 判断依据（0107）：仅单步查询路径填值；多步顶层为 null
  tableOption?: TablePayload | null;
  visualRationale?: VisualRationale | null;
  data?: Record<string, unknown>[] | null;
  // ReAct 第一阶段生成并校验通过的查询计划（前端可折叠展示）
  queryPlan?: QueryPlan | null;
  tokensUsed: number;
  cost: number;
  // 实际服务于本次回答的大模型名称（闲聊/领域命令为 null）
  modelName?: string | null;
  // 从问题中抽取的查询实体（仅查询意图返回，其余为 null）
  extractedEntities?: ExtractedEntities | null;
  // P1-01 执行号（与证据链同一把号）：反馈入口据此把「一条回答」与「它的执行」对上。
  // **本轮无数据执行时为 null**（闲聊 / 定义 / 澄清等零执行意图）。
  executionId?: string | null;
  // CHAT-01 V1.5.2：真实运行卡片载荷（A1 契约，`chat01-card/v2`）或运行读模型。
  // 两者都可缺省（旧后端/样本）；缺省时前端按旧消息降级路径处理。
  answerCard?: unknown;
  applicationRun?: unknown;
  // CHAT-02 V1.5.2：分析目标（`chat02-target/v1`；KPI 回答可下钻时给出）
  analysisTarget?: AnalysisTargetPayload | null;
  // 会话亲和性（Phase 7）：解锁/闲聊/领域命令时为 null
  affinityStatus?: AffinityStatus | null;
  // 多步查询各子步骤结果（仅 intent=multi_step 时填充；单步查询为 null）
  steps?: StepResultRead[] | null;
  // 多步报告分块（仅多步聚合/降级收尾；其余意图为 null/缺省）
  reportSections?: ReportBlock[] | null;
  // L4 执行轨迹（2026-10-31）：仅 L4 命中且有工具调用时非 null
  agentTrace?: AgentTrace | null;
  // Phase 1.4：目标表的可信度 badge 列表（顺序对齐 queryPlan.selectedClasses）；
  // 无 selectedClasses / DQ 服务降级时为 null
  dataQuality?: DataQualityBadge[] | null;
  // 类召回诊断（2026-09-16）：截断/降级时前端提示；其余意图为 null
  classRecall?: ClassRecallInfo | null;
  // Phase 5.3：供应商 360° ADS 视图（仅 intent=supplier_360 时填充；其余为 null）。
  // 由 MessageItem 按字段存在性路由到 Supplier360Card 渲染。
  supplier360?: import("./supplier").Supplier360Read | null;
  // Phase 5.4：供应商风险 Agent（仅 intent=supplier_risk 时填充；其余为 null）。
  // 由 MessageItem 按字段存在性路由到 SupplierRiskCard 渲染。
  supplierRisk?: import("./supplierRisk").SupplierRiskRead | null;
  // Phase 6.3：知识图谱多跳推理（仅 intent=graph_reasoning 时填充；其余为 null）。
  // 由 MessageItem 按字段存在性路由到 GraphTraversalCard 渲染。
  graphTraversal?: import("./graphTraversal").GraphTraversalRead | null;
  // Phase 6.4：Agent 运行时执行结果（仅 intent=agent_run 时填充；其余为 null）。
  // 由 MessageItem 按字段存在性路由到 AgentResponseCard 渲染（tool 名决定内嵌卡片）。
  agentRun?: import("./agentRuntime").AgentRunRead | null;
  // Phase 7 G4：未指名 Agent 语义路由建议卡片（仅中置信命中时填充；高置信直接
  // intent=agent_run，低置信为 null）。由 MessageItem 按字段存在性路由到
  // SuggestedAgentCard 渲染。
  suggestedAgent?: AgentSuggestion | null;
  // v3.1 B6（M7）：「可能原因」假设（仅触发词表 + 本轮有数据时填充；
  // 流式路径经 GET /chat/sessions/{id}/hypotheses 回填）
  hypotheses?: HypothesisView[] | null;
}

// 会话亲和性状态：前 N 轮锁定模型 + 剩余轮数（解锁时为 null）
export interface AffinityStatus {
  lockedModel: string;
  remainingTurns: number;
}

// 数据质量可信度 badge（Phase 1.4）：每张 selectedClass 对应一条
// 后端 Decimal → string 已转换；evaluated=false 表示该表从未评估过
export interface DataQualityBadge {
  targetTable: string;
  overallScore: string | null;
  evaluatedAt: string | null;
  rulesCount: number | null;
  evaluated: boolean;
}

// 类召回诊断（2026-09-16）：仅 QUERY/NEW_QUERY/multi_step 填充。
// truncated/fallback 时前端向用户提示（避免"看起来正常但 schema 缺表"）。
// 语义见 Harness/wiki/nl2sql-engine.md「类召回窗口与规模化风险」。
export interface ClassRecallInfo {
  // rescue：向量命中给不出可用类时由关键词锚定接管选表（2026-11-19 Gap B）。
  mode: "recall" | "expanded" | "fallback" | "rescue";
  hitCount: number;
  classCount: number;
  truncated: boolean;
  // 跨源过滤披露（2026-11-19 召回数据源过滤批次）：
  // datasourceFiltered = 本次因数据源不匹配而过滤掉的跨源表数。
  datasourceFiltered?: number;
  // 三态：null/undefined = 已过滤；"no_datasource" = 未选数据源跳过；
  // "no_cache" = 数据源目录缺失 fail-open。
  datasourceFilterSkipped?: string | null;
  // 关键词锚定补进来的类数。
  anchoredCount?: number;
}

// v3.1 B6（M7 Hypothesis Hook）：「可能原因」假设（后端 HypothesisRead 对齐）
// verificationSql 只读展示：「验证」按钮把它作为用户问题重新走既有 QUERY 链路
export interface HypothesisView {
  id: number;
  statement: string;
  driver: string | null;
  verificationSql: string;
  turnQuestion: string | null;
  createdTime: string | null;
  // P1-5：自动验证状态（用户点「验证」按钮后由后端落库）
  verificationStatus?: string | null;
  supportCount?: number | null;
  rowsSample?: Record<string, unknown>[] | null;
}

// CHAT-02 V1.5.2：分析目标协议载荷（`chat02-target/v1`）
// 同步响应 / SSE done / 历史消息三处同形；缺目标时给 unavailableReason（可诊断）。
export interface AnalysisTargetPayload {
  protocolVersion?: string;
  source?: string | null;
  objectCode?: string | null;
  metricCode?: string | null;
  runId?: string | null;
  executionId?: string | null;
  /** 触发本次运行的问题原文（下钻 / 收藏 / 报告回显用；缺省则回退对象码）。 */
  question?: string | null;
  filters?: Record<string, unknown> | null;
  authorizationScope?: Record<string, unknown> | null;
  snapshot?: Record<string, unknown> | null;
  unavailableReason?: string | null;
}

// 前端消息（后端响应 + UI 状态）
export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: number;
  sql?: string | null;
  chartType?: ChartType | null;
  chartOption?: Record<string, unknown> | null;
  // 收窄后的明细表负载 + 判断依据（0107）：实时路径由 chart 事件回填，多步汇总
  // 由 done 帧回填（SUMMARY_TEXT_ONLY），历史回放由 toChatMessage 收窄 raw JSON
  tableOption?: TablePayload | null;
  visualRationale?: VisualRationale | null;
  data?: Record<string, unknown>[] | null;
  // ReAct 查询计划（非流式响应回填；流式期间隐藏展示）
  queryPlan?: QueryPlan | null;
  tokensUsed?: number;
  cost?: number;
  // P1-01 执行号（done 事件回填）：反馈入口用它把反馈关联到**原执行**。
  // 本轮无数据执行时为 null ⇒ 前端不显示反馈入口（挂不上去）。
  executionId?: string | null;
  // CHAT-01 V1.5.2：真实运行卡片 / 运行读模型（A1 响应字段；缺省 = 旧消息/样本）。
  answerCard?: unknown;
  applicationRun?: unknown;
  // 实际服务于本次回答的大模型名称（done 事件回填）
  modelName?: string;
  // N4 qwen 续跑：该消息首发时使用的 modelId（sendMessage 时从 dto.modelId 拷）
  originalModelId?: number;
  isError?: boolean;
  // 错误细分类型（P2-1 error 事件回填；系统边界原始字符串）。渲染前一律过
  // MessageItem 的白名单，未知值只显示通用错误，不透传原文。
  errorType?: string | null;
  // 意图（meta 事件回填）
  intent?: IntentType;
  // 从问题中抽取的查询实体（仅查询意图回填）
  extractedEntities?: ExtractedEntities | null;
  // 流式输出中：占位消息正在接收 token（UI 显示打字光标）
  isStreaming?: boolean;
  // H4 断连兜底：该 assistant 行是客户端断连后由服务端补写的（content 可能不完整）
  interrupted?: boolean;
  // F2 KPI 数据源不一致警告 code（meta 帧回填）；用于选 i18n 键，不存后端中文原文
  kpiDatasourceCode?: string | null;
  // 续跑请求失败的原因（独立字段，不覆盖 content）——续跑失败必须保留原正文与
  // 多步计划卡，否则用户既看不到原来的回答、也失去了再点一次续跑的入口。
  // 由 MessageItem 渲染成卡片上方的 error banner；下次续跑时清空。
  resumeError?: string | null;
  // NL2SQL 校验失败的具体差异（error 事件透传 detail）
  errorDetail?: string | null;
  // P1-3：流式绑定——placeholder 时立即分配（UUID）；重发时旧 id 标 aborted
  assistantMessageId?: string;
  // P1-3：被新会话/重发取消
  aborted?: boolean;
  // 会话亲和性状态（done 事件回填；解锁时为 null/undefined）
  affinityStatus?: AffinityStatus | null;
  // 多步子步骤列表（multi_step_plan 事件建立，随 step_plan/step_result 推进状态）
  steps?: MultiStepStep[];
  // 多步报告分块：done 帧 / 非流式响应 / 历史回放回填；缺省走旧纯 Markdown 渲染
  reportSections?: ReportBlock[];
  // L4 执行轨迹卡（agent_trace 帧 / 非流式响应 / 历史回放回填；缺省不出卡）
  agentTrace?: AgentTrace | null;
  // 本轮端到端耗时（毫秒）：done 帧 `latency_ms` 回填，供计划卡摘要显示。
  // 历史回放没有时长 ⇒ 缺省（不伪造）。
  elapsedMs?: number;
  // 当前正在执行的步骤序号（step_plan 事件回填）
  currentStepIndex?: number;
  // Phase 1.4：目标表可信度 badge（流式 data_quality 事件回填，可与 queryPlan 一起展示）
  dataQuality?: DataQualityBadge[] | null;
  // Phase 5.3：供应商 360° 完整对象（仅 intent=supplier_360 时回填，其余 undefined）
  supplier360?: import("./supplier").Supplier360Read | null;
  // Phase 5.4：供应商风险 Agent 完整对象（仅 intent=supplier_risk 时回填）
  supplierRisk?: import("./supplierRisk").SupplierRiskRead | null;
  // Phase 6.3：知识图谱多跳推理完整对象（仅 intent=graph_reasoning 时回填）
  graphTraversal?: import("./graphTraversal").GraphTraversalRead | null;
  // Phase 6.4：Agent 运行时执行结果完整对象（仅 intent=agent_run 时回填）
  agentRun?: import("./agentRuntime").AgentRunRead | null;
  // Phase 7 G4：未指名 Agent 语义路由建议卡片（仅中置信命中时回填，其余 undefined）
  suggestedAgent?: AgentSuggestion | null;
  // CHAT-02 V1.5.2：明细下钻目标（服务端 `chat02-target/v1`；同步 / done / 历史
  // 同一形状）。**缺省就没有下钻入口**（不猜对象、不做空壳按钮）；带
  // unavailableReason ⇒ 显示「无法下钻」原因。
  analysisTarget?: AnalysisTargetPayload | null;
  // 后端 SessionMessage 主键（PDF 单条导出按钮的渲染条件）。
  // 历史回放（toChatMessage）会回填；实时发送的消息仍为 undefined ——
  // chatStore 尚未在 sendMessage 完成后回填实时 db id，故实时轮次只有全局导出。
  dbMessageId?: number;
  // Phase 5.6：知识问答引用列表（citations 事件回填；document_name 由后端 hydration 补全）
  citations?: import("./document").DocQaCitation[] | null;
  // 类召回诊断（class_recall 事件回填；truncated/fallback 时 MessageItem 渲染提示）
  classRecall?: ClassRecallInfo | null;
  // v3.1 B6（M7）：「可能原因」假设（流式结束后由 chatStore 拉 GET 端点回填）
  hypotheses?: HypothesisView[] | null;
}
