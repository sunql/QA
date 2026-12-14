# P0-09 T02 验证记录

测试库：`postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_p009`，
`TEST_NEO4J_URI=bolt://localhost:7688`。每条命令独立进程、串行。

## 1. 修复前的泄漏路径（如何确认）

本批是**接线型改造**：逐条隔离逻辑已在 P0-08 C05 存在，只是只接在
`GET /messages`。RED 未单独捕获（先接线后补测），泄漏由两路独立审查按代码
路径确认：

- 导出：`buildExportPayload` 直接 SELECT `sql_generated/chart_option/steps_snapshot`
  且导出前只有会话级复核（部分撤权可通过）；
- 续问：`chat_context._loadRecentRounds` 直读正文 + SQL，`_buildStatePrompt`
  直读 `last_sql/last_plan/recent_rounds`；
- 证据：两个列表端点只有会话级复核；详情端点连逐行过滤都没有；
- 历史面板：`last_answer_preview` 直读正文。

## 2. 验收用例（15 条）

### 2.1 四入口对照（`test_p0_09_t02_visible_history.py`，10 条）

场景：asset 模式，用户只授权 `PURCHASE.ORDER_DETAIL`；会话里有两条历史回答，
分别引用 PURCHASE（可见）与 FINANCE（失权）。

| # | 用例 | 断言 |
|---|---|---|
| 1 | `/messages` | FINANCE 正文不出现，占位出现，PURCHASE 正文保留 |
| 2 | 导出 payload | 失权轮正文=占位，`sql/chart/tokens` 全空；PURCHASE 保留 |
| 3 | 单条导出失权回答 | 404 且响应不是 PDF |
| 4 | 续问（chat） | 捕获的全部 LLM prompt 不含 FINANCE 正文 / SQL，含 PURCHASE |
| 5 | 证据列表 | 只返回可见证据，`total` 扣掉本页隐藏数 |
| 6 | **证据详情**（审查 H-1） | 失权证据 404，可见证据 200 |
| 7 | **历史面板摘要**（审查 H-2） | `lastAnswerPreview` = 占位，`lastQuestion` 保留 |
| 8 | **legacy 部分撤权证据**（审查 H-3） | 授权 PRECEIPT、证据涉及 SUPPLIER ⇒ 列表/详情都隐藏 |
| 9 | **legacy 多步快照**（审查 M-1） | 顶层 `sql=NULL`、步骤 SQL 失权 ⇒ 隔离 |
| 10 | 全部撤权（J05） | 导出 403 且无 PDF；`/messages` 403 且不含任何正文 |

### 2.2 续问状态（`test_history_visibility_state.py`，5 条）

| # | 用例 | 断言 |
|---|---|---|
| 1 | 失权 `last_sql` | 问题/计划/SQL/结果列/继承快照整块摘除 |
| 2 | 允许的 `last_sql` | 原样保留 |
| 3 | 无身份 | 返回原对象（零行为变化） |
| 4 | `last_sql=NULL` + 最后一条 assistant 失权（审查 M-2） | 计划/继承字段摘除 |
| 5 | `last_sql=NULL` + 最后一条 assistant 可见 | 保留 |

### 2.3 召回过滤（`test_recall_table_acl.py`，+3 条）

asset 模式按完整资产键收敛候选类；全表授权不收敛；纯函数 `(owner,name)` 匹配。

### 2.4 导出位图（`test_pdf_export_charts.py`，+1 条）

被隔离轮次拒绝前端回传的位图（审查 LOW-1）。

## 3. 回归（每条命令独立进程）

| 套件 | 结果 |
|---|---|
| `test_chat_service_state.py` | 37 passed |
| `test_chat_api.py` | 14 passed |
| `test_session_api.py` | 5 passed |
| `test_session_guard_api.py` | 25 passed |
| `test_p0_08_c05.py` | 7 passed |
| `test_p0_09_t01_asset_key_gate.py` | 13 passed |
| `test_p0_09_t02_visible_history.py` | 10 passed |
| `test_evidence_api.py` | 8 passed |
| `test_export_pdf_api.py` | 7 passed |
| `test_session_export_charts.py` | 19 passed |
| `test_doc_qa_api.py` | 6 passed |
| `test_wiki_api.py` | 38 passed |
| `test_pdf_export_charts.py` / `test_pdf_export_sections.py` | 27 / 17 passed |
| `test_recall_table_acl.py` | 19 passed |
| `test_history_visibility_state.py` | 5 passed |

