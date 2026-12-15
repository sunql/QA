# P0-03 交付报告

> 分支 `feat/p0-03-pdf-parsing`（基点 `6bbbcb82`）· 工作区 `.worktrees/b2-p003/`

## 状态

**DONE_WITH_CONCERNS** —— 区域路由主体完成（混排页补 OCR 缺失区域 + 旋转烘焙 + 坐标逆变换 + 去重）；
**T05 表格恢复未完成**；**T07 质量验收未通过**（清晰扫描 97.3% 达标，但混排 87% / 表格 37.5% / 图纸 43.3% 未达 95%）。

⚠️ 实现代理在收尾阶段被 API 限流（429）中断，**主控接手**：提交了未提交改动 + 新脚本，补跑了本地测试与
真实 sidecar 评测，补齐归档。

## 提交

| 提交 | 内容 |
|---|---|
| `3e147c1a` | feat(p003): PDF 混合解析区域路由 —— 混排页补 OCR 缺失区域 |
| `01a84d6c` | feat(p003): 混合文档区域路由补丁 + 区域样本集/评分脚本（T01/T02/T07 工具链） |
| （后续） | docs(p003): 归档补齐（baseline/design/tasks/verification/rollback/summary/report + page-diff + 评测证据） |

## 实测（主控复跑）

| 命令 | 结果 |
|---|---|
| `pytest -q -p no:randomly app/tests/unit/test_pdf_region_{corpus,crop,router}.py` | **39 passed** |
| `pytest -q -p no:randomly app/tests/integration/test_p0_03_acceptance.py` + unit | **21 passed** |
| 真实 sidecar（qa-parse-engine）`run_pdf_region_eval` | 30 份样本 **30 成功** |
| `pdf_region_metrics` | 54 页：合计准确率 **0.8336**（text 1.0 / scan 0.9727 / mixed 0.8695 / table 0.375 / drawing 0.4333） |

## 顾虑

1. **T07 未达标**：混排 / 表格 / 图纸三组 < 95% —— 已写进 `verification.md` §2.1，**不得宣称通过**；
2. **T05 表格恢复未做**（C05 未执行）；
3. 样本为**合成** 30 份（非真实脱敏业务件），需业务确认是否接受；
4. 全量回归未跑 ⇒ CI 裁决；
5. 本包**无迁移** ⇒ 与批次内其它包无迁移号冲突。
