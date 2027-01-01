# Q4-A05 · tasks（任务清单与状态）

| # | 步骤 | 状态 | 证据 |
|---|---|---|---|
| T1 | 冻结候选 SHA / 镜像摘要 / 依赖锁 / 数据快照 / 角色 / 模型 / 规则包 / 文档版本 | ✅ | `evidence/baseline-freeze.json`、`baseline.md` |
| T2 | 确认 28 题审批、12 争议裁定、锚点齐备（`validate_cases` + `p1_09_review precheck`） | ✅ | `logs/validate_cases.log`（exit 0）、`logs/precheck.log`（exit 0）、`evidence/precheck-gaps.csv` |
| T3 | 隔离库准备（5434 空白库 + 只读克隆 llm_config / 受控名单） | ✅ | `evidence/clone-llm-config.json` |
| T4 | 生成正式计划（`formal40`，28 题 / 112 唯一键，闸门全开） | ✅ | `artifacts/plan-formal40/`、`logs/plan-formal40.log`（exit 0） |
| T5 | **真实执行** 00/10/01/11 × 28 题 = 112 条唯一主记录 | 见 verification | `evidence/formal-run/`、`logs/formal-run.log` |
| T6 | 按原 G2 口径评分（融合正确率 / 引用准确率 / 核心指标 / 事实证据 / 权限泄漏；合法拒绝单列） | 见 verification | `evidence/score.json`、`evidence/g2-metrics.json`、`deliverables/per-row-results.csv`、`deliverables/mode-stats.csv` |
| T7 | 四模式结果表与模式对照（同快照） | 见 verification | `deliverables/mode-results.csv`、`evidence/mode-diff.csv` |
| T8 | L2.06 负面用例（撤原件权限 / 超时 / 错误引用 / 重试不重复计分） | 见 verification | `evidence/negative-probes.json`、`evidence/revoke-*.json` |
| T9 | 同步 R18 L2.06 三行（只填 L2.06） | 见 verification | `Harness/changes/2026-12-27-v152-r18/L2.csv` |
| T10 | 交 D07 失败样本、交 D08 成绩与逐行证据 | 见 verification | `deliverables/handoff-d07-failures.md`、`deliverables/handoff-d08-score.md` |
