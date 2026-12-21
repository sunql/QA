# V1.4 缺口修复线 2 · 回滚（rollback）

> 本包**未部署、未推送、未开 PR、未合并** ⇒ 回滚 = 丢弃分支 / 撤销提交，不涉及生产动作。
> 下面按「层级」给出可执行的回滚步骤，供后续合并 / 发版时使用。

## 1. 代码层

```bash
# 放弃本分支（未推送 ⇒ 直接删分支即可）
git -C .worktrees/v14-gap2 branch -D fix/v14-gapfix2
git -C .worktrees/v14-gap2 worktree remove .worktrees/v14-gap2
```

若已合并到目标分支：`git revert <merge-commit>`（**不要**用 `reset --hard` 改写已发布历史）。

## 2. 迁移层（`0222`）

- **降级**：`alembic downgrade 0221`
  - 逆序删列 / 删 CHECK / 删 FK，并把唯一键还原为 `uq_term_dictionary_term`；
  - ⚠️ **若届时同一术语存在多版本**（只有走过「确认新版本」才会出现），
    还原唯一键会因重复而**失败** —— 这是**有意的**：downgrade **不静默删数据**，
    需要业务先裁决保留哪一版（必要时先手工把多余版本置为同一术语的唯一保留行）。
- **不降级也行**：新增列都是「可空 / 有默认值」，旧代码（不认这些列）照常工作
  ⇒ 若只是回滚**行为**（例如不要单位隔离），可只回滚代码不动 schema。

## 3. 行为层

| 想回滚的东西 | 怎么做 |
|---|---|
| 术语评审（确认 / 拒绝 / 回滚） | 把 `ENABLE_TERM_DICTIONARY_REVIEW` 置为**关**（默认即关）⇒ 入口立刻拒绝；**不需要**改代码或迁移 |
| 候选隔离（候选不进 prompt） | **不建议回滚**：这是缺口 C11 的安全侧要求；回滚 = 恢复「未经确认即发布」 |
| 单位隔离（fail-closed + 按单位分组） | 需回滚代码（`procurement_unit_capability` + 两处查询面）；但**生产若没补单位属性**，回滚后又是「静默跨单位加总」⇒ 回滚前先确认生产口径 |

## 4. 与缺口修复线 1（并行线）的合并冲突处理

两侧同基线并行且改了同名文件。推荐合并顺序与解法：

| 文件 | 冲突点 | 解法 |
|---|---|---|
| `app/services/pending_delivery_query.py` | 线 1 拆出 `pending_delivery_sql.py` 并改 SQL 构形；本线改同一批 SQL builder（加单位维度） | 以**线 1 的文件拆分**为骨架，把本线的「单位维度」改动**重新落到拆分后的 `pending_delivery_sql.py`**（`receiptAggregate` 的 `groupColumns` 已是共用的 ⇒ 单位分组沿用同一参数） |
| `app/services/object_instance_query.py` | 线 1 把能力判定上移到 `procurement_query_utils.resolveQueryBindingCapabilities`；本线加了 `unitCapability` | 以**线 1 的上移版本**为骨架，把 `resolveUnitCapability` 调用并入上移后的判定（判定仍是**单份**：`procurement_unit_capability`） |
| `app/tests/integration/_v14_ont06_fixture.py` | 线 1 删掉已关闭的 3 条 gap（只剩 `UNIT_GROUPING`）并加 ORG/状态/来源绑定；本线给 `UNIT_GROUPING` 加 `status=CLOSED` | 取**线 1 的版本**（只留 `UNIT_GROUPING`）**并**保留本线的 `status/closedBy/closedNote` 字段（不丢关闭留痕） |
| `app/tests/unit/test_v14_ont04_query_contract.py` | 两侧都加了用例 | 取并集（线 1 的组织/状态用例 + 本线的单位用例） |
| `app/tests/integration/_v14_ont04_support.py` | 两侧都可能改订单行表结构 / 绑定列 | 取并集（列清单与 INSERT 都要含两边的列） |
| `Harness/changes/2026-12-20-v14-ont06/evidence/*` | 两侧都可能重新落盘证据 | **以最后一次实跑为准**重生成（证据是产物，不是手写） |

> ⚠️ 合并后**必须重跑**：`test_v14_ont06_*`（4 套件）+ `test_v14_ont04_*`（2 套件）+
> `test_v14_gapfix2_*`（2 套件）+ `test_pending_delivery_summary_api` +
> `test_seed_procurement_bindings_api` + `test_governance_write_route_auth`。

## 5. 生产侧回滚提醒（若后续发版）

1. 单位隔离是 **fail-closed**：生产本体**没补单位属性** ⇒ 待到货 / ONT-04 会 422
   ⇒ 发版前必须先补本体单位属性（或确认生产绑定已含）；
2. 术语评审开关**默认关** ⇒ 发版后术语行为与今天一致（直写仍生效），候选流程可用但确认不可用；
3. 回滚镜像时注意迁移 `0222` 是**加性**的 ⇒ 旧镜像 + 新 schema 可用；新镜像 + 旧 schema
   ⇒ 旧镜像不认新列 ⇒ 可用（列有默认值）；两者都安全。
