import { memo } from "react";
import { Alert, Button, Card, Collapse, Space, Tag, Typography } from "antd";
import { FilePdfOutlined } from "@ant-design/icons";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import AgentTraceCard from "./AgentTraceCard";
import QueryPlanCard from "./QueryPlanCard";
import MultiStepPlanCard from "./MultiStepPlanCard";
import SqlPreview from "./SqlPreview";
import ChartRenderer from "./ChartRenderer";
import ChartSkeleton from "./ChartSkeleton";
import TermDictionaryButton from "./TermDictionaryButton";
import Supplier360Card from "./Supplier360Card";
import SupplierRiskCard from "./SupplierRiskCard";
import GraphTraversalCard from "./GraphTraversalCard";
import AgentResponseCard from "./AgentResponseCard";
import SuggestedAgentCard from "./SuggestedAgentCard";
import HypothesisPanel from "./HypothesisPanel";
import AnswerCard from "./answer/AnswerCard";
import { answerCardFromChatMessage } from "../../utils/answerCardMessage";
import { analysisTargetFromChatMessage } from "../../utils/analysisTarget";
import { fetchDocumentSource } from "../../api/document";
import type { ChatMessage, MultiStepStep } from "../../types/chat";
import type { AnswerEvidence } from "../../types/answerCard";
import { useTranslation } from "../../i18n";
import { visualRationaleText } from "../../utils/visualRationale";
import { useChatStore } from "../../stores/chatStore";
import { useThemeStore } from "../../stores/themeStore";
import { DARK_TOKEN, LIGHT_TOKEN } from "../../theme/tokens";

// F2：KPI 警告 code → i18n 键映射表（白名单制：只有表里有的 code 才渲染，
// 未知 code 直接不渲染——否则 t() 会把裸 key 原样打到界面上，
// 因为 i18n.ts 的 missingKeyHandler 只在 DEV 打 warn，并不抑制 key 回显）
const KPI_WARNING_I18N_KEYS = Object.freeze({
  KPI_DATASOURCE_MISMATCH: "multiStep.KPI_DATASOURCE_MISMATCH",
} as const);

// P2-1：errorType → 差异化提示（白名单制）。只列「用户能采取动作」的类别；
// domain / llm / internal 的正文已面向用户，不再追加。未知值一律不渲染。
const ERROR_TYPE_HINT_KEYS = Object.freeze({
  permission: "messageItem.errorHints.permission",
  provider_transient: "messageItem.errorHints.providerTransient",
  provider_protocol: "messageItem.errorHints.providerProtocol",
  query_timeout: "messageItem.errorHints.queryTimeout",
  db_connectivity: "messageItem.errorHints.dbConnectivity",
  sql_syntax: "messageItem.errorHints.sqlSyntax",
  schema_reference: "messageItem.errorHints.schemaReference",
} as const);

function errorTypeHintKey(errorType: string | null | undefined): string | null {
  if (!errorType) return null;
  // 必须用 hasOwnProperty 而非下标 + ??：errorType 是系统边界字符串，
  // "constructor"/"toString"/"__proto__" 会命中原型链上的继承值，绕过白名单。
  return Object.prototype.hasOwnProperty.call(ERROR_TYPE_HINT_KEYS, errorType)
    ? ERROR_TYPE_HINT_KEYS[errorType as keyof typeof ERROR_TYPE_HINT_KEYS]
    : null;
}

/** 分节报告里的一个图块：负载从 steps[stepIndex] 取（不重复下发），取不到整块跳过。 */
function ReportChartBlock({ step }: { step?: MultiStepStep }) {
  if (!step?.chartType) return null;
  return (
    <div style={{ marginTop: 8 }}>
      <ChartRenderer
        chartType={step.chartType}
        chartOption={step.chartOption}
        tableOption={step.tableOption}
        visualRationale={step.visualRationale}
      />
    </div>
  );
}

const { Paragraph, Text } = Typography;

/** blob URL 延迟回收窗口（与 DocumentsPage.handleOpenSource 同口径）。 */
const BLOB_REVOKE_DELAY_MS = 60_000;

/**
 * 打开引用原件（**重新鉴权**）。
 *
 * ⚠️ 卡片上只展示引用的标识，正文要**当场重新取**才出现：
 * 撤权后端点 403 ⇒ 抛错 ⇒ 证据区显示「已失权」且**不显示任何摘要**。
 */
