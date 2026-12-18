# A04 · V1.4 回退方案

```
对象      ① 批准题清单（approved-manifest.json）② 评分器版本（SCORER_VERSION）
批次      v14-a04-2026-12-18
代码提交  30ca1938
基线      55a8f2db（= #236 成果所在 main）
```

## 1. 回退目标（任务书 §6：恢复上个已批准清单及评分版本，保留本批差异和实际审批记录）

| 目标 | 当前值 | 回退值 |
|---|---|---|
| 批准题清单 | `manifestSha256 = 6be3e5a4125bbff587014500ca019a82979c5204b63a31d88c7a52fa14d8a139` | `8767af797b2352f63f1086cae02b2b57fa8e55ba61c01dfe0a099d88903a106a`（#236 快照） |
| 已批准题集合 | **空集**（`approvedSetSha256 = sha256(空串)`） | **空集**（同一值）⇒ **无已批准清单需要恢复** |
| 评分器版本 | `fusion-scorer-v1.4.0` | V1.3 **无版本号**（`scoring.py` 未暴露版本常量） |
| 评分判定逻辑 | 与 V1.3 **完全一致**（本包只加了 `SCORER_VERSION` 常量与报告里的 `scorerVersion` 字段，**未改任何判定/门禁/阈值**） | 同左 ⇒ 旧评分结论**语义上仍成立** |

> ⚠️ **本包没有「上个已批准清单」可恢复** —— 业务批准 = 0 是既定事实，
> 两版快照都是**空集**（同一 `sha256(空串)`）。⇒ 回退的**实质内容**是：
> ① 回到 V1.3 的快照内容（批次 / 两集合 / 模型维度字段消失）；
> ② **保留**本批差异与实际审批记录（见 §3）。

## 2. 回退步骤（可复跑）

```bash
cd $WT
# ① 回退代码（保留本批差异记录：先导出档案，再回退）
git tag -f archive/v14-a04-2026-12-18 30ca1938      # 便于找回本批产物
git checkout 30ca1938^ -- backend/scripts/eval backend/app/tests/unit
# ② 重取 V1.3 快照（内容应与 #236 归档逐字节一致）
cd backend
.venv/bin/python -m scripts.eval.p1_09_review manifest --out /tmp/rollback-manifest.json
python3 - <<'PY'
import json
a = json.load(open('/tmp/rollback-manifest.json'))
b = json.load(open('../Harness/changes/2026-12-16-v13-a04-p1-09/approved-manifest.json'))
print('manifestSha256 一致：', a['manifestSha256'] == b['manifestSha256'])
print('approvedSetSha256 一致：', a['approvedSetSha256'] == b['approvedSetSha256'])
PY
# ③ 恢复本批差异（本目录已随归档提交，不随代码回退丢失）
```

**回退判据**：回退后 `manifestSha256` 必须回到 `8767af79…106a`；
`approvedSetSha256` 恒为 `e3b0c442…b855`（空集，两版相同）。

## 3. **保留**本批差异与实际审批记录（任务书硬要求）

回退**不得**抹掉下列内容：

| 保留项 | 位置 | 内容 |
|---|---|---|
| 本批差异（缺件表） | `Harness/changes/2026-12-17-v14-a04/approval-gap.csv` | **473 行**（#236 的 433 行 ＋ 40 行 `MODEL_REF_UNBOUND`） |
| 本批差异（两集合） | `prerun-set.csv` / `official-set.json` | 预跑 40 题（`official=false`）/ 正式 0 题 |
| 本批差异（执行形态） | `action-replacements.csv` | 34 只读 / 6 场景置备 / **0 动作执行** |
| 本批差异（批次身份） | `approved-manifest.json` 的 `batch` 段 | 批次号 `v14-a04-2026-12-18`、评分器版本、样本指纹、题库指纹 |
| **实际审批记录** | `approval-gap.csv` 的 `review_status` / `reviewer_ref` 列 + `approved-manifest.json` | **40/40 `candidate`，`reviewer_ref` 全空，已批准 0** —— 这是**本批唯一的审批事实**，回退不得改写 |
| 本批测试证据 | `verification.md` | 92 / 149 / 34 例的实测退出码与输出 |

> ⚠️ 「实际审批记录」当前为**空**（0 条批准）。若将来业务签核，
> **签核记录只增不改**：回退不得把已签核题退回 candidate，
> 必须改为「按新版本重新核验适用性」（`approvalApplicability`）。

## 4. 评分版本回退（若将来升版 `SCORER_VERSION`）

1. 恢复旧 `SCORER_VERSION` 常量 ⇒ 旧评分报告的 `scorerVersion` 与新版本**并存可比**；
2. **旧批次的评分结论不因回退而失效**（判定逻辑未变时）；若判定逻辑变过，
   旧结论只能作为**历史记录**引用，**不得**作为当前批次的结论；
3. 回退后必须重跑 `p1_09_review score` 并记录新的 `manifestSha256` 与批次号。

## 5. 不涉及回退的项

| 项 | 原因 |
|---|---|
| 数据库 / 迁移 | 本包**无 DDL**、**无迁移**（head 仍为 0218）⇒ 无需 downgrade |
| 生产部署 / 外发 / ERP 写回 | 本包**未做**（纯离线模块） |
| 题库 / 名册 / 计划文件 | **未改动**（sha256 与 #236 一致）⇒ 无需回退 |
| A05 的运行器与产物 | 由 A05 自己拥有；本包只验证消费，不改其代码 |
