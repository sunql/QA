# V1.5.2 C5 · ONT-10 本体草稿管理与审批发布闭环 —— baseline

- **包**：C5 · ONT-10（V1.5.2 第三批 ONT-10 增补版 · C 知识与本体 · **P0**）
- **日期**：2026-12-27
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-c5`
- **分支**：`feat/v152-c5`（基线 `origin/main` = **`950fb31e`**；已含 V1.5.2 前 19 包 + 第 14 次 CI 基线重算；未 rebase / 未 merge / 未 checkout main；未 push / 未开 PR）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_Batch3_ONT10/C_知识与本体/C5_ONT-10_本体草稿管理与审批发布闭环.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_Batch3_ONT10/00_总控与派单顺序.md`
- **迁移**：**未新增 / 未修改**；head 仍为 **`0233`**（`0233_v152_int02_semantic.py`）。
- **integration 测试文件**：**未新增**（4 个新用例放在既有 `backend/app/tests/integration/test_v152_int02_projection.py`，文件 797 行 < 800）。节点数变化：+4 integration（交 B5 对比 CI 基线）。
- **依赖**：已合并的 A4（`f744d774`）、A5（`cabc064c`）、B4（`92b540ca`）与 C1/C2/C3/C4；无在途 PR 阻塞。

## 环境（严格隔离）

