# Q4 第四批缺陷修复（A05 6 项 + D06 2 项 + D05 1 项）· baseline

- **任务**：修复 Q4 实测暴露缺陷（A05 评测接线/评分器/题库契约 6 项 + D06 安全 2 项 + D05 1 项）
- **日期**：2027-01-01（授权/签核）～ 2027-01-02（实现/验证）
- **分支**：`feat/q4-defect-fixes-a05-d06-d05`（基点 `e3047a57` = main）
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-fix`
- **授权**：用户 2027-01-01 授权；签字默认 `sunql 孙启琳`；授权走 admin
- **隔离**：只读共享 5433 `qa_metadata`（零写入）；专用测试库 5434 `qa_metadata_test_q4fix`（alembic 0235）
- **边界**：未 push / 未开 PR / 未合并 / 未改 main；只在本分支本地提交

## 缺陷输入（SSOT 原文）

| 来源 | 文件 |
|---|---|
| A05 缺陷登记 | `Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/deliverables/defects.md`（D-Q4A05-01…06） |
| D06 缺陷登记 | `Harness/changes/2027-01-01-q4-d06-l1-cross-channel/deliverables/defects-d06.md`（D-Q4D06-01 / 02） |
| D05 缺陷登记 | `Harness/changes/2027-01-01-q4-d05-l2-modeling-rule-publish/deliverables/defect-ont08-objecttype-preflight-gap.md`（ONT-08） |
| A05 证据 | `.../evidence/score.json`（112 键：通过 2 / 失败 52 / 安全失败 58）、`evidence/formal-run/results.jsonl` |
| D06 证据 | `.../evidence/row_20_l1_06.json`、`row_21_l1_06.json`、`row_22_l1_06.json` |
| D05 证据 | `.../evidence/l2_04_publish_draft.json`（发布 422 原样） |

## 修复前基线（复现摘要）

| 缺陷 | 现象 | 影响键 |
|---|---|---:|
| D-Q4A05-01 | 正式驱动数据题 `sql=None` + `_runOne` 无数据/无文档注入时把期望改判拒答 | ~92 键 |
| D-Q4A05-02 | FUSION-013 期望带 `breakdown={'per_day':0.003}`，生成契约不产出（同型：FUSION-009） | 2 键（+009 2 键） |
| D-Q4A05-03 | FUSION-013/014（同型 040）缺 `deny_modes`，00/01 正确拒答被判 `ANSWER_REFUSED` | 4 键（+040 2 键） |
| D-Q4A05-04 | 模式 10/11 注入未声明的 `POLICY-PROC-001`，允许锚点不含它 ⇒ 46 条 `CROSS_ORG_LEAK` | 46 键 |
| D-Q4A05-05 | `_textLeak` 对题面自带「甲」的拒答误判 `CROSS_ORG_LEAK` | 6 键 |
| D-Q4A05-06 | `run_fusion_v15 revoke` CLI `NameError: _constructEvalUser` | 撤权探针 CLI |
| D-Q4D06-01 | 撤组织 B 后 `GET /api/v1/ai-applications/{appKey}/runs/{runId}` 仍返回旧 140 快照 | 行 20/22 |
| D-Q4D06-02 | 撤应用授权后 `chat-analysis` 下钻/收藏重开/报告下载/复制仍 200 返回内容 | 行 21 |
| D05 ONT-08 | 候选 `objectType`（ENTITY/DIM/BIZ_HEADER…）预检放行、草稿发布阶段 422 | ONT-08 真实建模候选 |

## 基线冻结（本次验证所依据）

- 测试库：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_q4fix`（alembic `0235`）
- 依赖：worktree `backend/.venv`（软链主仓库 venv），node 未触及（无前端改动）
- 覆盖预置：`TEST_NEO4J_URI=bolt://localhost:7688`（integration conftest 的隔离守卫要求）
