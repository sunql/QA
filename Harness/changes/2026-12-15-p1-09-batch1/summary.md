# P1-09 AI 评测中心（首批题库）— V1.2 批次汇总

## 工作包信息

```
工作包  P1-09 AI 评测中心（首批题库）（派单序号 08/09，V1.2 增量）
基线    main 8a8ab85e
分支    feat/p1-09-eval-cases（未 push）
结论    首批 40 题 + 300 名册 + 160 计划 + 离线校验器已交付；
        ★已批准题数 = 0（未经业务确认）⇒ 发布基线仍阻塞
```

## 实际改动文件（**全部新增**，无既有代码改动）

| 文件 | 内容 |
|---|---|
| `backend/scripts/eval/fusion/schema.py` | 题目契约 `fusion-case-v1` + 离线校验（13 类原因码） |
| `backend/scripts/eval/fusion/procurement_fixture.py` | 采购 D1～D7 模拟夹具 + 确定性聚合 |
| `backend/scripts/eval/fusion/__init__.py` | 包说明（离线纪律） |
| `backend/scripts/eval/build_fusion_cases.py` | 题库生成器（自校验后写盘） |
| `backend/scripts/eval/validate_cases.py` | 离线校验器 CLI（只读；退出码 0/1/2；报告含行号） |
| `backend/scripts/eval/fixtures/fusion/{cases,roster,plans}.jsonl` | 40 / 300 / 160 行 |
| `backend/app/tests/unit/test_p1_09_cases.py` | 21 条单测（X01–X08 + 夹具边界 + CLI 正负例） |

无迁移、无 DB 写入、无接口变更、无模型调用。

## 未重写的现有能力（复用）

A5 检索评测执行器（`run_eval.runEval` / `resolveCorpus` / `--corpus-only` 语料口径）、
检索评测只读 API（列表 / 详情 / compare）、`metrics.py` 指标与对比、A5 检索金标
`golden.json`（旧格式保持可读）、语料与阈值。

## 测试结果

| 集合 | 结果 |
|---|---|
| `app/tests/unit/test_p1_09_cases.py` | **21 passed**（exit 0） |
| 校验器 CLI 正例 | exit 0（40 有效 / 300 名册 / 160 计划全通过） |
| 校验器 CLI 负例（注入缺陷） | exit 1，报告含行号与原因码 |
| 定向覆盖率（fusion 包 + 校验器） | 87%（schema 90% / fixture 98% / validate_cases 79%） |
| `git diff --check` | exit 0 |

## 专项交付物

| 文件 | 内容 |
|---|---|
| `source-map.csv` | 181 行：旧题库逐题归属/迁移/复用决定（A5 金标 85 + 语料 55 + 新融合题 40 + 候选 260） |
| `handoff-p0-05-ont-06.json` | 交 P0-05 / ONT-06：同一批 case_id、校验命令、三个文件的 SHA-256 前 16 位摘要、已批准数 |
| `Harness/changes/2026-12-15-p1-09-batch1/` | baseline / design / tasks / verification / rollback / summary |

## 验收矩阵结论（X01–X08 全绿）

| 编号 | 结论 |
|---|---|
| X01 | 重复 ID / 换名复制 ⇒ 报冲突，**不扩充分母** |
| X02 | 缺身份 / 快照 / 时间 ⇒ 禁止进入正式集合 |
| X03 | 40 题 × 4 模式 = **160 唯一计划行**（未执行 ≠ 结果） |
| X04 | 待审 / 驳回**不计批准**；已批准无凭据 ⇒ 拒绝 |
| X05 | 负例带真值 ⇒ 报安全失败 |
| X06 | D1～D7 聚合与期望逐项一致（A 2 行 60 件 / 甲 1 行 30 件 / A+B 3 行 140 件） |
| X07 | 300 题名册去重（含首批 40，不累计为 340） |
| X08 | 旧检索记录仍可读，旧数据不被改写 |

## 未解除阻塞 / 待决

1. **业务确认为 0**：40 题全部 `review_status=candidate`；D1～D7 为**模拟夹具**，
   需采购确认；条款题真值（`FUSION-016`～`020`）当前为占位。
   ⇒ **发布基线仍阻塞**，不得把「结构有效 40」说成「批准 40」。
2. **260 条候选题**只登记责任人与缺失输入，未凑数。
3. **真实评分与门槛判定**：需各入口可复跑（G3/G5），本批不签署、不伪造分数。
4. **R2～R4 后续登记**（见 `tasks.md` T08）：结果归一、证据匹配、人工复核、
   退化门禁与恢复接口 —— 本批**不**开发第二套评分平台。
5. **题号正式化**：候选题号 `CAND-xxxx` 待分配正式 `FUSION-xxx`。
