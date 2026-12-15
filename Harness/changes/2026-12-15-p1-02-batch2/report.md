# P1-02 交付报告

> 分支 `feat/p1-02-knowledge-service`（基点 `6bbbcb82`）· 工作区 `.worktrees/b2-p102/`

## 状态

**DONE_WITH_CONCERNS** —— T01–T07 完成（编排层与契约层），**T08 部分完成**；
3 项登记项（接线迁移 / 端到端金标 / 全量回归）未做，见 `summary.md` §4。

⚠️ 实现代理在收尾阶段被 API 限流（429）中断：**主体代码已分阶段提交**（4 个提交），
但归档缺 5 份、且两处修正未落盘（详见 `verification.md` §2）⇒ **由主控接手补齐并复跑**。

## 提交

| 提交 | 内容 |
|---|---|
| `8198bdf2` | feat(p102): T04/T05 —— 取数预算与秩融合排序 |
| `154ad19f` | docs(p102): 现状核查与设计（baseline / design / entry-map） |
| `97c90363` | feat(p102): T02/T07 —— 金标与效果指标 |
| `081b6029` | feat(p102): T03 统一取数编排 + **fail-closed 收窄** + 来源路标注（主控接手补完） |
| （后续） | docs(p102): 归档补齐 —— tasks / verification / rollback / summary / report |

## 实测（主控复跑）

| 命令 | 结果 |
|---|---|
| `pytest -q -p no:randomly app/tests/unit/test_knowledge_unified_service.py` | **19 passed** in 10.40s |
| `pytest -q -p no:randomly app/tests/unit/ -k "knowledge or goldset or fusion or budget"` | **394 passed** in 214.82s |

环境：专用库 `qa_metadata_test_p102`（5433，head `0213`）、测试 Neo4j 7688。

## 顾虑

1. **本包未接线**：只交付编排层与契约，三条入口的迁移见 `entry-map.csv` ⇒ 线上行为与基线一致（零风险，但收益也未落地）。
2. **越权防线是本包的核心**，主控补的 fail-closed 修正**必须进 CI 回归**（`test_invisibleEntityKeysYieldEmptyResult` 等 3 条）。
3. 本包**未新增迁移** ⇒ 与批次内其它包无迁移号冲突。
4. 全量回归未跑 ⇒ 留给 CI。
