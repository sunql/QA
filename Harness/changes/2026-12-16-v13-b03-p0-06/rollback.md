# B03 · P0-06 —— rollback.md（回退演练）

包号 **B03** ｜ 分支 `feat/v13-b03-p0-06` ｜ 基点 `origin/main` = `993e7718`
本包提交：`fd6a8858`（B03.01/B03.02 代码）· `0a313431`（B03.03 代码）· 归档提交

## 1. 回退对象与范围

| 类别 | 对象 | 可回退性 |
|---|---|---|
| 代码 | `scripts/three_round_regression.sh`（三轮循环修复） | ✅ 单文件可回退 |
| 代码 | `scripts/verify_backup_restore.sh`（四项新判据 + CSV + `SKIP_RESTORE`） | ✅ 单文件可回退 |
| 测试 | `backend/app/tests/integration/test_ontology_api.py`（两处断言修复 + 新增同号场景） | ✅ 随代码回退 |
| 测试 | `backend/app/tests/unit/test_pytest_timeout_behaviour.py`（新增） | ✅ 随代码回退 |
| 测试 | `backend/app/tests/unit/test_three_round_regression_script.py`（新增） | ✅ 随代码回退 |
| 归档 | `Harness/changes/2026-12-16-v13-b03-p0-06/**` | ➖ **不随代码回退**（记录性资产；回退后须在 `summary.md` 注明「本轮结论已作废」） |
| 门禁 | `.github/**` | ➖ **本包零改动**，无回退对象 |
| 数据 | `qa_metadata_test_v13b03` / `qa_metadata_test_v13b03_restore` / Milvus 库 `qa_v13b03` | ✅ 均为**隔离可销毁**资源 |

## 2. 回退演练（本轮已实做）

### 2.1 代码回退（已实做并已撤销）

```bash
cd <worktree>
git revert --no-commit fd6a8858 0a313431   # 两个提交一起回退
```

- **结果**：退出码 **0**，**干净应用**（无冲突）。回退面：**5 个文件 / 754 行删除 / 44 行新增**：

  | 文件 | 变化 |
  |---|---|
  | `backend/app/tests/integration/test_ontology_api.py` | −132 行（回到原断言） |
  | `backend/app/tests/unit/test_pytest_timeout_behaviour.py` | 删除（新增文件） |
  | `backend/app/tests/unit/test_three_round_regression_script.py` | 删除（新增文件） |
  | `scripts/three_round_regression.sh` | −29 行（回到「只触发一次复跑」） |
  | `scripts/verify_backup_restore.sh` | −265 行（回到「只对账 6 张表」） |

- **撤销演练**：`git reset --hard HEAD` ⇒ 工作区回到 `0a313431`，**仅剩未跟踪的归档目录**（不丢）。
- **注意**：回退后 `three_round_regression.sh` 会退回「一次调用只跑两轮」的缺陷 ⇒ **B03.04 不可执行**，必须先恢复 `fd6a8858`。

### 2.2 隔离环境回退（命令已核对）

```bash
# ① 删隔离库（只删本包自己的两个）
PGPASSWORD='<PW>' psql -h localhost -p 5433 -U qa_user -d postgres \
  -c "DROP DATABASE IF EXISTS qa_metadata_test_v13b03 WITH (FORCE)" \
  -c "DROP DATABASE IF EXISTS qa_metadata_test_v13b03_restore WITH (FORCE)"

# ② 删隔离 Milvus 库（**只删 qa_v13b03，不碰 default / 其他线库**）
backend/.venv/bin/python - <<'PY'
from pymilvus import MilvusClient
c = MilvusClient(uri="http://localhost:19530")
if "qa_v13b03" in c.list_databases():
    c.drop_database("qa_v13b03")
print(c.list_databases())
PY

# ③ 删本包环境变量文件
rm -f /tmp/v13b03_env.sh
```

⚠️ **不删**：`qa_metadata`、`qa_metadata_test`、其他线的 `qa_metadata_test_*`、Milvus `default` 库、Neo4j 7687 实例、`qa-objects` 桶。

### 2.3 「恢复上次已审配置」的等价动作

| 项 | 动作 | 状态 |
|---|---|---|
| 上次已审配置 | 上一批（P0-06 批次 1）归档 `Harness/changes/2026-12-14-p0-06-batch1/` **未改动** | ✅ 保留 |
| 隔离测试快照 | 恢复库的**基线快照**由 `tools/restore_negative_controls.sh` 在每次负例后自动重建（`restore_baseline`），并重新播种 Milvus 向量 | ✅ 已实做 |
| 失败日志 | `evidence/negative-NC-{1..4}.log` + `.csv` **全部保留**（含判红原文与退出码） | ✅ 保留 |
| 未完成项 | `runs.csv` 中 B03.04 / B03.05 的 **PENDING** 行 + `verification.md` §5 的命令与判定口径 **全部保留** | ✅ 保留 |

## 3. 回退判据（什么时候该回退）

| 触发 | 回退对象 |
|---|---|
| `three_round_regression.sh` 三轮循环在真实 CI 上导致误触发（例：run 已在 attempt 3） | `fd6a8858` 的脚本改动 |
| `verify_backup_restore.sh` 的新判据在其它线上误判红（例如库不存在时误报 FAIL） | `0a313431` 的脚本改动 |
| 新增同号场景用例在别的库上因夹具差异红 | `fd6a8858` 的测试改动 |

⚠️ **回退 ≠ 删归档**：`Harness/changes/2026-12-16-v13-b03-p0-06/` 必须保留（含失败日志与未完成项），
并在 `summary.md` 标注「哪几项结论因回退作废」。

## 4. 本包**未做**的回退演练（明确标注）

| 项 | 未做原因 |
|---|---|
| 生产回退 | 本包**不部署生产**（任务书硬性边界） |
| Milvus 真实备份→恢复演练 | `scripts/backup_milvus.sh` 的**完整**备份恢复未在本轮跑（向量侧只验了「恢复库指针仍指向活向量」）⇒ 已作为**未完成项**登记在 `runs.csv`（PENDING） |
| 跨线共享库回退 | 本包**未触碰**任何共享库 ⇒ 无需回退 |
