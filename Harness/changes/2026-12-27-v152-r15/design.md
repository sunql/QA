# R15 · 设计 / 最小差异说明

本单只补三处已复现缺陷 + 补测试与证据；**不重写审批流、不新增发布表、不改应用向导/决策表求值、不改迁移**。

## 1. 后端读模型：发布占用期间组状态（`draft_change_service.py`）

**问题**：`publishDraft` 先在独立事务把草稿项置 `PUBLISHING` 并提交占位，再执行切换；但 `_toGroupView` 的组状态聚合只识别 `PUBLISHED/REVOKED/REJECTED/APPROVED`，`PUBLISHING` 落入 `else → DRAFT`。因此发布占用期间详情与列表都把整组显示成「草稿·待审批」，与 item 级 `PUBLISHING` 不一致，页面会误给批准/驳回/撤销/发布入口（后端写面仍会 409 `DRAFT_PUBLISH_BUSY`，但读模型口径错了）。

**修复**：在 `_toGroupView` 增加 `elif STATUS_PUBLISHING in statuses: status = STATUS_PUBLISHING`，置于 `{PUBLISHED}` 之后、`REVOKED/REJECTED/APPROVED` 之前：
- 全组已发布 ⇒ `PUBLISHED`（既有）；
- 组内任一发布占位 ⇒ `PUBLISHING`（不回落 DRAFT；并发驳回/撤销/重复发布已被同状态守卫拒绝，不会出现混合非法迁移）；
- 其余维持既有优先级。

**影响面**：只改读模型输出，不改数据库、不改状态机。前端 `draftLabels.ts` / `DraftDetailDrawer` 已识别 `PUBLISHING`（只读、无写动作）。

**测试**（先红后绿）：`test_v152_int02_projection.py::test_发布占用时驳回撤销重复发布均被拒`
- 在 `asyncio.Event` 同步点读详情与列表，断言组状态 `PUBLISHING`、item 全为 `PUBLISHING`；
- 发布完成后断言只产生 1 次正式发布（`semantic_release` 共 2 行：base + 本次）且存在 `UPDATE` 审计，并发 409 不落版本/审计。

## 2. 写面守卫登记与权限复核

- 在 `backend/app/tests/integration/test_governance_write_route_auth.py`：
  - `_WRITE_ROUTES` 登记 6 条治理写路由：`POST /api/v1/knowledge-drafts`、`/{draftKey}/approve`、`/{draftKey}/reject`、`/{draftKey}/revoke`、`/{draftKey}/publish`、`/releases/{releaseId}/projections/replay`；
  - `_routeIndex` 增加前缀 `/api/v1/knowledge-drafts`；守卫夹具显式打开 `ENABLE_KNOWLEDGE_DRAFT`（默认关 ⇒ 否则整组不注册 ⇒ 空集假绿）；
  - `POST /api/v1/knowledge-drafts/preflight` 登记在 `_READ_ROUTES`（**零写入**预检，登录即可）。
- **为什么 preflight 不进 `_WRITE_ROUTES`**（先核再改）：INT-02 契约、ONT-10 T03（「现有读和预检按登录身份，写入/批准/驳回/撤销/发布/重放为 admin」）与既有测试（`test_v152_int02_semantic_draft.py` 用普通用户 `_PLAIN` 调预检期望 200；`DraftManagementTab.test.tsx`「普通用户可看详情与预检」）一致证明预检是零写入读面；同文件已有先例把零写入 POST 放 `_READ_ROUTES`（`POST /ontology/batch/preview`、`POST /ontology/batch/parse-csv`）。该函数的文档字符串明确「只读检查…零写入」。收紧为 admin 会改写既有功能与 C5 界面契约，故不擅改，仅登记并验证契约。
- 新增集成用例 `test_v15_int02_draft.py::test_草稿写路由普通用户与未授权角色均403`：普通用户 `user` 与未授权 `guest` 对 6 条写路由均 403 且零副作用（草稿仍 DRAFT、无新行、ACTIVE 不变）；预检对两种角色仍 200（零写入）；普通用户对语义发布回滚 `POST /api/v1/semantic/releases/{id}/rollback` 亦 403。

## 3. 前端投影重放取消（`DraftProjectionsPanel.tsx`）

**问题**：`runReplay` 创建 `AbortController` 但从不 `abort()`，也无请求序号；`busy` 是 state，同一 tick 连点无法防重入。切 `releaseId`、改勾选目标或连点时，旧响应迟到会 `setRows/setReplayMessage/setError` 覆盖新视图。