async function openCitationEvidence(item: AnswerEvidence): Promise<void> {
  if (!item.handle) return;
  // 版本锚点只传数值主键；真实快照的版本可能是字符串标签（如 v1）⇒ 不传
  // 错类型，卡片上仍展示「版本 v1」标签。
  const versionId = typeof item.versionId === "number" ? item.versionId : undefined;
  const { url, revoke } = await fetchDocumentSource(item.handle, "inline", versionId);
  const opened = window.open(url, "_blank", "noopener");
  if (!opened) {
    // 弹窗被拦 ⇒ 退化下载（文件名用后端返回的，不硬编码）
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "source";
    anchor.click();
  }
  window.setTimeout(revoke, BLOB_REVOKE_DELAY_MS);
}

interface MessageItemProps {
  message: ChatMessage;
  /** PDF 导出进行中（控制单条按钮 disabled 状态）。 */
  exporting?: boolean;
  /** 单条问答导出回调：参数是 message.dbMessageId（后端 SessionMessage 主键）。
   *  仅当 message.dbMessageId 已回填时 MessageItem 才会渲染入口按钮。 */
  onExportSingleTurn?: (dbMessageId: number) => void;
  /** v3.1 B6（M7）：「验证」假设回调——把 verificationSql 作为用户问题走既有发送链路。 */
  onVerifyHypothesis?: (verificationSql: string) => void;
  /** 失败回答的重试回调（原地重发，一次重试只出现一张卡片）。 */
  onRetry?: () => void;
}