## 4. 独立审查与处置

security-reviewer（Opus）+ code-reviewer（Sonnet），结论：**无 CRITICAL**；
HIGH-1 与 code review 的 HIGH 是同一处（证据详情）。全部采纳：

| 级别 | 发现 | 处置 |
|---|---|---|
| HIGH | `GET /evidences/{id}` 未过逐行过滤 ⇒ 部分撤权仍返回 SQL 原文 | 同口径过滤，隐藏 ⇒ 404（用例 6） |
| HIGH | 历史面板 `last_answer_preview` 直出隐藏正文；fork 后仍是绕过 | 预览替换为占位（用例 7） |
| HIGH | 证据过滤在 **legacy 模式**是空操作（默认模式！） | 两种口径都逐行复核（用例 8） |
| MEDIUM | legacy 多步快照（顶层 `sql=NULL`）从不逐行复核 | 两种口径都逐步复核（用例 9） |
| MEDIUM | `stateForPrompt` 只看 `last_sql`，多步汇总的计划/继承字段漏过 | 以最后一条 assistant 消息为准（用例 2.2-4/5） |
| MEDIUM | 每条消息都新开两个权威会话（导出 500 轮 ⇒ 1000 连接） | 请求级授权快照（每数据源一次权威读），比对本地化 |
| MEDIUM | 测试 fixture 显式 id=1 不推进序列 | `setval` 对齐 |
| LOW | 隐藏轮仍可被前端回传位图画回去 | `ChatExportTurn.hidden` + `attachChartImages` 跳过 |
| LOW | 证据 payload 形状不对/缺 datasource 时 fail-open | 一律隐藏（fail-closed） |
| LOW | `currentScope()` 为 None 时召回路径 AttributeError | 空值保护 |
| LOW | 证据 `total` 为页内近似 | 保持并记录（会话级证据量级很小） |

未采纳：

- **用量/费用读面**仍按会话级（部分撤权下仍可见 model/tokens/cost）。属元数据
  非正文；与「导出隐藏轮清空用量」不一致，记为后续（需产品定口径）。
- **multi-step resume** 只回放状态/描述，不重放历史步骤数据 ⇒ 不涉及隐藏内容。

## 5. 静态检查

```
ruff check（本批新增/改动文件） → All checks passed（chat_service.py 的既有
历史噪声除外：该文件 180+ 条存量 F401/I001/F821，与本批无关）
```

## 6. CI 实证与修复（2026-12-13，run `49116906402`）

- 9/9 job 全部结束：8 success、1 failure（unit shard 0）；integration 四个分片全绿
  （shard 3 本轮耗时 ~55 分钟，偏慢但通过）。
- 唯一失败：`app/tests/unit/test_chat_service.py::TestChatService::test_non_stream_paths_receive_user_for_document_context`
  —— `AttributeError: '_Result' object has no attribute 'first'`。闸门正确判
  **净新增 1 条**（exit 1 = NEW_FAILURES）。
- 根因：该用例用**假 session**（`_Result` 只实现 `.scalars().all()`）；T02 新增的
  `stateForPrompt` 用 `.scalars().first()`，且 `HistoryVisibility.build` 无条件调用
  `buildClearanceFilter`（内部 `result.first()`）。真实 PG 下两者都正常，假 session 下炸。
- 修法：
  1. `stateForPrompt` 改 `.all()` + 取首元素；
  2. 密级清单改**惰性**（只有引用型消息才查 `l3_acl` / `users`）——同时省掉 SQL-only
     历史的无谓查询。
- 本地复跑：`test_chat_service.py` **164 passed**。

> 🔒 凭据脱敏（2026-12-14 评审要求）：本文档曾含明文测试库连接串；已替换为占位符。
> 实际口令见本地 `backend/.env`（不入库）。轮换决策见下一批交付清单。
