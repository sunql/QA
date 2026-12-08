# 到货跟踪按采购员过滤（首页智能体卡 MY_ORDERS）—— 设计

> 2026-12-08。批 6 默认首页的挂账转正：用户裁决「采购员控制自己的范围，admin 看全部」。
> **数据来源更正（用户 2026-12-08）**：采购员归属列 = `DWD_PURCHASE_ORDER_DTL.BUYER_CODE`
> （采购员的员工号），**不是** `CREATE_USER`（初稿用错，已更正）。
> **身份映射（用户裁决）**：方案 A —— `users.username` 即采购员工号，直接匹配，无映射表。

## 目标

首页「常用智能体 · 到货跟踪」卡对非 admin 用户按其员工号过滤（`BUYER_CODE = username`），
admin 看全部。生产现状下普通用户恒 `scope=NONE` 的问题就此解决（挂账项闭环）。

## 现状（实测定位）

| 位置 | 现状 |
|---|---|
| `backend/app/services/delivery_tracking_query.py:80` | `ORDER_CLASS_NAME = "DWD_PURCHASE_ORDER_DTL"` —— 到货跟踪/待到货查询**已走该表** |
| `schema_cache` | `DWD_PURCHASE_ORDER_DTL` 含 **`BUYER_CODE`** 列（已核实） |
| `backend/app/services/delivery_tracking_sql.py` | summary（窗口汇总）SQL **不接受任何过滤**（恒全量）；bySupplier 接受 `supplierKeys` |
| `backend/app/services/home_copilot_cards_service.py` | scope 三态 ALL / MY_CHASE_DRAFTS / NONE；MY_CHASE_DRAFTS 靠催货单 `created_by` —— **生产不可达**（催货单仅 admin 可建 ⇒ `created_by` 恒 admin，批 6 终审发现） |
| 身份 | `users.username` 即员工号（用户裁决方案 A）；Oracle 侧惯例大写 |

## 设计

### 1. SQL 层：`buyerCodes` 过滤（汇总 + 分组两条）

- `delivery_tracking_sql.py` 的窗口汇总与按供应商聚合 SQL 各加可选过滤：
  `UPPER(O.BUYER_CODE) = ANY(:buyerCodes)`（参数化数组，空 tuple ⇒ 不加谓词，现状行为不变）；
- **汇总与分组必须同过滤**（批 6 终审 IMPORTANT-3 教训：scoped 卡的 total 不得用全量 summary）；
- 大小写：`UPPER()` 两侧折叠（Oracle 惯例大写，username 可能小写）。

### 2. service 层：`loadDeliveryTrackingOverview` 加 `buyerCodes` 参数

签名：`loadDeliveryTrackingOverview(session, *, anchorDay=24, periodIndex=0, supplierKeys=(), buyerCodes=(), today=None)`。
空 tuple ⇒ 不过滤（既有调用方零改动）。`supplierKeys` 保留（分析页在用）。

### 3. 首页卡：scope 改造（MY_CHASE_DRAFTS → MY_ORDERS）

- **催货单归属方案废弃**：按订单数据的 `BUYER_CODE` 归属更权威（不依赖谁建单）；
- `resolveCardScope` 新三态：**ALL**（admin）/ **MY_ORDERS**（非 admin，`buyerCodes=(username,)`）/ **NONE**（非 admin 且 username 空——理论不可达，兜底）；
- `MY_CHASE_DRAFTS` 分支与 `resolveMySupplierCodes`（催货单查供应商）**移除**；
- scopeLabel：`ALL`「全部数据」/ `MY_ORDERS`「我的采购订单范围」/ `NONE`「暂无采购订单数据」；
- `collectDeliveryTrackingCard`：非 admin ⇒ `buyerCodes=(user.userId,)` 调 loader；
- **scoped 卡的 `total` 简化回 summary**：summary 已被过滤 ⇒ 终审的 bySupplier 聚合绕路不再需要
  （保留测试验证 summary 确实被过滤——total ≠ 全量）；失配告警改用 `summary.totalOrders`。

### 4. 明确不做（挂账）

- 采购 Copilot **工具**（agent 编排内）的到货跟踪查询不过滤 —— 工具级 scope 另批；
- `pending-delivery` 端点不加 buyerCodes（首页卡未涉及；分析页后续需要时复用同款参数）；
- 无 DB 变更（username 已存在；BUYER_CODE 已在源表）。

## 影响面

| 层 | 变化 |
|---|---|
| SQL | `delivery_tracking_sql.py`：汇总 + 分组两条 SQL 加可选 buyer 过滤 |
| service | `delivery_tracking_overview.py`（透传）+ `home_copilot_cards_service.py`（scope 改造，删催货单归属路径） |
| 前端 | 仅 scope 字符串与文案（`MY_ORDERS`/「我的采购订单范围」）——类型无需改（`scope: string`） |
| 文档 | 设计稿 §2.2 / 台账裁决 / wiki 生产现状节更新 |

## 失败与边界

| 情形 | 行为 |
|---|---|
| username 无匹配订单 | 卡片空数据态（scope=MY_ORDERS，summary 全 0）——不是错误 |
| username 为空（理论不可达） | NONE 兜底 |
| THBI 不可达 | 卡片降级（`error` 字段），整页不受影响（批 6 既有语义） |
| 既有调用方（分析页） | 不传 buyerCodes ⇒ 行为逐字节不变 |

## 测试与验收

1. SQL 单测：buyerCodes 出现在汇总 + 分组两条 SQL；空 tuple ⇒ 无谓词（现状不变）
2. scope 单测：admin⇒ALL / 非 admin⇒MY_ORDERS(buyerCodes=(username,)) / 空 username⇒NONE；MY_CHASE_DRAFTS 不再出现
3. 卡映射集成：scoped 场景 total 取过滤后 summary（非全量）；ALL 场景取全量 summary
4. 回归：分析页既有 delivery-tracking/pending-delivery 测试全绿（不传 buyerCodes 行为不变）
5. 文档三处同步（设计稿/台账/wiki）

## 任务切分（合并为一个实施代理：改动集中 3 文件）

T1：SQL 过滤 + loader 透传 + 单测
T2：scope 改造 + 映射 + 集成测试 + 文档同步

## 关联

- 批 6 设计稿/台账（挂账转正）：`docs/superpowers/specs/2026-12-07-home-dashboard-design.md`、`Harness/changes/2026-12-07-home-dashboard/summary.md`
- 用户裁决（2026-12-08）：范围按采购员 = 要做；归属列 = `BUYER_CODE`（员工号）；映射方案 A（username 即员工号）
