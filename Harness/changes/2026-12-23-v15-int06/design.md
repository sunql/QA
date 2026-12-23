# INT-06 · 设计

## 1. 问题与边界

**目标**：同一脱敏快照在 Oracle / MySQL / PostgreSQL 上跑**同一份生产 SQL 构形**，
行键、行数、归一化数值与拒绝语义一致。

**现实边界（本包的核心口径）**：**当前无 Oracle / MySQL 隔离实例** ⇒ 本包交付

1. **等价夹具**：同一份方言中立的脱敏快照 + 三库列类型映射 + 装载/回查底座；
2. **编译级对照**：三方言 SQL 结构等价断言（含 Oracle 12c 分页顺序修复）；
3. **逐库运行手册 + 记录表**：实例到位后可一次跑完并留痕。

**不做**：真实 Oracle / MySQL 实测（缺实例）；「标准语义识别 ≥95%」的**运行时**评估
（依赖实例）⇒ 一律标「编译通过、运行待验」，**不用 PG 结果冒充三库对照**。

## 2. 结构

```
backend/app/tests/int06/
├── snapshot.py     方言中立快照数据 + 真值锚点 + 归一化/摘要
├── ddl.py          列类型映射 + 三库 DDL/DML 生成
├── scenarios.py    对照场景（SQL 一律由生产 builder 生成）+ 行键 + 摘要
└── loader.py       三套驱动适配（asyncpg / aiomysql / oracledb）+ 装载/回查
backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py       编译级对照（无库）
backend/app/tests/integration/test_v15_int_06_crossdb_snapshot.py   真实 PG 腿
backend/scripts/int06_crossdb_drill.py                              逐库演练 CLI
```

## 3. 关键设计决策

### 3.1 数据方言中立，差异只可能来自方言

快照拆成**一份数据**（`ORDER_ROWS` / `RECEIPT_ROWS`）+ **一份类型映射**
（`DIALECT_TYPES`）。若为三库各写一份夹具，差异会同时来自「数据不同」与
「方言不同」⇒ 无法归因。⇒ 三库装的是同一批行、同一批值。

### 3.2 不另写统计口径

对照 SQL **一律**由 `object_instance_query` 的生产 builder 生成（含
`SqlDialect` 分叉）⇒ 三库跑的是同一份生产构形，本包只负责「装载 → 执行 →
归一化 → 比摘要」。期望值另由**任务书给定的业务真值**（`TRUTH_ANCHORS`）断言，
**不由摘要自证**。

### 3.3 摘要只用于「跨库相等性」

`digestRows` 是**排序归一后**的 sha256[:32]：

- Oracle / MySQL 腿必须产出**与 PG 参照逐项相等**的摘要 ⇒ 差异即归因到该库；
- 摘要**不是**独立期望值（否则自证 ⇒ 假绿）；业务期望由真值锚点单独断言；
- 归一化抹平三库表示差异：数值→两位小数字符串、日期→ISO 日期、时刻→**UTC** ISO。

### 3.4 时区三库归一

`normalizeInstant`：朴素时间按 **UTC** 解读（MySQL `datetime(6)`），带偏移时间
转 UTC（PG `timestamptz` / Oracle `TIMESTAMP WITH TIME ZONE`）⇒ 同一时刻在三库
同形。夹具刻意放一行「本地 12-14 07:00(+08) = UTC 12-13 23:00（**UTC 日期差一天**）」
⇒ 用 UTC 日期算逾期会翻天的场景被覆盖。

### 3.5 边界与边集隔离

真值行（D1～D7 + PO06 异常行）用组织 `A`/`B`；边集行用组织 `Z`
⇒ **真值锚点不被污染**（A = 2 行 60 件、A+B = 3 行 140 件 恒成立），
边集只由管理员在显式组织范围内观察。

### 3.6 同名异 owner

影子 owner（`int06_other` / `INT06_OTHER`）装**同表名、同 PO_NO/PO_LINE_NO** 的行
⇒ 若任一 SQL 漏了 owner 限定，真值立刻被改写 ⇒ 用「影子已装载（1 行）+ 真值仍
为 120.00」双向断言。

### 3.7 Oracle 12c 分页顺序（本包唯一的生产代码修改）

Oracle 的 `row_limiting_clause` 语法固定为 `[offset_clause] [fetch_clause]`
⇒ `FETCH FIRST n ROWS ONLY OFFSET m` 是 **ORA-00907**。修复为
`OFFSET m ROWS FETCH FIRST n ROWS ONLY`。

**影响面**：仅「dialect = oracle 且 offset > 0」分支；修复前该分支产出**必炸**的
SQL ⇒ 严格改进；`offset = 0` 分支逐字未变。

## 4. 与其他线的关系

| 线 | 关系 |
|---|---|
| A（问答 / 应用） | **不改**其契约；INT-06 只交付**快照与逐库报告**给 A 接 G3 失败题 |
| C（本体 / 文档） | **不改**；不新增本体属性 / 绑定表 |
| D（认证 / 平台） | **不改**；无新增路由 / 开关 |
| 生产 | **零改动**：无迁移、无开关、无 schema 变更；本包新增文件全在 `app/tests/` 与 `Harness/` |