| 项 | 值 |
|---|---|
| PostgreSQL | `qa-pg-a1` @ `localhost:5434`，专用库 **`qa_metadata_test_v152_c5`**（**未触碰 5433 `qa_metadata`**） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（`qa-neo4j-test`，**未连 7687**） |
| Milvus | 未连真实 Milvus（本包只用投影状态/重放 API，测试投影执行器为替身/默认执行器；不写生产） |
| 向量同步 | `WIKI_VECTOR_SYNC_ENABLED=0`（避免后台同步噪声） |
| pytest 串行 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest …`（同机共享锁；跑前确认无其它 pytest） |
| 开关 | `ENABLE_KNOWLEDGE_DRAFT` 与 `ENABLE_SEMANTIC_RELEASE` **相互独立且默认关闭**；集成测试在 app 构建前 monkeypatch 置 true；前端对 404（关闭）单独呈现 |
| 角色 | 管理员 `X-User-Id: v152c1-admin` / `X-User-Roles: admin`；普通用户 `v152c1-plain` / `user`（既有 `_v152_int02_support.py`） |
| 业务源 / 生产 | **未连接**；未部署、未启用生产开关、未外发、未代签 G1–G5 |
| 前端 | Vitest 368 文件 / 3692 用例；Playwright 使用独立 5174 配置（5173 被本机常驻 qa-frontend 容器占用） |

## 基线证据

| 时点 | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 改动前（HEAD 950fb31e） | `pytest -q app/tests/integration/test_v15_int02_draft.py test_v152_int02_projection.py test_v152_int02_semantic_draft.py` | 0 | **25 passed**（50.23s） |
| 改动后（代码提交 ad3746d2 + 386b5629 + 94b4e212） | 任务书 §5 六文件 + 投影/语义草稿/路由守卫共 9 文件 | 0 | **192 passed**（170.45s） |
| 改动后（证据输出） | `V152_C5_EVIDENCE_DIR=… pytest test_v152_int02_projection.py` | 0 | **9 passed**（32.69s） |
| 前端全量 | `npx vitest run --coverage` | **0** | **368 files / 3692 tests passed**；All files Stmts 89.14 / Branch 82.64 / **Funcs 82.64** / Lines 89.14；无 `Errors` 行 |
| 前端构建 | `npm run build`（`tsc -b && vite build`） | **0** | 构建成功（4609 modules，4.56s） |
| 浏览器（mock 后端） | `npx playwright test --config e2e/ont10.playwright.config.ts` | **0** | **3 passed**（6.5s） |

## T01 · 三个来源的草稿键（真实格式；仅用于键校验，**不作来源推断**）

| 来源 | 产生点 | 真实键形态（代码核对） | C5 入口 |
|---|---|---|---|
| AI 建模 | `modeling_review.py` `DRAFT_KEY_PREFIX = "ont08"` | `ont08-<candidateId>` | 接受/修改后接受成功回执 `draftRef` → 「前往草稿管理」 |
| 画布 | `CanvasTab.tsx` 提交前生成 | `ont07-canvas-<timestamp>` | 保存成功回执 `draftKey` → 「前往草稿管理」 |
| 模板导入 | `ontology_template_digest.py` `DRAFT_KEY_PREFIX = "ont09-"` | `ont09-<previewDigest[:24]>` | 确认完成回执 `draftKey` → 「前往草稿管理」 |
| RULE（**不得当 draftKey**） | `rule_review.draftRefOf` | `rule:<code>@<version>` | 不生成草稿页链接；提示走规则审阅 |
| 候选号 / 术语号（**不得当 draftKey**） | 纯数字 / `term:…` | `7` / `term:xxx` | 不生成草稿页链接 |

## T01 · 字段矩阵（现有响应 / 缺口 / 复用位置）

| 字段 | 改动前 | 缺口 | C5 处置（单独提交 `ad3746d2`，交 C1 复核） |
|---|---|---|---|
| `draftKey/status/baseReleaseId/createdBy/items` | 已有 | — | 复用，不改语义 |
| 发布产物归属 `releaseId` | DB 列 `knowledge_draft_change.release_id` 已有；**DraftRead 未返回** | 页面/重登后无法定位正式版本 | 扩展 `DraftRead.releaseId`（可空）：组内一致真实归属；历史空 ⇒ null；多值/空值混存 ⇒ `releaseIdConflict=true` + 告警，**不选最大值** |
| `createdTime` | 行 `created_time` 已有；**未返回** | 无法展示创建时间 | 扩展 `DraftRead.createdTime`（可空） |
| 来源 `sourceType/sourceRef` | 无读字段；真实记录分散在 `modeling_candidate.draft_ref` 与 `audit_log(ONTOLOGY_IMPORT/CREATE)` | 「可核实来源」缺读字段 | 新增只读解析（不存新表/不改迁移）：建模候选 `draft_ref` ⇒ `AI_MODELING` + `candidate:<id>`；模板审计 `after_json.draftKey` ⇒ `TEMPLATE_IMPORT` + `previewDigest`；无记录 ⇒ null（**不按键前缀推断**，画布无记录缺口登记） |
| 列表按 `releaseId` 反查 | 无 | 语义发布详情无法反查来源草稿 | `GET /knowledge-drafts?releaseId=` 可选精确过滤，**先过滤（HAVING）再分页** |
| 预检自冲突 | `preflightItems` 调 `analyzeDraftBatch` 未传 `excludeDraftKey` ⇒ 对既有草稿预检把自身报成「另一未发布草稿占用」 | 自冲突误报 | 预检增加可选 `?draftKey=`（仅排除该批次自身；另批真实冲突仍报；未关闭全局校验） |
| 发布占用中驳回 | `rejectDraft` 只拦 `PUBLISHED/REVOKED` | `PUBLISHING` 可被并发驳回打断 | 显式拦 `PUBLISHING` ⇒ 409 `DRAFT_PUBLISH_BUSY`（与撤销/重复发布同码） |
| 审批时间 `reviewedAt` | **DB 无该列** | 处理时间不完整 | **不伪造**：页面显示「审批时间未保存（后端无该字段）」，列入缺口给 C1 |
| 变更前原文 | 读模型只有 `baseDigest`/`baseReleaseId` | 不能直接展示变更前值 | **不伪造**：显示基线摘要 + 说明；新增/缺基线分别标注「无变更前」「不可比」；列入缺口给 C1 |
| 影响面 | 仅在发布时由 `assessReleaseImpact` 核验 | 预检不返回影响 | **不伪造**：页面明示「未知／待核，预检成功≠影响通过」；409 `DRAFT_IMPACT_BLOCKED` 原因照实展示；不为预览触发发布 |
