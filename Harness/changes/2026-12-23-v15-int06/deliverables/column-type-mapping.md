# INT-06 · 三库列类型映射（T02 交付物）

**快照源**：`backend/app/tests/int06/snapshot.py`（方言中立数据）
**类型映射实现**：`backend/app/tests/int06/ddl.py`（`DIALECT_TYPES` / `ddlStatements`）
**生效范围**：仅 INT-06 对照夹具；**不改动**生产数据源的列类型定义。

## 1. 规范类型 → 三库物理类型

| 规范类型 | PostgreSQL | MySQL 8.0 | Oracle 12c+ | 语义约束 |
|---|---|---|---|---|
| `text` | `text` | `varchar(64)` | `varchar2(64)` | 业务键 / 编码；非数值 |
| `integer` | `integer` | `int` | `number(10)` | 订单行号 |
| `decimal(14,2)` | `numeric(14,2)` | `decimal(14,2)` | `number(14,2)` | **数量 / 金额**：两位小数，**不做浮点** |
| `date` | `date` | `date` | `date` | 业务日期（窗口口径依据） |
| `timestamp_tz` | `timestamptz` | `datetime(6)` | `timestamp(6) with time zone` | 时刻：**MySQL 无时区类型 ⇒ 存 UTC 朴素值** |

## 2. 三个跨库语义陷阱（对照时必查）

| 陷阱 | 三库差异 | 本包的处置 | 待验项 |
|---|---|---|---|
| **时区类型缺失** | MySQL 无 `timestamptz`；PG / Oracle 存「时刻 + 偏移」 | 装载时统一换算成 **UTC 朴素值**入库；回查时把朴素值按 UTC 解读、带偏移值转 UTC ⇒ 三库归一到同一 ISO 时刻 | Oracle / MySQL 实测（无实例） |
| **小数舍入** | 三库 `numeric/decimal/number(14,2)` 舍入规则在**中点**上可能不同 | 夹具刻意**避开中点**（10.554 → 10.55、0.054 → 0.05）⇒ 只验「两位小数精确」，中点舍入差异另行专项 | 中点舍入（如 10.555）**未覆盖**，待实例到位后补 |
| **日期返回类型** | PG / MySQL 返回 `date`；Oracle `DATE` 列返回 `datetime` | 归一化统一取**日期部分** ⇒ 同一日期在两库同形 | Oracle 实测（无实例） |

## 3. 表与 owner / schema

| 方言 | 主 owner / schema | 影子 owner / schema（同名表隔离） | 表名 |
|---|---|---|---|
| PostgreSQL | `int06` | `int06_other` | `dwd_purchase_order_dtl` / `dwd_goods_receipt_dtl` |
| MySQL | `int06`（database） | `int06_other`（database） | 同上 |
| Oracle | `INT06`（owner） | `INT06_OTHER`（owner） | 同上（**未加引号 ⇒ 大写**） |

> Oracle 的 owner 需由 DBA **预先创建**（演练脚本不建用户）；PG / MySQL 由脚本
> `CREATE SCHEMA` / `CREATE DATABASE`。

## 4. 列清单（两表，三库一致）

**订单行**（13 列）：`PO_NO` `PO_LINE_NO` `PO_QTY` `ORDER_DATE` `SUPPLIER_CODE`
`EXP_RCV_DATE` `ITEM_CODE` `ORG_CODE` `LINE_STATUS` `ORDER_AMT` `UNIT` `ORDER_TS`
`PROMISE_TS`

**收货行**（5 列）：`PO_NO` `PO_LINE_NO` `RCV_QTY_STU` `ORG_CODE` `RCV_TS`

> 收货行**不绑单位列**（与 ONT-04 夹具同构）⇒ 收货量按标准单位计，不引入
> 「跨单位抵减」的第二套口径。
