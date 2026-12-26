# V1.5.2 C4 · ONT-08 归档目录

- `baseline.md` — 基线、环境、T01 差异表（C01–C09 改动前状态）
- `design.md` — 候选→草稿/审阅映射、接口契约、交接字段、已知限制
- `tasks.md` — T01–T08 与 C01–C09 逐条结论 + 证据节点
- `verification.md` — 命令、退出码、实测结果、真实模型基线、待验项
- `rollback.md` — 停用 / 回退 / 批量作废 / 草稿撤销 / 异常处置
- `summary.md` — 结论、未决项、下游交接、复跑条件
- `modeling-trace.json` — 交 C1 / B2 / A5 的运行号、候选映射、成功与拒绝样例
- `candidate-score.csv` — 真实模型首轮基线与人工真值逐类对照（非正式准确率）
- `baseline-run.json` — 真实模型基线原始结果（run + metrics + candidates，脱敏标识）
- `tools/baseline_to_score.py` — `baseline_run.py` 原始输出 → `candidate-score.csv`
- `tools/build_modeling_trace.py` — 真实模型基线输出 + 契约映射 → `modeling-trace.json`

> 前置同主题归档：`Harness/changes/2026-12-24-v15-ont08/`（V1.5.1 候选存储与基线，
> 其 `tools/baseline_run.py` 本轮复跑）；本目录只记 V1.5.2 增量。
