# Q4-A05 · rollback（回退方案）

## 1　变更面

| 面 | 内容 | 是否可回退 |
|---|---|---|
| 产品代码 / 迁移 | **无**（不改 `backend/app/**`、不改 `backend/alembic/**`、不改冻结 K 候选） | 无需回退 |
| 题库 / 签核 / 争议 / 真值数据 | **无**（不改 `fixtures/fusion/*.jsonl`、不改 `disputes/truth_status/sources`） | 无需回退 |
| 本包产物 | `Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/**`（tools/evidence/logs/deliverables/artifacts/六件套） | `git revert <本包提交>` 或丢弃目录 |
| R18 台账 | `Harness/changes/2026-12-27-v152-r18/L2.csv` **仅 L2.06 三行**（step 15/16/17） | `git checkout <base> -- Harness/changes/2026-12-27-v152-r18/L2.csv` |
| 隔离库 5434 | `qa_metadata_test_q4a05`：写入 `llm_config`（克隆）+ `system_config` 1 行 + `document_catalog` 2 行 + `v14a05_proc.proc_order_line` + 若干运行日志 | 丢弃隔离库即可（`DROP DATABASE qa_metadata_test_q4a05`） |
| 共享 5433 | **零写入**（全部 SELECT） | 无需回退 |
| 外部模型/费用 | 仅本地 oMLX（`127.0.0.1:8888`，`Qwen3.8-27B-4bit`，`cost_per_1k_*=0`）⇒ 费用 0 | 无需回退 |

## 2　回退命令

```bash
# 回退本包提交（保留隔离库现场以便复核）
git revert <commit-sha>

# 仅回退 R18 L2.06 三行
git checkout d9c8473b -- Harness/changes/2026-12-27-v152-r18/L2.csv
```

## 3　重新执行条件

若需重跑（例如修复 §4 已知结构性缺陷后重锁候选）：
1. 以**新候选 SHA**（重锁 K）重算样本/签核绑定（若题库未变，指纹仍为 `e004c819…dfa410`）；
2. 用**新输出目录**（正式驱动拒绝覆盖既有目录）；
3. 按同一 `formal40` 计划闸门（`--today 2027-01-01 --model-ref <签核绑定模型>`）→ 正式执行 → 评分。
