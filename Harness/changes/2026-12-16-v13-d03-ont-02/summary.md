# D03 · ONT-02 —— 归档摘要

2026-12-16 ｜ 包号 **D03 · ONT-02（类详情与工作台回归）** ｜ 任务书 `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/D03_ONT-02_类详情与工作台回归_Harness_V1.3.md`

## 1. 实际 SHA 与环境

| 项 | 值 |
|---|---|
| 基线 SHA | `12699c55`（origin/main；含 #219 `3271b723` 类详情抽屉 + 深链） |
| 代码提交 SHA | `d0bd4704d752c67e2e84f441fb4a834cf498a76a`（`feat(ont02): D03 · ONT-02 类详情与工作台回归`） |
| 分支 / 工作区 | `feat/v13-d03-ont-02` / `.worktrees/v13-d03`（未 push） |
| 归档提交 | 本目录随下一提交入库（`docs(ont02): D03 · ONT-02 归档`） |
| 数据版本 | 测试库夹具（5 个演示类：采购订单 / 采购订单行 / 到货通知 / 供应商 / 合同附件），迁移 `0216` 已含于基线 |
| 环境别名 | PG `qa_metadata_test_v13d03`（5433，可销毁）；Milvus `MILVUS_TEST_DB_NAME=qa_v13d03`；Neo4j `bolt://localhost:7688`；Oracle 只读未连 |
| 责任边界 | **未部署生产、未切流量、未外发业务内容、未代签验收**；无关线（A01 统一知识检索、D02 业务对象目录、D05/D06、P1-04、ONT-03）未碰 |

## 2. 复用 / 改动

**复用（未重做）**
- `f46761a1`：双维度卡片、待维护判定、维护入口、0216 责任字段、分页。
- `3271b723`（PR #219，已合并 main）：类详情抽屉 + `?classId=` 深链；**未复制实现**。
- 写侧 `requireAdmin` + `AclService.assertCanModify` 与「读开放」既有契约（`test_ontology_class_property_write_gate.py`）。
- 对象工作台 / 旧五页签 / 冲突保留验收：`test_ont_02_acceptance.py`。

**改动（均为确认缺陷后的最小修改，每处先写失败测试 RED → GREEN）**
- 前端（4 个文件）：
  - `frontend/src/components/ontology/ClassTab.tsx`：URL 的 `classId` 消失 ⇒ 关抽屉（无陈旧 classId）；换类重置旧显示名；深链无卡片上下文时从分组端点取服务端解析显示名；刷新同时重拉分组。
  - `frontend/src/components/ontology/ClassDetailDrawer.tsx`：403 / 404 / 其它失败三态提示，不再永久 loading。
  - `frontend/src/i18n/zh-CN.ts`、`en-US.ts`：`detail.denied` 文案对齐读开放；新增 `notFound` / `loadFailed`。
- 测试（新增 3 个文件）：
  - `backend/app/tests/integration/test_v13_d03_ont02_read_policy.py`（7 条）
  - `frontend/src/tests/V13D03OntologyClassDetail.test.tsx`（9 条；RED 6 → GREEN 9）
  - `frontend/e2e/v13-d03-ontology-class-card.spec.ts`（自包含浏览器层 mock，脱敏演示数据）
- **后端生产代码零改动**（无迁移、无接口口径变更）。

## 3. 实测证据与结论

全部退出码为 0（当前 HEAD `d0bd4704` 主轮 + 接管后复跑；详见 `verification.md` §0.1 与正文）：

| 项 | 命令要点 | 结果 | 退出码 |
|---|---|---|---|
| 后端 5 套件 | `uv run pytest -q -p no:randomly`（ont_02_acceptance / grouping / grouping_acceptance / v13_d03 read_policy / write_gate） | 51 passed（49.67s 复跑） | 0 |
| 前端 5 套件 | `npm run test -- V13D03OntologyClassDetail ClassTabAuthorizedView OntologyClassCard OntologyPage OntologyPageExpired` | 68 passed（既有 59 + 新增 9） | 0 |
| 类型检查 / 构建 | `npx tsc -b` / `npm run build` | 通过；构建 4.47s | 0 |
| e2e 截图 | `npx playwright test e2e/v13-d03-ontology-class-card.spec.ts` | 1 passed（4.1s） | 0 |
| 空白检查 | `git diff --check` | 无输出 | 0 |

**验收矩阵**：ONT-02.C01–C08、X01–X02 复验通过；V13-01（四条读路径同口径 + 三角色）通过（语义搜索运行时用例未执行，代码级结论 + 复跑命令见 `read-policy.md` X-2）；V13-02（无陈旧 classId、断网/保存失败保留原状态）通过。逐项节点见 `verification.md` §1 与 `tasks.md`。

**三角色可见范围（实际结论）**
- admin：列表 / 详情 / 属性 / 分组全量可见；可写责任字段（实测 `object_owner` 前后逐字不变）。
- analyst（非 admin，`X-User-Roles: user` + 部门）：四条读路径**全量与 admin 逐项一致**（共享读）；写一律 403（含只改责任字段）。
- 未登录：测试为 stub 模式测不出 real 语义 ⇒ 标注未执行（X-1，复跑命令见 `read-policy.md` §5）；生产按既有认证依赖应为 403。

