# CHAT-01 V1.5.2 回退与恢复（rollback）

## 1. 回退面（按影响面从小到大）

| # | 回退动作 | 操作 | 影响 | 可逆性 |
|---|---|---|---|---|
| 1 | **关闭样本展示** | `ENABLE_ANSWER_SAMPLES=false`（默认即关） | `/answer-samples/*` 数据端点 404；前端样本面板不渲染；真实消息卡片不受影响 | 完全可逆（即时生效，无数据残留） |
| 2 | 撤下真实运行卡片映射 | revert `frontend/src/utils/answerRunCard.ts`、`answerCardMessage.ts` 的接线（`MessageItem` 回到读旧字段） | 消息回到 V1.5.1 旧字段卡片（`degradation` 标记与真实映射消失），正文/图表/SQL/引用路径不变 | 可逆（重放提交） |
| 3 | 撤下重试入口 | revert `chatStore.retryMessage` + `MessageItem`/`MessageList`/`ChatPage` 的 `onRetry` 接线 | 错误消息不再显示「重试」按钮；旧流隔离（`streamGen`）保留 | 可逆 |
| 4 | 撤下样本端点服务端范围派生 | revert `api/v1/answer_samples.py` 的 `resolveScopedOrganizations` 调用（⚠️ 不建议单独回退：会恢复「客户端 orgs 即授权」缺口） | 样本端点回到 V1.5.1 行为 | 可逆但**有范围误用风险**；只在样本开关关闭时考虑 |
| 5 | 撤下 `answer_scope` 共享口径 | revert `ai_application_query._resolveOrganizations` 改回原实现 | 真实查询引擎恢复旧内联实现（语义相同） | 可逆 |
| 6 | 全量回退 | `git revert <本包提交>` | 全部本包能力消失 | 可逆；无迁移、无表数据变更 |

**本包零迁移、零表结构变更、零业务写入面**：回退无需 downgrade；反馈表 `answer_feedback` 沿用 0227，
历史反馈行不受回退影响。

## 2. 回退触发条件

| 症状 | 立即动作 |
|---|---|
| 卡片显示授权外行 / 合计 / 图表 / 引用 | 停 `ENABLE_ANSWER_SAMPLES`；撤下真实运行卡片映射（步骤 2）；**立刻上报**（越权/泄露） |
| 越权筛选能扩大组织范围 | 停 `ENABLE_ANSWER_SAMPLES`；检查 `answer_scope` 接线（步骤 4）；上报 D 线 |
| 重试重复出现多张卡片 / 旧流覆盖新卡片 | 撤下重试入口（步骤 3）；保留现场（messages 快照 + 网络响应） |
| 撤权后仍能打开旧引用或看到摘要 | 撤下卡片映射（步骤 2）；引用重新鉴权路径（`fetchDocumentSource`）不受本包改写 |
| 真实运行降级标记异常（把未知显示为成功） | 撤下 `answerRunCard`（步骤 2）并保留响应体 |

## 3. 恢复后的复跑清单

```bash
# 后端（隔离库）
cd backend
export APP_ENV=test
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a2"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v152_a2"
export MILVUS_URI="http://127.0.0.1:19531"
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_chat_01_answer_sample.py \
  app/tests/integration/test_v15_chat_01_answer_samples.py \
  app/tests/integration/test_v14_p108_runtime.py
.venv/bin/python -m alembic heads            # ⇒ 0232 (head) 单 head

# 前端
cd frontend
npx tsc -b
npx vitest run src/tests/answerRunCard.test.ts \
  src/pages/__tests__/v15_chat_01.test.tsx \
  src/i18n/i18n.test.ts src/tests/listPaginationTemplate.test.ts
npm run build
```

**恢复后必须重跑的关键正反例**：

| 正例 | 反例 |
|---|---|
| A 身份 = 2 行 60 件；A+B 身份 = 3 行 140 件 | 仅授权 A 请求 `orgs=A,B` ⇒ 403 `ORGANIZATION_OUT_OF_SCOPE`，无 `PO01/140/80` |
| 追问甲 = 1 行 30 件；重置回 60 件（旧范围标签清除） | 无授权组织 ⇒ `EMPTY / NO_AUTHORIZED_SCOPE`（无指标/行） |
| 生产 110/150 = 73.33%；零计划 ⇒ `EMPTY`（不写 0%） | 真实运行越界行 ⇒ `SCOPE_VIOLATION` 全隐藏；缺范围 ⇒ `SCOPE_MISSING` |
| 时间序列 line / 分类 bar / 混合单位 table 互斥 | 样本 403 ⇒ 失权横幅且不渲染卡片 |
| 样本面板关闭仍展示真实消息卡片；#305 抽屉默认收起 | 旧纯文本不套空卡；旧字段消息显式降级 `REAL_RUN_FIELDS_MISSING` |
| 错误后重试一次 ⇒ 1 张卡片；旧流迟到不覆盖 | 引用 403 ⇒ 无 `answer-evidence-content`，已获准正文保留 |

## 4. 数据与审计

- 样本端点**不落库**（每次请求现算）⇒ 关开关零残留。
- 反馈表只增不改；回退不恢复任何撤权。
- 本包**无**任何业务写入（采购催交/审批/发送均未触及）。

## 5. 不可逆点

**无**。本包不新增迁移、不删表、不改既有数据；唯一与外部相关的待验项（真实 A1/D1/C1 联调）
未产生生产写入。