**修复**（只改该组件，不新增 `api/*.ts` 导出、不改分页模板）：
- 新增 `replaySeqRef`、`replayControllerRef`、`busyRef`；
- `cancelPendingReplay()`：递增序号 + `abort()` 在途控制器 + 释放 busy（不永久锁定）；
- 调用时机：`load` 开始（刷新/换版本重新取数）、`useEffect` cleanup（`releaseId` 变化/卸载）、`toggleTarget`（切换重放目标）；
- `runReplay`：`busyRef` 同步防重入（连点只发一次）；响应/异常先判 `seq === replaySeqRef.current && !signal.aborted` 才可回写，`finally` 仅当前序号释放 busy；
- 保留既有 `initial` 占位、四目标分列、只重放选中目标、错误脱敏。

**测试**（先红后绿，`frontend/src/tests/DraftProjectionsPanel.test.tsx`，3 条新增）：
1. 重放进行中切换 `releaseId` ⇒ 旧 signal `aborted`，旧响应迟到不覆盖新版本状态/提示；
2. 重放进行中切换勾选目标 ⇒ 旧请求取消，迟到响应不改行状态、不显示成功提示，按钮恢复可用；
3. 重放连点只调用一次 API，完成后正常显示成功。
另在 `DraftManagementTab.test.tsx` 补 1 条「归档缺口如实标注」：来源未记录 / 审批时间未保存（后端无字段）/ 影响面未知待核 / 基线摘要与原文说明。

## 4. 三入口与读模型/预检/并发/恢复（复用 + 补证）

- **三入口**：不改入口实现；在既有集成测试补断言：
  - 建模（`test_v152_ont08_modeling.py`）：接受候选落 `draftRef` ⇒ 读回 `sourceType=AI_MODELING`、`sourceRef=candidate:<id>`、列表可按键反查；
  - 画布（`test_v152_ont_07_canvas.py`）：`ont07-` 键无来源记录 ⇒ `sourceType/sourceRef=null`（不按键前缀推断），列表同口径；
  - 模板（`test_v152_ont_09_import_apply.py`）：确认后读回 `sourceType=TEMPLATE_IMPORT`、`sourceRef=previewDigest`、`baseReleaseId` 正确、列表可反查；JOIN/责任字段显式 409（既有用例）。
  - 模板两类一边/重复/跨域由既有 `test_v152_r4_batch_recovery.py` 覆盖（本单复跑引用）。
- **读模型边界**（`test_v152_int02_projection.py` 既有用例扩展）：新增「空值与非空混存 ⇒ `releaseId=null` + `releaseIdConflict=true`」，且不以任一 `releaseId` 反查到、不拿 `baseReleaseId` 当结果；既有用例已覆盖历史全空（未记录但非冲突）、多值冲突、`releaseId` 先过滤再分页、预检自冲突不误报且另批真实冲突仍报。
- **预检/审批/过期基线**（`test_v15_int02_draft.py` 新增 2 例）：
  - `test_批准停留待发布_驳回不可发布_过期基线无部分写入`：批准后 `APPROVED` 且 ACTIVE/快照不变；驳回后发布 409 `DRAFT_NOT_APPROVED`；基线在批准后漂移 ⇒ 409 `DRAFT_BASELINE_DRIFTED`、无部分写入、占位释放回 `APPROVED`（非 PUBLISHING 永久锁定）、基线恢复后同批重试成功；
  - `test_预检后他人改版报陈旧修订`：携带旧 `baseDigest` 预检 ⇒ `STALE_REVISION` 且零写入。
- **并发/发布/恢复**：复用既有 `test_发布占用时驳回撤销重复发布均被拒`（+组视图/审计断言）、`test_投影执行器接线断开恢复与对账`、`test_回退保留历史与撤权事实并重放投影`、`test_v152_int02_semantic_draft.py`、`test_v152_r4_batch_recovery.py`；不新增发布表、不改恢复事务（副本式回滚保留历史）。

## 5. ONT-09 JOIN 边界与归档缺口

- 结论与依据见 `C1-review.md` §4、§5；本单不新增迁移/字段，不擅改审批流；P1 设计建议交 C1 评审。
- 证据文件：`draft-audit.csv`（成功/拒绝/过期/投影失败四组样本）、`projection-replay.csv`、`C1-review.md`、`L2-handoff.csv`。

## 6. CI 基线 / 文件影响（交 B5）

- **未新增测试文件**；**新增测试节点**（需 B5 重算基线/分片）：
  - `backend/app/tests/integration/test_v15_int02_draft.py`：+3 个用例（`test_草稿写路由普通用户与未授权角色均403`、`test_批准停留待发布_驳回不可发布_过期基线无部分写入`、`test_预检后他人改版报陈旧修订`）；
  - `backend/app/tests/integration/test_governance_write_route_auth.py`：参数化节点 +7（6 条写路由 `test_write_route_declares_admin_guard` + 1 条 `preflight` 读路由 `test_read_route_does_not_require_admin`）；
  - `frontend/src/tests/DraftProjectionsPanel.test.tsx`：+3 用例；`frontend/src/tests/DraftManagementTab.test.tsx`：+1 用例；
  - 其余修改文件仅加断言/扩展既有用例，不增节点、不增文件。
