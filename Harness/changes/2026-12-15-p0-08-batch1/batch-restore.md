# P0-08 回填批次回退演练（T08 / X02）

演练环境：隔离测试库 `qa_metadata_test_p008b1`（PG localhost:5433，一次性、可销毁，
库名匹配写护栏 `^qa_metadata_test`）。生产库**未接触**；本演练只含合成数据。

## 1. 合成数据（全部脱敏/合成）

| 会话（合成） | 种子 | dry-run 分类 |
|---|---|---|
| `drill-personal` | 唯一归属 drill-alice | personal |
| `drill-personal-edit` | 唯一归属 drill-alice；apply 后模拟人工修订 | personal |
| `drill-org` | drill-alice + drill-bob（同属 ORG-DRILL） | organization |
| `drill-conflict` | drill-alice + drill-carol（不同组织） | conflict |
| `drill-unknown` | 有消息但 user_id=NULL | unknown |
| `drill-usage-only` | 仅 token_usage 行、无归属 | unknown |
| `drill-public` | registry is_public=true | public |

预演计数：personal 2 / organization 1 / public 1 / unknown 2 / conflict 1，
total 7 = 互斥分类之和（见 `ownership-dry-run.csv`、`evidence/dry-run.json`）。

## 2. 演练步骤与结果

| 步骤 | 命令（`backend/` 下，`DATABASE_URL` 指向隔离库） | 结果 | 退出码 | 证据 |
|---|---|---|---|---|
| dry-run #1 | `python -m scripts.session_ownership_backfill dry-run --output …` | counts 如上；total 7；不写库 | 0 | `evidence/dry-run.json` |
| dry-run #2 | 同上（另一输出文件） | JSON 与 #1 逐字一致（`DRYRUN_STABLE`）；多次预演不产生写入 | 0 | 同上 |
| apply #1 | `… apply --operator p008-drill --i-understand` | `applied=2, skipped=5, conflict=0`；批次 `1ea0817c-467f-4064-9e01-57e4ff314b1e` | 0 | `evidence/apply-1.json` |
| apply #2（重复执行） | 同上 | `applied=0, skipped=7, conflict=0`；两条 backfill 行 `change_version` 保持 1 ⇒ **新增/修改 0** | 0 | `evidence/apply-2.json` |
| 人工修订 | `UPDATE session_ownership SET user_id='drill-carol', change_version=2 WHERE session_id='drill-personal-edit'` | 1 行（模拟期间人工修改） | — | 见下 |
| rollback（apply #1 批次） | `… rollback --batch-id 1ea0817c-467f-4064-9e01-57e4ff314b1e --operator p008-drill --i-understand` | `reverted=1, conflict=1, skipped=0`；回退批次 `9991159d-de84-4c30-a783-a4893f47f293` | 0 | `evidence/rollback.json` |
| 回退后对账 | 查询 `session_ownership` / 回退批次 items | 见 §3 | — | `evidence/ownership-after-rollback.txt` |

## 3. 回退后状态（冲突与剩余无主清单）

`session_ownership` 剩余行（合成）：

```
drill-personal-edit|drill-carol|backfill|2
drill-public|public-example|public|1
```

回退批次 `9991159d-…` items：

| 会话 | classification | status | 说明 |
|---|---|---|---|
| `drill-personal` | personal | reverted | 本批插入且期间未再变更 ⇒ 登记行删除，恢复无主隔离 |
| `drill-personal-edit` | personal | conflict | 期间人工修订（user_id/version 变化）⇒ **不覆盖**，保留人工修改并登记冲突待复核 |

- 被撤销的 `drill-personal` 回到「有消息但无归属」⇒ 守卫严格语义下继续隔离
  （不恢复 fail-open）。
- 其余分类（organization / conflict / unknown / public）本批未写入，保持原状；
  `drill-org`（organization）与 `drill-conflict`（conflict）等待人工/治理决策，
  不自动落库。

## 4. 复跑命令（可销毁环境）

```bash
# 1) 准备隔离库（示例库名；生产绝不可执行）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE qa_metadata_test_p008b1 OWNER qa_user"'
cd backend
DATABASE_URL='postgresql+asyncpg://qa_user:<see .env>@localhost:5433/qa_metadata_test_p008b1' \
  .venv/bin/python -m alembic upgrade head

# 2) 种子（合成数据脚本见本批记录说明，不落生产文本）
# 3) 预演 / 落库 / 重复落库 / 人工修订 / 回退
python -m scripts.session_ownership_backfill dry-run
python -m scripts.session_ownership_backfill apply --operator p008-drill --i-understand
python -m scripts.session_ownership_backfill apply --operator p008-drill --i-understand
python -m scripts.session_ownership_backfill rollback --batch-id <apply-1-batch-id> --operator p008-drill --i-understand
```

自动化等价覆盖：`test_p0_08_acceptance.py` 的 `test_t04_dry_run_is_read_only_and_classes_are_exclusive`、
`test_t04_apply_is_idempotent_and_skips_unknown_conflict`、
`test_t08_rollback_restores_and_flags_manual_revision`。
