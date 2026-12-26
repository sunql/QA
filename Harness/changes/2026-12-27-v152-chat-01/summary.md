# CHAT-01 V1.5.2 总结（summary）

- **任务包**：V1.5.2 · A 线 · A2 · CHAT-01 真实回答卡片与证据权限（P0 · 第 1 批）
- **分支**：`feat/v152-a2`（worktree `.worktrees/v152-a2`）—— **本地提交，未 push / 未开 PR / 未合并**
- **基线**：`origin/main` = `31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`
- **迁移**：**零迁移**（迁移头保持 `0232 (head)` 单 head）
- **开关**：未新增；`ENABLE_ANSWER_SAMPLES` 默认 **关**（未改）
- **隔离环境**：PG `5434/qa_metadata_test_v152_a2`、Neo4j `7688`、Milvus `qa_v152_a2`；未触碰生产
- **协议版本**：`chat01-card/v2`

## 1. 一句话结论

把 CHAT-01 从「样本展示」推进到「**真实回答契约 + 证据权限**」：样本端点 `orgs/suppliers`
不再能当作授权输入（服务端 DB 身份派生授权范围 ∩ 用户筛选，越界 403、无授权组织空卡不回落 A）；
真实运行结果按 `chat01-card/v2` 映射到消息卡片并带**显式降级标记**；补齐重试去重/旧流隔离/撤权正文保留；
保留 #305 抽屉原交互；交付下游 `card-fixtures.json` 与 `scope-redaction.md`。
真实 A1/D1/C1 联调与浏览器走查**待验**（外部材料未齐，未代签）。

## 2. 复用 / 实际修改 / 剩余阻塞

### 2.1 复用（未重写）
- #305 样本抽屉（默认收起、`forceRender`）、V1.5.1 回答卡片组件族与样本聚合/选图/分页；
- 反馈表/端点（`answer_feedback` + 0227）与前端反馈条；
- `streamGen` 代次锁（旧流隔离）、引用重新鉴权 `fetchDocumentSource`、`AnswerEvidencePanel` 403 分类；
- 真实查询引擎既有授权语义（`ai_application_query`，仅抽为共享纯函数）；
- 既有 integration 测试文件（未新增文件）。

### 2.2 实际修改
- **后端**：
  - 新增 `app/services/answer_scope.py`（DB 身份派生组织 + 筛选求交纯函数 + 筛选清洗/上限）；
  - `api/v1/answer_samples.py` 采购样本端点接入服务端派生授权范围；
  - `services/answer_sample_service.py` 删除「默认回落组织 A」、无授权组织空卡、协议字段
    `protocolVersion/degraded/degradationReasons/runId`；
  - `services/ai_application_query.py` `_resolveOrganizations` 复用共享纯函数（口径统一）；
  - 扩展既有单测/集成测试（范围负例、默认全授权、供应商收窄、无组织空卡、协议字段）。
- **前端**：
  - 新增 `utils/answerRunCard.ts`（真实运行结果映射 + 范围/降级校验）、
    `utils/answerCardMessage.ts`（来源优先级：`answerCard` > `applicationRun` > 旧字段降级）；
  - `AnswerCardModel` 增 `protocolVersion/degraded/degradationReasons/runId`；
    `evidence.versionId` 兼容字符串版本；
  - `MessageItem/MessageList/AnswerCard/AnswerSamplePanel/ChatPage/chatStore/api/chat/types`
    接线真实字段、降级横幅、重试入口、样本 403 失权态；
  - i18n zh/en 同步新增键；
  - 组件测试 + 新契约测试 `src/tests/answerRunCard.test.ts`（+ 夹具 `v152Chat01RunCards.ts`）。
- **归档 / 交付**：`Harness/changes/2026-12-27-v152-chat-01/` 六件套 + `deliverables/card-fixtures.json`
  + `deliverables/scope-redaction.md` + `deliverables/sample-auth-evidence.json`。

### 2.3 剩余阻塞（不清零、不代签）

| 阻塞项 | 责任方 | 复跑条件 |
|---|---|---|
| A1 真实响应字段（`answerCard` / `applicationRun`）与历史回放落库 | A1（INT-04） | A1 交付 `run-contract.json` 并在同步响应 / SSE `done` / `/sessions/{id}/messages` 提供字段后联调 C03/C04/C05/C09 |
| D1 真实撤权身份矩阵 / J04 样本 | D1（INT-07） | 取得真实受限身份与撤权样本后重跑 C05/C09 端到端 |
| C1 文档版本 / 原件定位契约 | C1（INT-02） | PDF/Excel 换版/失权真实文档到位后重跑 C05 |
| 真实浏览器走查（/chat 菜单进入、刷新、窄屏、键盘） | 本包 / 发布负责人 | 起隔离前后端栈 + A1 字段后按 T05 执行 |
| 生产业务口径（超产/零计划/返工/单位/时区） | 生产负责人 | 正式签署；当前 **unknown**，不拿演练口径代签 |
| 下游回执（A3/A5/D3） | A3/A5/D3 | 各包启动后接收 `card-fixtures.json` / `scope-redaction.md` 并回执；当前 **待接收** |

