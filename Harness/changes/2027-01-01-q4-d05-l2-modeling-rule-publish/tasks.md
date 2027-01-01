# Q4-D05 · tasks ｜ 任务分解与执行记录

**任务**：Q4-D05 ｜ **日期**：2027-01-01 ｜ **候选**：`e09012c1`

## 1　任务分解

| # | 任务 | 状态 | 产物 |
|---|---|---|---|
| T1 | 读任务书/05/R18/D03/R13/B04；核对主线与分支 | 完成 | 本文件、baseline.md |
| T2 | 隔离库 5434 从 5433 只读克隆（pg_dump→pg_restore，193 表） | 完成 | baseline.md §1 |
| T3 | 建 ASGI 实测框架（q4d05_env.py：库名断言 + 身份头 + 脱敏请求日志） | 完成 | `tools/q4d05_env.py`、`logs/requests.jsonl` |
| T4 | L2.01 #1/#2：真实建模 v4（失败重试 + admin 跟踪）与普通用户 403 | 完成 | `tools/run_l2_01_modeling.py`、`evidence/l2_01_modeling*.json` |
| T5 | L2.02 #6/#5/#4/#7：RULE 候选普通接受 409 零写入、422、from-candidate 201 DRAFT、缺口登记 | 完成（#5 待验缺口） | `tools/run_l2_02_rule_chain.py`、`deliverables/l2-02-missing-definition-gap.md` |
| T6 | L2.02 #3：分组候选处置（accept/modify/reject/merge/term/重复）+ 双向查询 | 完成 | `tools/run_l2_02_candidates.py`、`run_l2_02_candidates_b.py` |
| T7 | L2.03 #8/#10：画布→草稿（来源 null 不按键前缀推断）、预检冲突码、撤销、无权、JOIN 边界 | 完成 | `tools/run_l2_03_canvas_drafts.py` |
| T8 | L2.03 #9：模板导入往返/幂等/缺行不删/发布/导出 | 完成 | `tools/run_l2_03_templates.py` |
| T9 | L2.04 #11：真实草稿键批准发布（含 objectType 缺陷暴露；#35 修正后发布 200） | 完成 | `tools/run_l2_04_publish_11*.py`、`deliverables/defect-ont08-objecttype-preflight-gap.md` |
| T10 | L2.04 #12：规则四眼/顺序/PUBLISHED 可执行；绑定隔离应用 + D1-D7 边界样本 | 完成 | `tools/run_l2_04_app_binding_12.py`、`evidence/l2_04_app_binding.json` |
| T11 | L2.05 #13/#14：同身份 PDF/Excel 回查、恢复前版副本式、重放投影两次、跨批拒绝 | 完成（R3 历史断言待验） | `tools/run_l2_05_*.py`、`evidence/l2_05_*.json` |
| T12 | 规则回滚演练 + 锁定最终生效规则摘要 + 5433 只读核对 | 完成 | `tools/run_rule_rollback_lock.py`、`evidence/rule_rollback_and_lock.json` |
| T13 | 前端 RULE 候选组件单测复跑（缺定义/非法定义禁用与重新建模提示） | 完成 | `logs/vitest_ontologyModelingRule.log`（13 passed，exit 0） |
| T14 | 生成逐行实测表（17 行）+ R18 台账副本 + 交接件 | 完成 | `tools/gen_deliverables.py`、`deliverables/*.csv`、`handoff-a05-d06-d08.md` |
| T15 | 自检（py_compile、ruff、git diff --check）并本地提交 | 完成 | verification.md §3、commit |

## 2　执行纪律

- 不写 5433（全程只读；前后读数一致 `sharedUnchanged=true`）；
- 不写 Oracle/MySQL 生产实例（本包未连接）；
- 不改 `frontend/src/i18n/*.ts`、不改题签/争议登记数据、不改产品代码；
- 不代签、不自动合并、不 push、不开 PR；
- 全部真实 ID 来自 DB/API 回读（未伪造）；失败记录保留（`logs/run_l2_05_restore_14b.log` exit 1 为真实失败：compile 500）。
