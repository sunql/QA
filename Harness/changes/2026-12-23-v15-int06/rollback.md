# INT-06 · 回退（rollback）

## 1. 本包改了什么的**可回退清单**

| 类别 | 文件 | 回退动作 | 风险 |
|---|---|---|---|
| **生产代码**（唯一一处） | `backend/app/services/procurement_query_utils.py` · `SqlDialect.tail` | 还原为 ``f"{base} OFFSET {int(offset)}" if offset else base``（即旧的 `FETCH FIRST n ROWS ONLY OFFSET m`） | ⚠️ **还原 = 恢复一个必炸的 SQL**（Oracle 12c ⇒ ORA-00907）⇒ **不建议**；真要还原必须同时停用「oracle + offset>0」路径 |
| **测试 / 夹具**（新增） | `backend/app/tests/int06/**`、`backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py`、`backend/app/tests/integration/test_v15_int_06_crossdb_snapshot.py`、`backend/scripts/int06_crossdb_drill.py` | 直接删除（**无外部依赖**） | 无 |
| **归档**（新增） | `Harness/changes/2026-12-23-v15-int06/**` | 直接删除 | 无 |
| **迁移** | — | **无迁移**（head 0226 未动） | 无 |
| **开关** | — | **无新增开关** | 无 |
| **生产数据 / schema** | — | **未触碰**（夹具只在隔离测试库建 `int06` / `int06_other` schema，用完即删） | 无 |

## 2. 业务侧回退步骤（禁用不兼容方言入口，保留其他只读服务）

> 本包**未新增任何方言入口** ⇒ 回退面 = 既有逐入口开关（INT-01 引入）。

| 步 | 动作 | 判据 |
|---|---|---|
| 1 | 记录当前开关值：`UNIFIED_SEMANTIC_QUERY_ENTRIES` | 记入恢复记录（逐字） |
| 2 | 若需停用受影响入口 ⇒ 清空该开关（或只保留与本包无关的入口） | 入口回到旧路径（行为逐字段不变） |
| 3 | 重跑关键正例（D1～D7 真值）与反例（缺组织键 / 缺状态键 ⇒ 422 / 503） | 正例数值不变；反例仍拒绝（**不扩权**） |
| 4 | 核对权限与撤权：撤 B 组织后重跑「授权 A+B」 | 不得出现 140 件旧值（**不泄露撤权前的量**） |
| 5 | 核对审计：查询、授权变化、撤权都有留痕 | 审计可查 |
| 6 | 核对副作用：无业务写入、无消息、无任务 | 副作用 = 无 |

**恢复记录模板**（每次演练 / 回退后填写）

```
执行人：            时间：            开关原值：<逐字>
① 清理演练对象：<DROP 的 schema/表>                     结果：
② 恢复原状校验：<正例数值 / 反例拒绝码>                 结果：
③ 权限与审计：<撤权是否回撤 / 审计可查>                  结果：
④ 副作用登记：<业务写入 / 消息 / 任务>                  结果：
⑤ 快照一致性：<PG 参照摘要是否仍相等>                   结果：
```

## 3. 演练（Oracle / MySQL）后的恢复

演练脚本只**建 / 删自己的对照表**（`INT06` / `INT06_OTHER` 下的
`dwd_purchase_order_dtl` / `dwd_goods_receipt_dtl`）⇒ 恢复动作：

1. `DROP TABLE INT06.dwd_purchase_order_dtl PURGE` 等 4 张表（对照表由脚本 `--load`
   时自动 DROP 重建）；若 owner 整个是演练专用 ⇒ 可整体 DROP；
2. 确认业务 schema **零变化**（行数 / 摘要比对）；
3. 确认**没有**任何业务写入 / 消息 / 任务；
4. 演练账号授权回撤（若为临时授权）。

## 4. 不可回退 / 不可逆项

| 项 | 说明 |
|---|---|
| 已执行过的 Oracle / MySQL 演练 | 演练在隔离实例内进行 ⇒ 只影响隔离实例；恢复 = 上面的清理 |
| 本包**未**触碰生产 | 无生产 schema / 迁移 / 开关变更 ⇒ 无生产回退面 |
