# A04 · P1-09 采购评测题审核与评分器 — 回退演练

```
演练脚本 /tmp/a04_rollback_drill.py（构造件，只复制夹具到临时目录，**不动仓库夹具**）
执行日期 2026-12-17
```

## 1. 回退对象

| 项 | 内容 |
|---|---|
| 上一审核快照 | `approved-manifest.json`（版本 V0）＋ `cases.jsonl` / `roster.jsonl` / `plans.jsonl` 三源文件 SHA-256 |
| 未决争议 | 12 项口径争议登记（`disputes.py`）——**回退不得丢失未决争议** |
| 历次成绩 | 评分结果按运行文件留存；**回退不覆盖既有结果文件**（新结果另存文件名） |

## 2. 演练步骤与实测输出

```bash
cd backend && .venv/bin/python /tmp/a04_rollback_drill.py
```

| 步骤 | 动作 | 实测输出 |
|---|---|---|
| V0 | 对当前夹具生成批准快照 | `rc=0 approvedCount=0 setSha=e3b0c44298fc1c14 manifestSha=88e6d6c302d21cf1` |
| V1 | **模拟业务裁定改写真值**（`FUSION-001` 的 `overdue_rows` 期望值 → 999） | `rc=0 approvedCount=0 setSha=e3b0c44298fc1c14 manifestSha=2036c2295e065508` ⇒ **哈希变了** |
| V2 | **恢复上一快照**（还原 `cases.jsonl`） | `rc=0 manifestSha=88e6d6c302d21cf1 restored=True`；`casesShaUnchanged=True` |

结论：

- 真值变更 ⇒ `manifestSha256` / `approvedSetSha256` 变 ⇒ **必须出新版本**（旧结论对新期望值无效）；
- 恢复 ⇒ 哈希回到 V0，**未决争议与历次成绩不受影响**；
- `approvedSetSha256` 在批准为空时恒为 `sha256(空串)=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
  （**空集有确定哈希**，不写「0」）；真正的版本判别靠 `manifestSha256` 与三源文件 SHA-256。
- ⚠️ `manifestSha256` 随**清单结构**变化（评审整改后快照新增 `gapCodes` / `approvedWithOpenGaps` /
  `approvedReadyCaseIds`）⇒ 归档里记录的哈希以**当次生成**的为准（当前 `88e6d6c302d21cf1…`）。

## 3. 可复现性

```bash
cd backend && .venv/bin/python -m scripts.eval.p1_09_review manifest --out /tmp/m1.json
cd backend && .venv/bin/python -m scripts.eval.p1_09_review manifest --out /tmp/m2.json
```
实测：两份清单除 `generatedAt` 外**完全一致**，`manifestSha256` 相同
⇒ 清单哈希覆盖除 `generatedAt` 外的全部字段，同内容可复现。

## 4. 代码级回退

| 变更 | 回退方式 | 影响面 |
|---|---|---|
| 新增 9 个脚本/模块 + 1 个测试文件 | `git revert <commit>` 或删除新增文件 | **零既有改动** ⇒ 回退不影响主干功能 |
| 既有夹具（`cases/roster/plans.jsonl`） | **未改动** | 无需回退 |
| 迁移 / API / 前端 / 配置 | **本包无** | 无 |

⚠️ 本包**无生产发布动作**，故无生产回退；**不启用**任何生产流量。

## 5. 回退后必须保留的记录

1. 缺件表（`approval-gap.csv`）与 12 项未决争议（**不得因回退而清空**）；
2. 历次评分结果（重跑另存文件名，不覆盖）；
3. `approved-manifest.json` 的历史版本（真值改一版 ⇒ 新增一版清单，不改写旧版）。
