# R15 · 验证记录（C01–C09）

- **候选**：`fe2fe77e` + 本单提交 `c205e74c`（fix）+ `91b6b486`（test）（分支 `feat/v152-r15`，未 push）
- **环境**：隔离真实 PostgreSQL `qa_metadata_test_v152_r15`（port 5434）、`TEST_NEO4J_URI=bolt://localhost:7688`、Milvus 测试隔离、`python3 ~/.qa-tools/qa_pytest_lock.py` 互斥；**未触碰 5433 生产库/生产服务**
- **开关**：`ENABLE_KNOWLEDGE_DRAFT=true`、`ENABLE_SEMANTIC_RELEASE=true`；路由守卫文件另开 `ENABLE_ONTOLOGY_MODELING=true`
- **角色别名**：admin（`v152c1-admin` / 本地默认桩 / `ont08-admin`）；普通 `user`（`v152c1-plain` / `int02-plain`）；未授权 `guest`（`int02-guest`）
- **迁移**：head `0233`，无新增/修改

## 1. 后端测试（真实 PostgreSQL + 完整 API 链路）

命令模板：

```bash
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r15' \
V152_C5_EVIDENCE_DIR=<evidence> V152_C3_EVIDENCE_DIR=<evidence> \
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest <files> -q -p no:randomly
```

| 批次 | 文件 | 结果 |
|---|---|---|
| 基线（改动前） | `app/tests/integration/test_governance_write_route_auth.py` | **120 passed**，exit 0（81.35s） |
| 后端批 1 | `app/tests/unit/test_v15_int02_draft.py`、`app/tests/integration/test_v152_int02_projection.py`、`app/tests/integration/test_v15_int02_draft.py`、`app/tests/integration/test_governance_write_route_auth.py`、`app/tests/integration/test_v152_ont08_modeling.py` | **190 passed**，exit 0（512.05s） |
| 后端批 2（画布/模板/语义/R4 回归 + 证据） | `app/tests/integration/test_v152_ont_07_canvas.py`、`app/tests/integration/test_v152_ont_09_import_apply.py`、`app/tests/integration/test_v152_int02_semantic_draft.py`、`app/tests/integration/test_v152_r4_batch_recovery.py` | **32 passed**，exit 0（43.32s） |
| 定向先红 | `test_v152_int02_projection.py::test_发布占用时驳回撤销重复发布均被拒`（修复前） | **1 failed**，exit 1：`assert 'DRAFT' == 'PUBLISHING'`（同 syncpoint 列表亦 DRAFT） |
| 定向后绿 | 同上 + 新增断言（详情/列表组状态、发布数、审计） | 1 passed（在批 1 内） |
| ruff / diff | `ruff check <changed py>`；`git diff --check` | All checks passed；diff-check-ok |

## 2. 前端测试与构建

| 套件 | 命令 | 结果 |
|---|---|---|
| 定向草稿页 | `npx vitest run src/tests/DraftManagementTab.test.tsx src/tests/DraftProjectionsPanel.test.tsx src/tests/draftLinks.test.ts src/tests/knowledgeDraftsApi.test.ts src/tests/ontologyModelingActions.test.tsx` | **44 passed**（5 files），exit 0 |
| 定向先红 | 修复前 `DraftProjectionsPanel.test.tsx` | **3 failed / 5 passed**（切 releaseId 未 abort 且旧响应回写；切目标未 abort；连点调用 2 次） |
| 全量 + 覆盖率 | `npx vitest run --coverage > <log> 2>&1; echo $?` | **368 files / 3696 tests passed**；Funcs **82.64%**（≥80%）；摘要无 `Errors` 行；exit 0（`/tmp/r15-fe-coverage.log`） |
| 构建 | `npm run build` | 成功（tsc -b && vite build，12.70s，exit 0） |

## 3. 人工浏览器 / 联合验收（待验，不伪造、不代签）