function MessageItem({
  message,
  exporting = false,
  onExportSingleTurn,
  onVerifyHypothesis,
  onRetry,
}: MessageItemProps) {
  const { t } = useTranslation();
  // 续跑入口：store 的 resumeRun 与首发共用同一套 SSE handler；
  // loading 用作续跑按钮的禁用位，流式进行中防重复点击（R5）。
  const resumeRun = useChatStore((s) => s.resumeRun);
  const loading = useChatStore((s) => s.loading);
  const selectedModelId = useChatStore((s) => s.selectedModelId);
  const isUser = message.role === "user";
  // 回答卡片（CHAT-01）：只呈现服务端已有的东西（指标 / 范围 / 证据 / 执行号）。
  // 没有任何可展示内容 ⇒ null ⇒ 旧纯文本消息保持原样（不套一层空卡）。
  const answerCard = answerCardFromChatMessage(message);
  // CHAT-02 V1.5.2：分析目标（服务端 analysisTarget > A1/A2 运行契约派生；
  // 缺目标给诊断原因，不猜默认对象）。
  const analysisTarget = analysisTargetFromChatMessage(message);
  const isDark = useThemeStore((state) => state.isDark);
  const chatToken = isDark ? DARK_TOKEN : LIGHT_TOKEN;

  if (isUser) {
    return (
      <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 12 }}>
        <Card size="small" style={{ maxWidth: "95%", background: chatToken.colorChatUserBg }}>
          <Paragraph style={{ margin: 0, whiteSpace: "pre-wrap" }}>{message.content}</Paragraph>
        </Card>
      </div>
    );
  }

  // 流式门控：chart SSE 事件先于答案 token 到达。流式中且正文尚无任何 token 时
  // 不渲染图表（空气泡里先蹦出整张图），改出骨架；非流式（历史回放/降级形态）
  // 直接渲染。中止/完成会把 isStreaming 置 false，骨架必收敛。
  const chartReady =
    Boolean(message.chartType) && (!message.isStreaming || message.content.trim().length > 0);

  // 消息级 rationale（Task 8）：多步汇总走这条（SUMMARY_TEXT_ONLY，无顶层图）。
  // 单步的 rationale 随 chartType 交给 ChartRenderer 渲染，这里跳过避免重复。
  const messageRationale =
    !message.chartType && message.visualRationale
      ? visualRationaleText(message.visualRationale, t)
      : null;

  return (
    <div style={{ display: "flex", justifyContent: "flex-start", marginBottom: 12 }}>
      <Card size="small" style={{ maxWidth: "95%", background: chatToken.colorChatAssistantBg }}>
        {message.isError ? (
          <>
            <Alert type="error" showIcon message={message.content} />
            {/* P2-1：细分错误类型给出可操作的下一步；白名单外的类型不渲染。 */}
            {(() => {
              const hintKey = errorTypeHintKey(message.errorType);
              return hintKey ? (
                <div style={{ marginTop: 8 }}>
                  <Text type="secondary">{t(hintKey)}</Text>
                </div>
              ) : null;
            })()}
            {message.errorDetail ? (
              <div style={{ marginTop: 8 }}>
                <Collapse
                  size="small"
                  items={[
                    {
                      key: "detail",
                      label: t("messageItem.validationDetail"),
                      children: (
                        <Paragraph style={{ margin: 0, whiteSpace: "pre-wrap" }}>
                          {message.errorDetail}
                        </Paragraph>
                      ),
                    },
                  ]}
                />
              </div>
            ) : null}
            {onRetry ? (
              <div style={{ marginTop: 8 }}>
                <Button
                  size="small"
                  data-testid="message-retry"
                  onClick={onRetry}
                >
                  {t("messageItem.retry")}
                </Button>
              </div>
            ) : null}
            <div style={{ marginTop: 8 }}>
              <TermDictionaryButton />
            </div>
          </>
        ) : (
          <div>
            {/* 类召回诊断（2026-09-16）：截断/降级时提示，避免"看起来正常但 schema 缺表"的静默失败 */}
            {message.classRecall &&
            (message.classRecall.truncated ||
              message.classRecall.mode === "fallback" ||
              message.classRecall.mode === "rescue") ? (
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 8 }}
                message={
                  message.classRecall.mode === "fallback"
                    ? t("messageItem.classRecallFallback")
                    : message.classRecall.mode === "rescue"
                      ? t("messageItem.classRecallRescue", {
                          // 避开 i18next 保留变量 count（会触发复数 key 解析）
                          total: message.classRecall.anchoredCount ?? 0,
                        })
                      : t("messageItem.classRecallTruncated", {
                          total: message.classRecall.classCount,
                        })
                }
              />
            ) : null}
            {/* 类召回披露（2026-11-19 召回数据源过滤+关键词锚定批次）：
                跨源过滤 / 过滤跳过 / 关键词锚定——info 级，与上方 warning 级诊断并存。 */}
            {message.classRecall &&
            ((message.classRecall.datasourceFiltered ?? 0) > 0 ||
              Boolean(message.classRecall.datasourceFilterSkipped) ||
              (message.classRecall.anchoredCount ?? 0) > 0) ? (
              <Alert
                type="info"
                showIcon
                style={{ marginBottom: 8 }}
                message={
                  (message.classRecall.datasourceFiltered ?? 0) > 0
                    ? t("messageItem.classRecallDatasourceFiltered", {
                        total: message.classRecall.datasourceFiltered ?? 0,
                      })
                    : message.classRecall.datasourceFilterSkipped
                      ? t("messageItem.classRecallDatasourceSkipped")
                      : t("messageItem.classRecallAnchored", {
                          total: message.classRecall.anchoredCount ?? 0,
                        })
                }
              />
            ) : null}
            {/* F2：KPI 数据源不一致警告——KPI 答案本身有效，仅提示用户注意。
                白名单制：code 不在映射表里则不渲染（不冒泡裸 key，不 fallback）。 */}
            {message.kpiDatasourceCode && message.kpiDatasourceCode in KPI_WARNING_I18N_KEYS ? (
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 8 }}
                message={t(KPI_WARNING_I18N_KEYS[message.kpiDatasourceCode as keyof typeof KPI_WARNING_I18N_KEYS])}
              />
            ) : null}
            {/* 续跑失败：横幅（不是 isError）——保留原正文与多步计划卡，
                用户能看清上次问出了什么，也能再点一次续跑。 */}
            {message.resumeError ? (
              <Alert
                type="error"
                showIcon
                style={{ marginBottom: 8 }}
                message={t("multiStep.resumeFailed", { message: message.resumeError })}
              />
            ) : null}
            {/* H4 断连兜底：内容可能是半截回答（服务端已按 interrupted 标记），必须说清楚 */}
            {message.interrupted ? (
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 8 }}
                message={t("messageItem.interrupted")}
              />
            ) : null}
            {message.isStreaming ? (
              // 流式期间行高与 markdown 渲染对齐（1.7），完成后切换渲染无视觉跳动（审查 LOW-2）
              <Paragraph style={{ margin: 0, whiteSpace: "pre-wrap", lineHeight: 1.7 }}>
                {message.content}
                <span className="typing-cursor" aria-label={t("messageItem.typing")} />
              </Paragraph>
            ) : message.reportSections?.length ? (
              // 2026-10-31：多步报告按「正文 → 该步图 → 下一节」渲染；图负载复用
              // message.steps，缺失时跳过该块（老消息/半截数据不崩）。
              <div className="markdown-body">
                {message.reportSections.map((block, index) =>
                  block.kind === "text" ? (
                    <ReactMarkdown key={`text-${index}`} remarkPlugins={[remarkGfm]}>
                      {block.content}
                    </ReactMarkdown>
                  ) : (
                    <ReportChartBlock
                      key={`chart-${index}`}
                      step={message.steps?.find((step) => step.stepIndex === block.stepIndex)}
                    />
                  )
                )}
              </div>
            ) : (
              <div className="markdown-body">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
              </div>
            )}
            {/* 卡片固定阅读顺序：执行轨迹（2026-10-31）→ 分析计划 → 查询计划 → SQL。
                单步/L4 问题多张卡同时出现，顺序必须与流式事件到达顺序解耦：
                轨迹是「怎么查的」，先于「查什么（计划）」与「查到了什么（SQL）」。 */}
            {message.agentTrace && message.agentTrace.steps.length ? (
              <div style={{ marginTop: 8 }}>
                <AgentTraceCard trace={message.agentTrace} />
              </div>
            ) : null}
            {message.steps && message.steps.length ? (
              <div style={{ marginTop: 8 }}>
                <MultiStepPlanCard
                  steps={message.steps}
                  currentStepIndex={message.currentStepIndex}
                  elapsedMs={message.elapsedMs}
                  originalModelId={message.originalModelId ?? selectedModelId ?? 0}
                  onResume={(runId, fromStepIndex, modelId) =>
                    resumeRun(runId, fromStepIndex, message.id, modelId)
                  }
                  disabled={loading}
                />
              </div>
            ) : null}
            {message.queryPlan && !message.isStreaming ? (
              <div style={{ marginTop: 8 }}>
                <QueryPlanCard plan={message.queryPlan} dataQuality={message.dataQuality ?? null} />
              </div>
            ) : null}
            {message.sql ? (
              <div style={{ marginTop: 8 }}>
                <SqlPreview sql={message.sql} />
              </div>
            ) : null}
            {/* 渲染门只看 chartType：`kpi` 这类非 ECharts 类型（指标卡）没有 ECharts
                option 语义，用 `chartOption` 兜门会把它们挡掉。有没有内容由
                ChartRenderer 自己判（无负载/无 option 时它返回 null）。
                流式中正文为空时先出骨架（chartReady 门控，见上方注释）。 */}
            {message.chartType ? (
              <div style={{ marginTop: 8 }}>
                {chartReady ? (
                  <ChartRenderer
                    chartType={message.chartType}
                    chartOption={message.chartOption}
                    data={message.data}
                    tableOption={message.tableOption}
                    visualRationale={message.visualRationale}
                  />
                ) : (
                  <ChartSkeleton />
                )}
              </div>
            ) : null}
            {/* Task 8：消息级 rationale（多步汇总 SUMMARY_TEXT_ONLY）。单步的 rationale
                已随 chartType 走 ChartRenderer 渲染，这里只在无顶层图时兜底渲染，
                避免同一依据画两行。 */}
            {messageRationale ? (
              <Typography.Text type="secondary" style={{ display: "block", marginTop: 8, fontSize: 12 }}>
                {messageRationale}
              </Typography.Text>
            ) : null}
            {/* Phase 5.3：供应商 360° ADS 视图卡片（仅 intent=supplier_360 + 命中 supplier_key 时回填）。
                按字段存在性路由，不依赖 message.intent 兜底（意图可能是 chitchat/clarify 等其他）。 */}
            {message.supplier360 ? (
              <div style={{ marginTop: 8 }}>
                <Supplier360Card data={message.supplier360} />
              </div>
            ) : null}
            {/* Phase 5.4：供应商风险 Agent 卡片（仅 intent=supplier_risk + 命中 supplier_key 时回填） */}
            {message.supplierRisk ? (
              <div style={{ marginTop: 8 }}>
                <SupplierRiskCard data={message.supplierRisk} />
              </div>
            ) : null}
            {/* Phase 6.3：知识图谱多跳推理卡片（仅 intent=graph_reasoning + 命中起点时回填） */}
            {message.graphTraversal ? (
              <div style={{ marginTop: 8 }}>
                <GraphTraversalCard data={message.graphTraversal} />
              </div>
            ) : null}
            {/* Phase 6.4：Agent 运行时响应卡片（仅 intent=agent_run + 运行时成功时回填） */}
            {message.agentRun ? (
              <div style={{ marginTop: 8 }}>
                <AgentResponseCard data={message.agentRun} />
              </div>
            ) : null}
            {/* Phase 7 G4：未指名 Agent 语义路由建议卡片（中置信命中时随查询响应回填） */}
            {message.suggestedAgent ? (
              <div style={{ marginTop: 8 }}>
                <SuggestedAgentCard data={message.suggestedAgent} />
              </div>
            ) : null}
            {/* 回答卡片（CHAT-01）：证据分区 + 反馈入口（关联执行号）。
                结论正文与图表仍由上面的既有渲染负责，避免同一段内容出现两次。 */}
            {answerCard ? (
              <div style={{ marginTop: 8 }}>
                <AnswerCard
                  card={answerCard}
                  onOpenEvidence={(item: AnswerEvidence) => openCitationEvidence(item)}
                  drilldownTarget={analysisTarget.target}
                  drilldownUnavailableReason={analysisTarget.unavailableReason}
                />
              </div>
            ) : null}
            {/* v3.1 B6（M7）：「可能原因」区块（有假设才渲染，无假设整块隐藏） */}
            {message.hypotheses && message.hypotheses.length && onVerifyHypothesis ? (
              <HypothesisPanel
                hypotheses={message.hypotheses}
                onVerify={onVerifyHypothesis}
              />
            ) : null}
            {message.tokensUsed !== undefined ||
            message.cost !== undefined ||
            message.modelName ||
            message.affinityStatus ? (
              <Space style={{ marginTop: 8 }} size={4} wrap>
                {message.tokensUsed !== undefined || message.cost !== undefined ? (
                  <>
                    <Tag>Tokens: {message.tokensUsed ?? 0}</Tag>
                    <Tag>{t("messageItem.cost", { amount: Number(message.cost ?? 0).toFixed(6) })}</Tag>
                  </>
                ) : null}
                {message.modelName ? <Tag color="blue">{t("messageItem.model", { name: message.modelName })}</Tag> : null}
                {/* Phase 7：会话亲和性锁定 badge */}
                {message.affinityStatus ? (
                  <Tag color="gold">
                    {t("messageItem.affinityLocked", {
                      model: message.affinityStatus.lockedModel,
                      turns: message.affinityStatus.remainingTurns,
                    })}
                  </Tag>
                ) : null}
              </Space>
            ) : null}
            {/* PDF 导出此条按钮：仅当 message 已持久化（带 dbMessageId）时显示。
                当前会话消息默认无 dbMessageId（chatStore 暂不维护实时 db id 映射，
                避免引入额外后端查询），因此默认仅"全局导出"按钮生效；后续单独 PR
                增加"sendMessage 完成后回填 dbMessageId"逻辑后再放开单条入口。 */}
            {!message.isStreaming && onExportSingleTurn && message.dbMessageId !== undefined ? (
              <div style={{ marginTop: 8, textAlign: "right" }}>
                <Button
                  size="small"
                  type="link"
                  icon={<FilePdfOutlined />}
                  loading={exporting}
                  onClick={() => onExportSingleTurn(message.dbMessageId as number)}
                  aria-label={t("chat.exportPdf.singleAriaLabel")}
                >
                  {t("chat.exportPdf.singleButton")}
                </Button>
              </div>
            ) : null}
          </div>
        )}
      </Card>
    </div>
  );
}

// memo 避免父组件重渲染时对相同 content 重复解析 markdown（审查 MEDIUM-3）
export default memo(MessageItem);