## 3. 下游交付与回执

| 接收方 | 交付物 | 状态 |
|---|---|---|
| A3 · CHAT-02 | `deliverables/card-fixtures.json`、`deliverables/scope-redaction.md` | 待接收（第 2 批） |
| A5 · INT-03 | 同上（重点 `degraded`/`degradationReasons` 判据 + J04 负例） | 待接收（第 3 批） |
| D3 · OPS-01 | 同上（重点 `executionId` 反馈键 / `runId` 映射 / 显式降级原因） | 待接收（第 2 批） |
| A1（上游联调输入） | `chat01-card/v2` 字段契约（`answerCard` / `applicationRun`） | 待 A1 提供字段后联调 |

## 4. 测试与 CI 基线（新增测试文件给 B5）

- 详细命令 / 退出码 / 通过数见 `verification.md`。
- **后端新增测试文件 = 0**（仅扩展既有 `unit/test_v15_chat_01_answer_sample.py` 25 例、
  `integration/test_v15_chat_01_answer_samples.py` 16 例）⇒ **CI 分片/基线无需重算**。
- **前端新增测试文件 = 1**：`frontend/src/tests/answerRunCard.test.ts`（契约测试，纯函数，无 API 模块 mock）；
  另新增夹具 `frontend/src/tests/fixtures/v152Chat01RunCards.ts`。前端测试不在后端 CI 分片基线内。
- **测试跳过 = 0**（自动化套件无 skipped）；未执行项单列见 `verification.md` §4（浏览器走查 / 真实外部材料）。
- **未新增 `api/*.ts` 导出函数**；**未新增硬编码分页列表**；未改 `baseline.csv` / 分片清单 / `.github` 工作流；
  未改 alembic 迁移；未调低覆盖率门槛。
- 测试摘要：B1 41 passed（exit 0）；B2 `test_v14_p108_runtime.py` 9 passed（exit 0）；F1 tsc exit 0；F2 build exit 0；
  F3 78 passed（exit 0）；F4 全量 coverage exit 0（349 文件 / 3409 例通过；Funcs 81.71% / Stmts 87.92% / Branch 82.53% / Lines 87.92%，摘要无 Errors 行）。

## 5. 分别判断（不代签）

| 维度 | 结论 | 依据 |
|---|---|---|
| **可合并** | 是（本地分支自测通过；待负责人 review / push） | 本包测试 + 构建 + lint + `git diff --check` 见 `verification.md`；未 push/合并 |
| **可联调** | 契约就绪；真实字段联调**待 A1/D1/C1** | `card-fixtures.json` + `scope-redaction.md` 已交付；真实 A1 响应未取得 |
| **可验收** | **部分（仅隔离）**：C01–C02/C06/C07/C08 通过（隔离）；C03/C04/C05/C09 样本/前端通过、真实路径**待验** | `tasks.md` §2；未签 G1–G5 |
| **可启用** | **否**：`ENABLE_ANSWER_SAMPLES` 默认关；真实运行接线与外部材料未齐；未部署/未放行流量 | 开关默认关；未触碰生产 |

## 6. 对照出题重点的逐条回答

- **先用合成样本验授权**：已做（集成/单测：授权组织派生、越界 403、无组织空卡、供应商仅收窄）；
  样本端点不替代真实应用，文档/夹具明确标注演练。
- **样本端点不得替代真实应用**：样本端点独立门控默认关；真实聊天映射走 `answerCard`/`applicationRun` 契约，
  两者分离且不共用授权输入。
- **#305 抽屉已入主线**：保留原交互（未重写），新增默认关闭/点开测试。
- **`ENABLE_ANSWER_SAMPLES` 只供合成演练**：未改默认关；关闭时真实消息卡片仍可展示（组件测试）。
- **交付 `card-fixtures.json`、`scope-redaction.md`**：路径 `Harness/changes/2026-12-27-v152-chat-01/deliverables/`。
- **交接给 A3、A5、D3**：交付物已生成，回执待下游就绪（未伪造）。