| 项 | 状态 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|---|
| T03 真实浏览器三入口走查（AI 建模 / 画布 / Excel 模板 → `/ontology?tab=drafts`，刷新与反查；模板含两类一边/PROPERTY/JOIN/跨域/重复；窄屏/键盘） | **待验** | 本环境无授权的隔离登录部署与浏览器账号（端口 8000/5173 为共享容器，非授权隔离环境）；后端真实 API 链路已覆盖三入口与读回，组件测试覆盖深链/列表/详情 | C5（浏览器）+ C2/C3/C4（独立来源样本） | 隔离部署（测试库 + 真实登录账号、不拦截 HTTP）后执行 ONT-10/ONT-09 浏览器流程并留存脱敏截图+网络回执 |
| T07 / L2.03–L2.05 联合签认与真实业务身份 | **待验** | 需 R18 环境、业务批准题与 A4/A5/B4 联调；本单不能代签 | R18（D 总控）/ A5 / A4 / B4 | 按 R18 附录 L2.03–05 与真实身份执行；本单 `L2-handoff.csv` 为输入 |
| T06 恢复前版后“卡片/树/画布/问答”跨面复验 | **部分待验** | 隔离测试已覆盖：ACTIVE 恢复、权威关系/类、有效期、缓存失效、4 投影、重放两次不重复（`test_回退保留历史与撤权事实并重放投影`、R4 `TestR4RollbackRecovery`）；跨面卡片/树/画布/问答真实联验属 L2.05 | A5 / C5 / C2 | 隔离部署 + L2.05 同身份起点/终点查询与回查 |

## 4. C01–C09 矩阵（预期 / 实际 / 证据 / 结论）

