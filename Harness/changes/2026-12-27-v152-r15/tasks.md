# R15 · 任务清单（T01–T08）

| 步骤 | 状态 | 实际动作 / 证据 |
|---|---|---|
| **T01 固定基线** | ✅ 完成 | `baseline.md`：HEAD `fe2fe77e…`、分支 `feat/v152-r15`、无迁移；起始实测 route guard 120 passed；第一处不符 `_toGroupView`（RED 复现）；R15.Δ 分类表 |
| **T02 复核读模型** | ✅ 完成 | 复核归属聚合/精确过滤先过滤再分页/预检只排本批（均通过，复用）；造空值（全空未记录）、空值+非空混存冲突、多归属冲突、同名异批；**修复 `_toGroupView` 缺 `PUBLISHING`**（先红：详情/列表返回 DRAFT；后绿：返回 PUBLISHING）；见 `C1-review.md` §1 |
| **T03 三入口走查** | ⚠️ 部分通过（后端/组件通过；真实浏览器待验） | 三入口后端真实 PG 链路补证：建模→`sourceType=AI_MODELING`+`candidate:<id>`+列表反查；画布→`sourceType/sourceRef=null` 不按键推断+列表；模板→`sourceType=TEMPLATE_IMPORT`+`previewDigest`+`baseReleaseId`+列表；模板两类一边/重复/跨域/JOIN 由既有 R4/ONT-09 用例复跑引用。写面守卫：6 条写路由进 `_WRITE_ROUTES`，`preflight` 按契约进 `_READ_ROUTES`；普通用户/guest 403×12 + 回滚 403；`C1-review.md` §2 |
| **T04 预检与审批** | ✅ 通过（隔离） | 新增：批准后停留 APPROVED 且 ACTIVE/快照不切换；驳回后发布 409 `DRAFT_NOT_APPROVED`；批准后基线漂移 409 `DRAFT_BASELINE_DRIFTED` 零部分写入并释放回 APPROVED（重试可成功）；预检后他人改版 `STALE_REVISION` 零写入；既有撤销后不可发布、审批摘要失效、基线漂移/影响阻断复用 |
| **T05 并发复核** | ✅ 通过（隔离，真实同步点） | `test_发布占用时驳回撤销重复发布均被拒` 扩展：占用期间详情与列表组状态 `PUBLISHING`（不回落 DRAFT）；并发 reject/revoke/publish 均 409 `DRAFT_PUBLISH_BUSY`；仅一次正式发布（2 版本行）+ `UPDATE` 审计；失败释放占位回 APPROVED（无永久锁定）；两并发发布仅一成功（既有） |
| **T06 发布与恢复** | ✅ 通过（隔离+组件）；真实浏览器待验 | 四项投影逐目标记录/单项失败/指定目标重放两次/回退重放复用既有 `test_投影执行器接线断开恢复与对账`、`test_回退保留历史与撤权事实并重放投影`、R4 恢复用例；**前端重放取消修复**（切换 releaseId / 切目标 / 连点，3 条先红后绿）；反查回原批次由 releaseId 读模型/过滤测试覆盖；`projection-replay.csv` |
| **T07 归档缺口** | ✅ 完成（结论+证据；P1 提案待 C1/业务评审） | 四组样本 `draft-audit.csv`；审批时间/变更前原文/画布来源/预检影响面逐项判定「未存储 vs 未展示」（均未存储，无非漏映射项；唯一漏映射 `PUBLISHING` 已修）；前端缺口文案补 1 测试；**ONT-09 JOIN 书面结论：设计边界**（`C1-review.md` §4，不擅改审批流） |
| **T08 回退与移交** | ✅ 代码/证据交付；下游联合待验 | 回退沿用既有副本式 `POST /api/v1/semantic/releases/{id}/rollback`（admin 整组路由；补普通/未授权 403）；保留历史/撤权事实/四项投影/重放不重复复用既有证据；`rollback.md`、`L2-handoff.csv`；交 A5/A4/B4 项与待验条件见 `verification.md` |

## 交付物

- 代码：`draft_change_service.py`（+PUBLISHING 映射）、`DraftProjectionsPanel.tsx`（重放取消/防重入）。
- 测试（均改既有文件，无新增文件）：`test_governance_write_route_auth.py`、`test_v152_int02_projection.py`、`test_v15_int02_draft.py`、`test_v152_ont07_canvas.py`、`test_v152_ont08_modeling.py`、`test_v152_ont_09_import_apply.py`、`DraftProjectionsPanel.test.tsx`、`DraftManagementTab.test.tsx`。
- 归档：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`、`draft-audit.csv`、`projection-replay.csv`、`C1-review.md`、`L2-handoff.csv` + `evidence/`。
- 提交：见 `summary.md`（本地分支，不 push / 不合并；先代码后归档）。
