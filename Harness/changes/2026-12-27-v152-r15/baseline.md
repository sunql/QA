# R15 · 本体草稿三入口与发布一致性复核 —— 基线

- **包**：R15（V1.5.2 第三批增补 · C 线 · P0 · 2026-12-27）
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-r15`
- **分支**：`feat/v152-r15`（未 rebase / 未 merge / 未 checkout main）
- **实际 HEAD**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`
  - 基线 = `origin/main`（含 V1.5.2 20 包合并、#332 C5 ONT-10 草稿管理闭环 `ad3746d2` 及后续提交、第 15 次 CI 基线重算）
  - 本分支开始时与 `origin/main` 无差异、工作区干净
- **相关开放 PR**：仅 `#333 feat(r19): V1.5.2 补单 — INT-06 语义识别率度量与两库实机腿待验`（与 R15 无文件交集）
- **迁移头**：`0233`（`0233_v152_int02_semantic.py`；本单**未新增/未修改**迁移）
- **输入**：
  - `docs/1220/QA_Harness_V1.5.2_R12-R18/C线/R15_本体草稿三入口与发布一致性复核.md`
  - `docs/1220/QA_Harness_V1.5.2_R12-R18/00_总控与派单顺序.md`
  - `docs/1220/QA_Harness_V1.5.2_R12-R18/00_补充_代码审计未闭环项.md`
  - `docs/1220/QA_Harness_V1.5.2_Batch2/C_知识与本体/C3_ONT-09_导入确认到草稿发布.md`
  - 归档：`Harness/changes/2026-12-27-v152-ont-10/`、`2026-12-27-v152-int-02/`、`2026-12-27-v152-ont-09/`

## 环境（隔离，非生产）

| 项 | 值 |
|---|---|
| 平台 | macOS（Darwin 27.4.0） |
| Python | 3.12.16（`backend/.venv` 符号链接主仓已建） |
| Node | v26.7.0（`frontend/node_modules` 符号链接主仓已建） |
| 数据库 | `postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r15`（独立空库；**未触碰 5433 `qa_metadata` 生产库**） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（测试实例） |
| 并发控制 | `python3 ~/.qa-tools/qa_pytest_lock.py …`（同机多线共用锁） |
| 开关（测试内） | `ENABLE_KNOWLEDGE_DRAFT=true`、`ENABLE_SEMANTIC_RELEASE=true`；路由守卫文件额外打开 `ENABLE_ONTOLOGY_MODELING=true` |
| 角色别名 | `admin`（`X-User-Id: v152c1-admin` / 本地默认桩）；普通用户 `user`（`v152c1-plain` / `int02-plain`）；未授权角色 `guest`（`int02-guest`） |
| 样本版本 | 语义/本体样本沿用 `v152c1` 夹具；ONT-09 `v152-ont09-sample/v1` |

## 起始回执

> 本单最终代码提交：`c205e74c82fc40843af1988ce41bcbd10d8cfb24`（fix）、`91b6b486db1b74df166eb7bcd31b56558260ae7a`（test）；归档提交见 `summary.md`。

1. **版本/工作区**：`git rev-parse HEAD` = `fe2fe77e…`；`git status --short` 空。
2. **起始回归**（改动前）：
   - `pytest app/tests/integration/test_governance_write_route_auth.py -q -p no:randomly` ⇒ **120 passed**，退出码 0（81.35s）。说明当时 `_WRITE_ROUTES` 根本看不到 `/api/v1/knowledge-drafts`（开关默认关 + 未登记）。
3. **第一处与预期不符的位置**（先红）：
   - `backend/app/services/knowledge/draft_change_service.py:1467-1496` `_toGroupView` 只判 `PUBLISHED / REVOKED / REJECTED / APPROVED`，缺 `STATUS_PUBLISHING` 分支。
   - 复现：在 `test_v152_int02_projection.py::test_发布占用时驳回撤销重复发布均被拒` 的发布占用同步点（`asyncio.Event`）读 `GET /api/v1/knowledge-drafts/c5-busy`，实际返回 `status: "DRAFT"`（item 级 `status: "PUBLISHING"`），期望 `PUBLISHING` ⇒ 断言失败（RED）。
   - 同一同步点列表 `GET /api/v1/knowledge-drafts` 亦返回 `DRAFT`（同一读模型）。
   - 前端投影面板：`DraftProjectionsPanel.runReplay` 只创建 `AbortController` 并把它传参，**从未 abort / 无序号守卫**；3 条新增前端用例（切 releaseId / 切换勾选目标 / 连点）修复前 **3 failed**（RED），退出码非 0。
   - `test_governance_write_route_auth.py::_WRITE_ROUTES` 中无 `/api/v1/knowledge-drafts` 任何 POST 路由（已核对）。
4. **依赖**：PostgreSQL 5434 独立库连通（`select 1` 成功），`pytest_asyncio`/`respx` 可导入，`vitest`/`tsc` 可用；无外部阻塞。

## 现状 / 复用 / 差异分类（R15.Δ）

| 项 | 分类 | 说明 | 责任人/解锁 |
|---|---|---|---|
| `PUBLISHING` 组状态回落 DRAFT | **缺实现（已补）** | `_toGroupView` 缺分支；读模型与并发守卫不同口径 | C1（本单） |
| knowledge-drafts 写路由未进守卫注册表 | **缺实现（已补）** | 登记 6 条真正写路由；`preflight` 按契约属零写入读面 | C1（本单） |
| 投影重放不取消旧请求 | **缺实现（已补）** | 前端切 releaseId / 切目标 / 连点可迟到回写 | C5（本单） |
| 读模型字段/过滤/预检排自身 | **复用** | #332 `ad3746d2` 已实现并有测试；本单补空值混存冲突等边界 | — |
| 三入口生成草稿与读回 | **复用 + 补证** | 画布/建模/模板入口已有；本单补来源凭证与列表反查断言 | C2/C3/C4 环境真实浏览器待验 |
| 预检/审批/发布/投影/回退主流程 | **复用** | INT-02 / R4 / ONT-10 既有实现；本单补过期基线释放占位与驳回不可发布 | — |
| ONT-09 JOIN 不可草稿化 | **设计边界（书面结论）** | 见 `C1-review.md` §4；非缺陷，显式拒绝不静默丢弃 | P1 契约扩展（若产品需要） |
| 审批时间 / 变更前原文 / 画布来源 / 预检影响面 | **未存储（P1 设计）** | 已如实展示「未记录/未知」，非漏映射；见 `C1-review.md` §5 | C1/业务裁决 |
| 真实登录浏览器三入口走查、L2.03–L2.05 联合签认 | **外部阻塞（待验）** | 本环境无隔离登录部署/浏览器账号；不伪造、不代签 | C5 + C2/C3/C4 + A4/A5/B4 |

## 工作区已有改动（开始时）

无（`git status --short` 空）。主仓根目录的未跟踪 `docs/1220/*` 为任务书材料，不在本 worktree 跟踪范围；本单未修改 `docs/`。