| 编号 | 检查项 | 结论 | 预期 vs 实际 | 证据（同候选 `fe2fe77e`+本单） |
|---|---|---|---|---|
| R15.C01 | 基线 | ✅ 通过 | HEAD `fe2fe77e…` 工作区干净；起始 guard 120 passed；第一处不符 `_toGroupView` 缺 PUBLISHING（RED 复现）；无 mig 变更 | `baseline.md`；`git rev-parse HEAD`；基线运行 exit 0 |
| R15.C02 | 复核读模型 | ✅ 通过 | 历史全空⇒`releaseId=null` 非冲突（未记录）；空值+非空/多值⇒`null`+`releaseIdConflict=true`+告警且不被 releaseId 反查；不把 `baseReleaseId` 当结果；预检只排本批、另批冲突仍报；**占用期组状态 PUBLISHING（修复前 DRAFT ⇒ 先红后绿）** | `test_v152_int02_projection.py`（读模型/过滤/占用/预检）；`C1-review.md` §1；批 1 exit 0 |
| R15.C03 | 三入口走查 | ⚠️ 部分通过（隔离通过；真实浏览器待验） | 建模→`AI_MODELING`/`candidate:<id>`+列表；画布→`sourceType/sourceRef=null` 不按键推断+列表；模板→`TEMPLATE_IMPORT`/`previewDigest`+`baseReleaseId`+列表；模板两类一边/重复/跨域/JOIN 既有 R4/ONT-09 用例复跑通过；6 条写路由进 `_WRITE_ROUTES`；user/guest 403×12 + 回滚 403；`preflight` 按契约零写入读面（登录 200，已记分歧） | `test_v152_ont08_modeling.py::test_relation_candidate_accepts...`；`test_v152_ont_07_canvas.py::test_canvas_relation_draft...`；`test_v152_ont_09_import_apply.py::test_重复提交...`；`test_v15_int02_draft.py::test_草稿写路由...403`；`test_governance_write_route_auth.py`；`C1-review.md` §2 |
| R15.C04 | 预检与审批 | ✅ 通过（隔离） | 批准后 APPROVED 且 ACTIVE/快照不变（旧查询不切换）；驳回后发布 409 `DRAFT_NOT_APPROVED`；过期基线 409 `DRAFT_BASELINE_DRIFTED` 无部分写入、占位释放 APPROVED、恢复基线后重试成功；预检后他人改版 `STALE_REVISION` 零写入 | `test_v15_int02_draft.py::test_批准停留待发布_驳回不可发布_过期基线无部分写入`、`::test_预检后他人改版报陈旧修订`；既有撤销/摘要失效用例；批 1 exit 0 |
| R15.C05 | 并发复核 | ✅ 通过（隔离，真实同步点） | 占用期 reject/revoke/publish 均 409 `DRAFT_PUBLISH_BUSY`；读详情/列表组状态 `PUBLISHING`；仅 1 次正式发布（2 版本行）+ `UPDATE` 审计；失败释放占位回 APPROVED（无永久锁定）；两并发发布仅一成功 | `test_v152_int02_projection.py::test_发布占用时驳回撤销重复发布均被拒`；`evidence/rejection-samples.json`；`test_v15_int02_draft.py` 批 1 |
| R15.C06 | 发布与恢复 | ✅ 通过（隔离+组件）；真实浏览器待验 | 发布回执四目标与投影状态分列；断开/失败不报成功；指定目标重放两次不重复（4 行唯一）；`releaseId` 反查回原批次；回退副本式保留历史/撤权/无重复关系/缓存失效；**前端迟到响应不覆盖新目标**（3 条先红后绿） | `test_v152_int02_projection.py::test_投影执行器接线断开恢复与对账`、`::test_回退保留历史与撤权事实并重放投影`；R4 `TestR4RollbackRecovery`；`projection-replay.csv`、`evidence/draft-release.json`、`evidence/projection-check.csv`；前端 `DraftProjectionsPanel.test.tsx` 8 passed |
| R15.C07 | 归档缺口 | ✅ 通过（结论+证据；P1 提案待评审） | 成功/拒绝/过期/投影失败四组样本（`draft-audit.csv`）；审批时间/变更前原文/画布来源/预检影响面均判定**未存储**且已如实标注（非漏映射）；唯一漏映射 PUBLISHING 已补；**JOIN 属设计边界**（显式 409 不静默；既有 `/ontology/joins` admin 路径；P1 契约扩展建议） | `draft-audit.csv`；`C1-review.md` §4–§5；前端 `DraftManagementTab.test.tsx::归档缺口如实标注...`；`test_join与不支持字段显式拒绝不静默丢弃` |
| R15.C08 | 回退 | ✅ 代码/证据完成；生产恢复演练待验 | 按现有副本式 `POST /api/v1/semantic/releases/{id}/rollback`（admin 整组路由，user/guest 403）；历史不删、撤权事实不回退；恢复版 4 投影 4 行、SEMANTIC 重放两次不重复、不覆盖他批 | `test_v152_int02_projection.py::test_回退保留历史与撤权事实并重放投影`；R4 `TestR4RollbackRecovery`；`test_v15_int02_draft.py::test_草稿写路由...`（rollback 403）；`rollback.md` |
| R15.C09 | 交接 | ✅ 完成（未实测项已单列） | 六件套 + 4 附件 + evidence；待验项列责任人/复跑条件；新增测试节点交 B5 | `summary.md`、`tasks.md`、`L2-handoff.csv`、`C1-review.md` |

## 5. 未实测 / 跳过（不当作通过）

1. 真实浏览器与真实登录身份三入口走查（T03/T07）—— 待 C5/C2/C3/C4；复跑条件见 §3。
2. L2.03–L2.05 联合验收与业务签认（交 R18）—— 待 A5/A4/B4/C5；本单未代签 G1–G5。
3. 生产环境回退恢复演练 —— 无生产授权；待发布负责人按 `rollback.md` §2 执行。
4. `test_v152_ont_09_import_apply.py` 的 C05「PROPERTY/JOIN 完整模板重建导出」仍为既有部分通过（C1-3 契约边界，非本单引入）；本单未改。
5. 若系统配置 `AUTH_MODE=real` 下的无凭据直调（401/403）未单独构造；本单验证了 stub 角色 `user`/`guest` 的 403 与 `requireAdmin` 依赖声明（守卫文件）。

## 6. 证据文件

- 机器证据：`evidence/draft-release.json`、`evidence/projection-check.csv`、`evidence/rejection-samples.json`、`evidence/L2-handoff.csv`、`evidence/batch-recovery.json`（若存在）、`evidence/import-batch.json`（若存在）
- 交接附件：`draft-audit.csv`、`projection-replay.csv`、`C1-review.md`、`L2-handoff.csv`
