# CHAT-01 回退与恢复（rollback）

## 1. 回退面（按依赖逆序）

| # | 回退动作 | 命令 / 步骤 | 影响面 | 可逆性 |
|---|---|---|---|---|
| 1 | **关闭新展示** | `ENABLE_ANSWER_SAMPLES=false`（默认即关） | 标准响应样本面板消失；样本端点 404 | **完全可逆**：开关即刻生效，样本不落库 |
| 2 | 撤下回答卡片的对话接线 | 回退 `frontend/src/components/chat/MessageItem.tsx` 的「回答卡片」分支（commit 内） | 对话回到「正文 + 图 + 计划 + SQL」的既有形态 | 可逆（重放提交） |
| 3 | 撤下 `executionId` 前端透传 | 回退 `types/chat.ts` / `api/chat.ts` / `chatStore.ts` 三处 | 反馈入口不再出现（无执行号） | 可逆 |
| 4 | 撤下反馈写面 | `POST /api/v1/answer-feedback` 返回 404（撤下路由注册） | 反馈不再落库 | 可逆；**已落库的行保留** |
| 5 | 撤下反馈表 | `alembic downgrade -1`（删 `answer_feedback`） | 反馈行**一并删除** | ⚠️ **不可逆**：回退前须先导出反馈 |
| 6 | 撤下样本端点 | 撤下 `answer_samples.router` 的装配 | 样本不可取 | 可逆 |
| 7 | 全量回退 | `git revert <commit>`（或按分支回退） | 全部新增能力消失 | 可逆（除 §5 的表数据） |

⚠️ **回退不改既有行为**：回答卡片是**增量分区**，撤掉它之后既有的正文 / 图表 / SQL / 查询计划
渲染逐字不变（`MessageItem` 的既有分支未被改写，只有新增分支）。

## 2. 回退触发条件

| 症状 | 立即动作 |
|---|---|
| 出现越权（卡片显示了不属于当前用户的行 / 引用） | 停 `ENABLE_ANSWER_SAMPLES` + 撤下样本路由；**立刻上报** |
| 图表 / 表 / 指标与服务端汇总不一致 | 停 `ENABLE_ANSWER_SAMPLES`；保留现场（截图 + 响应体） |
| 撤权后仍能打开旧引用或看到摘要 | 撤下回答卡片的对话接线（第 2 步）——引用内联正文只在**既有** `DocumentQaCitationList` 里，本包不引入新的泄露面 |
| 反馈写入异常 / 越权写 | 撤下反馈写面（第 4 步），反馈表保留待查 |
| 业务写入（催交 / 审批 / 发送） | 本包**无**任何业务写入面（样本与反馈均只读 / 只增文本） |

## 3. 恢复后的复跑清单（逐条）

```bash
# 后端
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152a"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v152a"
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_chat_01_answer_sample.py \
  app/tests/integration/test_v15_chat_01_answer_samples.py \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/integration/test_app_wiring.py \
  app/tests/integration/test_v14_a03_binding_pipeline.py \
  app/tests/unit/test_procurement_copilot_service.py
<venv>/bin/python -m alembic heads          # ⇒ 0227 (head)，单 head

# 前端
cd frontend
npx tsc -b
npx vitest run src/pages/__tests__/v15_chat_01.test.tsx \
  src/tests/listPaginationTemplate.test.ts src/i18n/i18n.test.ts src/tests/MessageItem.test.tsx
npm run build
```

**恢复后必须重跑的关键正反例**（与 `verification.md` §2.2 的用例一一对应）：

| 正例 | 反例 |
|---|---|
| A = 2 行 60 件 | 追问甲 = 1 行 30 件（切范围后旧明细消失） |
| A+B = 3 行 140 件 | 翻页后总量仍是 3 / 140（不由当前页推算） |
| 生产 = 73.33% | 零总计划 = EMPTY（不是 0%） |
| 时间序列 ⇒ 趋势图 | 混合单位 ⇒ 回退表格 |
| 撤权后点引用 ⇒ 只显示「已失权」 | 引用正文**不出现** |
| 反馈带执行号落库 | 缺执行号 / 自报 actor ⇒ 422 |
| 旧流迟到不覆盖新卡片 | 中断不显示最终成功 |

## 4. 数据与审计

- **样本不落库**（每次请求现算）⇒ 开关关闭后**零残留**。
- **反馈落 `answer_feedback`**：只增不改；`actor` 服务端派生；不复制回答正文。
  撤权记录不因回退而恢复（表里只有反馈，没有权限缓存）。
- **审计**：反馈写入不写 `audit_outbox`（本包不新增审计事件类型）；若后续 OPS-01 需要
  审计留痕，由 OPS-01 在其消费面补（**待其开工**）。

## 5. 不可逆点（唯一）

`alembic downgrade -1`（或回退到 `0226`）会**删除 `answer_feedback` 表及其全部反馈行**。
⇒ 回退前必须先导出（`COPY answer_feedback TO ...`）并归档；这是本包**唯一**的不可逆点。