**责任字段与归属分列**：改 `responsible_department/responsible_user` 不改 `object_owner`；客户端声明 `objectOwner` 被 DTO 忽略（归属列不变；200 静默忽略登记为 X-5，契约决策交 D06/ONT-03）。

## 4. 专项文件与归档路径

目录：`Harness/changes/2026-12-16-v13-d03-ont-02/`

| 文件 | 说明 |
|---|---|
| `baseline.md` | 起跑基线、既有能力、缺口 G1–G9、既有红 E1–E4 |
| `design.md` | 口径与设计决定（读开放、归属控写、错误态、深链同步） |
| `tasks.md` | D03.01–D03.04 逐项登记 + 未执行项 N-1~N-4 |
| `verification.md` | 命令、退出码、逐项结果、复跑确认、覆盖率、未执行项 |
| `rollback.md` | 回退口径、已演练（前端 4 文件回退后既有 59 条绿）、生产预案（未执行） |
| `summary.md` | 本文件 |
| `read-policy.md` | **专项交付 D07**：读开放 vs 归属控写矩阵、批准依据、三角色结论、外部待验 X-1~X-5 |
| `card-check.csv` | **专项交付 D07**：5 夹具类与 14 条汇总核对（含自动化节点、结论、备注） |
| `evidence/01-list.png` | 脱敏截图：列表视图 |
| `evidence/02-card-before.png` | 脱敏截图：补录前卡片（待维护 3） |
| `evidence/03-card-after.png` | 脱敏截图：补录后卡片（待维护 2） |
| `evidence/04-detail-drawer.png` | 脱敏截图：类详情抽屉（深链，主/外键标记） |
| `evidence/05-detail-closed.png` | 脱敏截图：关闭后 URL 无 classId |

截图均为浏览器层 mock 生成的**虚构演示数据**（「示例…」/`demo.admin`），不含真实业务内容。

## 5. 剩余阻塞与复跑命令

| 项 | 状态 | 原因 | 复跑条件/命令 |
|---|---|---|---|
| X-1 / N-1 未登录 real 模式 401/403 | 未执行 | 本地 stub 模式回落默认桩身份 | 生产同构：`curl -i http://<host>/api/v1/ontology/classes`（无 Authorization）⇒ 期望 403 |
| X-2 / N-2 语义搜索运行时读开放用例 | 未执行 | 需 Milvus 同步向量 + embedding 服务 | `MILVUS_TEST_DB_NAME=qa_v13d03 uv run pytest -q -p no:randomly app/tests/integration/test_ontology_api.py -k search`（先 sync） |
| X-3 / N-3 非 admin 真机深链显示名 | 未执行 | 需真机 + 真实非 admin 账号 | 非 admin 打开 `/ontology?classId=<id>` ⇒ 显示名称 |
| N-4 真机端到端联验 | 未执行 | 发布负责人职责 | 按 `rollback.md` §4 复跑 |
| X-4 共享 e2e 登录态 mock | 既有红，未改 | 避免越界改共享 mock | 修共享 mock 后 `npx playwright test e2e/ontology.spec.ts` |
| X-5 `objectOwner` 静默忽略 | 已登记未改 | DTO 契约变更超本包范围 | 交 D06/ONT-03 决策 |
| E1 `testSyncMissingEmbeddings` 既有红 | 不修 | 既有缺陷，另批 | R2 基线对照同样红 |
| E3 `test_alembic_0088` 隔离库红 | 环境所致 | 用例写死库名闸门 | 用库名 `qa_metadata_test` 时自然绿 |
| E2 向量同步批量红 | 另线 Milvus 并发干扰 | 单独跑绿 | 独占 Milvus 时复跑 |

## 6. 判定（逐项）

- **能否交接**：**能**。六件套 + 两份专项 + 脱敏截图齐全，命令与退出码可复跑；未执行项均列明原因与复跑命令。
- **能否验收**：**可提交 D07 联合验收**（本轮证据完整；**尚不能视为生产验收**：X-1/X-2/X-3/N-4 外部待验项未执行，须由发布负责人按上表补证）。
- **是否可启用**：**代码可在测试环境启用/合入主干评估**；**不得切换生产流量**（未获批准，且本包未部署生产；上线前须由治理/发布负责人确认 X-1/X-3/X-5 与真机联验）。未推送、未开 PR。

## 7. 关联

- 任务书：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/D03_ONT-02_类详情与工作台回归_Harness_V1.3.md`
- 前置变更：`Harness/changes/2026-12-16-ont02-class-card-view/summary.md`（卡片视图 / 0216 责任字段 / #219 抽屉与深链）
- 专项交付：`read-policy.md`、`card-check.csv`、`evidence/`（交付 D07）
- 规则：`Harness/rules/权限与安全规范.md`、`Harness/rules/测试规范.md`、`Harness/rules/变更记录强制规范.md`
