# INT-06 · 差异表（T01 交付物）

**口径**：逐行登记「已有证据 / 仅补测 / 需修改 / 外部阻塞」+ 冻结样本 + 比较基线。

## 0. 冻结样本与比较基线

| 项 | 值 |
|---|---|
| 快照 | `backend/app/tests/int06/snapshot.py`（**方言中立数据只有一份**） |
| 固定业务日 | `2026-12-14`（`FIXED_TODAY`） |
| 单位 | 件（`UNIT`）；不同单位不直接加总（收货侧不绑单位列） |
| 比较基线 | `deliverables/pg-reference-digests.json`（PG 腿实测摘要，15 个场景） |
| 记录表 | `deliverables/dialect-execution-record.csv`（3 方言 × 15 场景 = 45 行） |
| 参照真值 | `snapshot.TRUTH_ANCHORS`（任务书 §4 的 D1～D7 锚点 + 边集锚点） |

## 1. 逐行差异表

| 编号 | 对照项 | 入口 / 调用链 | 已有证据 | 本轮动作 | 状态 |
|---|---|---|---|---|---|
| D-01 | **Oracle 12c 分页子句顺序** | `object_instance_query.buildControlledLinesSql` → `procurement_query_utils.SqlDialect.tail` | 无（既有测试只断言 MySQL/PG 的 `LIMIT n OFFSET m`） | **需修改**：先写失败测试（`test_oracle_tail_offset_precedes_fetch_first`），再最小修复为 `OFFSET m ROWS FETCH FIRST n ROWS ONLY` | ✅ 已修（编译级） |
| D-02 | 三方受控 SQL **结构等价** | 同上（summary / count / lines 三 builder） | 无 | **仅补测**：方言碎片归一后三库 SQL **逐字相同**（`test_three_dialects_produce_structurally_equivalent_sql`） | ✅ 编译级通过 |
| D-03 | 列类型映射 / 校验快照 | `snapshot.DIALECT_TYPES` + `ddlStatements` | 无 | **仅补测**：三库列集合逐表一致、类型映射全覆盖 | ✅ 编译级通过 |
| D-04 | 同一脱敏快照的**装载与回查** | `int06/loader.py`（asyncpg / aiomysql / oracledb 三适配） | 无 | **仅补测**：PG 腿真实装载 + 回查（15 场景） | ✅ PG 已实测；Oracle/MySQL **外部阻塞** |
| D-05 | 真值锚点（2 行 60 件 / 1 行 30 件 / 3 行 140 件） | 生产 builder + 快照 | INT-01 的 ONT-04 集成夹具（API 链路） | **仅补测**（同一快照再验一遍，口径不重写） | ✅ PG 已实测 |
| D-06 | 空值（D4 缺日期） | `_baseWhere` / `MISSING_DATE_LINES` | ONT-04 已覆盖 | **仅补测**：`MISSING_DATE_LINES=1` | ✅ PG 已实测 |
| D-07 | 日期边界（左闭右开） | `procurement_query_utils.dateWindowPredicate` | ONT-04 已覆盖 12 个月窗 | **仅补测**：加**显式窗** `[2026-11-14, 2026-12-14)` 边界对（E3 纳入 / E4 排除） | ✅ PG 已实测 |
| D-08 | 时区 | 夹具 `timestamp_tz` 列 + `normalizeInstant` | 无 | **仅补测**：本地 12-14 07:00(+08) = UTC 12-13 23:00（**UTC 日期差一天**） | ✅ PG 已实测；Oracle/MySQL **外部阻塞** |
| D-09 | 精度 | `decimal(14,2)` / `number(14,2)` | 无 | **仅补测**：10.554→10.55、0.054→0.05 ⇒ 未交 **10.50**（非 float 尾差） | ✅ PG 已实测；**中点舍入未覆盖** |
| D-10 | 冲销扣减（D6） | `receiptAggregate` 的 `SUM`（含负数量行） | ONT-04 已覆盖 | **仅补测**：净收 50.00 ⇒ 未交 30 | ✅ PG 已实测 |
| D-11 | 聚合（按单位分组） | `buildControlledSummarySql` | ONT-04 已覆盖 | **仅补测**：`UNIT=件`、单单位不跨单位加总 | ✅ PG 已实测 |
| D-12 | 分页（并列值跨页） | `buildControlledLinesSql` 的 `ORDER BY` + `tail` | 无 | **仅补测**：3 行未交均为 20 ⇒ 分页边界**横跨同值行** ⇒ 无重复无漏行 | ✅ PG 已实测 |
| D-13 | 同名字段 / 同名异 owner | 影子 owner `INT06_OTHER` / `int06_other` | P0-01 有同名异 owner 的**授权**反证 | **仅补测**：影子行已装载（`SHADOW_ROWS=1`）且真值仍为 120.00 ⇒ 不串库 | ✅ PG 已实测 |
| D-14 | 空分母样本 | `buildControlledSummarySql` / `buildControlledCountSql` | 无 | **仅补测**：无行组织 ⇒ 汇总 0 行 + 计数 0（**不降级成 0%**） | ✅ PG 已实测 |
| D-15 | 受限身份（A 不可见 B） | `filters.orgCodes` + 授权 | ONT-04 / INT-01 已覆盖 API 链路 | **仅补测**：同号跨组织（D1 vs D5）行级隔离 | ✅ PG 已实测 |
| D-16 | **绑定参数类型推断** | 业务只读适配器 `execute_read_only` | 无 | **外部阻塞**：本包对照的是**字面量内联**的受控 SQL；驱动层绑定类型推断需实例 | ⛔ 待验 |
| D-17 | 超时 / 取消 / 连接释放 / 行数上限 | 适配器连接池 | 无 | **外部阻塞**：需实例 + 慢查询样本 | ⛔ 待验（登记，不猜） |
| D-18 | 恢复（禁用不兼容方言入口 / 保留其他只读服务） | — | ONT-04 / INT-01 已有逐入口开关回退 | **仅补测**（本包未新增开关 ⇒ 回退面 = 生产 builder 的方言分叉） | ✅ 本包零新增开关 |
| D-19 | **生产达成率口径**（110/150 = 73.33%） | — | 无 | **不实现**：任务书明确「演练假设，正式采用前由生产负责人核定」⇒ 不固化成断言 | ⛔ 待核定 |
| D-20 | **标准语义识别 ≥95%** | — | 无 | **外部阻塞**：运行时评估依赖实例 + 确认语义集 | ⛔ 待验 |

## 2. 本轮**实际**改动的生产代码（仅一处）

`backend/app/services/procurement_query_utils.py` · `SqlDialect.tail`

```python
# 修复前（Oracle 12c **非法顺序** ⇒ ORA-00907）
"FETCH FIRST 10 ROWS ONLY OFFSET 5"
# 修复后
"OFFSET 5 ROWS FETCH FIRST 10 ROWS ONLY"
```

**影响面**：仅「方言 = oracle **且** offset > 0」这一个分支 ⇒ 修复前该分支产出
**必炸**的 SQL（无任何实例能执行成功）⇒ 修复是**严格改进**，不改变任何
可执行路径的行为。`offset = 0` 的分支（``FETCH FIRST n ROWS ONLY``）**逐字未变**。
