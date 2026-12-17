---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/procurement_chase.py
  - backend/app/api/v1/procurement_analytics.py
  - backend/app/services/procurement_chase_service.py
  - backend/app/services/procurement_chase_export_service.py
  - backend/app/services/procurement_chase_lookup.py
  - backend/app/services/procurement_chase_state_machine.py
  - backend/app/services/procurement_chase_numbering.py
  - backend/app/services/pending_delivery_query.py
  - backend/app/services/procurement_query_utils.py
  - backend/app/domain/procurement_chase_models.py
  - backend/app/domain/export_limits.py
  - backend/app/main.py
  - backend/scripts/seed_menu_config.py
  - backend/scripts/seed_system_config.py
  - frontend/src/pages/ProcurementChasePage.tsx
  - frontend/src/pages/ProcurementPendingDeliveryPage.tsx
  - frontend/src/api/procurementChase.ts
  - frontend/src/api/pendingDelivery.ts
  - Harness/changes/2026-11-27-chase-export/summary.md
tags: [业务域, 采购]
---

# 催货单 + 到货跟踪 / 待交付

> 采购员对**未到货**订单行的闭环：待交付明细（只读）→ 按供应商开催货单 → 校验 → 审批 → 外发（Excel/Word）；
> 边界是**催货单只写元数据库、绝不写业务库**，所有业务数量一律服务端回查。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/procurement/pending-delivery`（菜单 `item.procurementPendingDelivery` sort 2745，**可见**） | `GET /api/v1/procurement/pending-delivery/summary` | 业务库（只读） | 欠交汇总 + 按供应商 + TOP 行，**不进编排**、零 LLM |
| 同上 | `GET /api/v1/procurement/pending-delivery/lines` | 业务库（只读） | 欠交**逐行明细**（分页，上限 200/页） |
| 同上 | `GET /api/v1/procurement/pending-delivery/sites` | 业务库（只读） | 基地下拉（`FACILITY` 字典 ∩ 订单实际出现过的基地） |
| `/procurement/chase`（菜单 `item.procurementChase` sort 2750，**可见**） | `POST /api/v1/procurement/chase/from-pending` | `procurement_chase_draft` / `_line` | 按供应商分组批量创建催货草稿（201） |
| 同上 | `GET /chase/drafts`、`GET /chase/drafts/{id}` | 同上 + `_decision` | 列表 / 详情（行 + 决策时间线） |
| 同上 | `POST /chase/drafts/{id}/validate` `/approve` `/reject` `/cancel` `/send` | `_decision` | 状态机推进（非法迁移 ⇒ 409） |
| 同上 | `GET /chase/drafts/{id}/export?format=xlsx\|docx` | — | 单张下载（**任何状态可下载**） |
| （欢迎态「业务现状」卡） | `GET /api/v1/procurement/delivery-tracking/overview` | 业务库（只读） | 到货达成概览（窗口汇总 + 供应商分组两段聚合） |

**装配**：催货 router **不挂在 `enableWorkflow` 下**（催货单是采购域自有单据，不经 P5 工作流实例）
⇒ `main.py:927-936`；待交付统计 router 在 `main.py:937-944`（登录即可，只读）。
前端路由在 `frontend/src/App.tsx:184-194`。

## 业务逻辑

### 1. 催货单状态机（与询价单同构但**刻意不复用**）

```
DRAFT ──▶ VALIDATING ──▶ PENDING_APPROVAL ──▶ READY_TO_SEND ──▶ SENDING ──▶ SENT ──▶ CLOSED
  │            │                  │                                    │
  │            └──▶ NEEDS_CORRECTION ──▶ VALIDATING                    └──▶ FAILED
  ├──▶ CANCELLED（终态）      ├──▶ REJECTED（终态）   ├──▶ CANCELLED（终态）
```

（`procurement_chase_state_machine.py:25-36`；终态 = `REJECTED` / `CANCELLED` / `CLOSED`，`isLiveChase` 里 `SENT` 也不算活跃。）

⚠️ **复制矩阵而不是 import RFQ 的**：两个状态机**演进节奏不同**（询价后续接「报价回流」，
催货后续接「答复提醒 / 自动升级」）⇒ 混用一个矩阵后每次演进都要评估另一半的影响。
复制是**刻意的解耦**，不是偷懒（`procurement_chase_state_machine.py:7-11`）。

⚠️ **`validate` 一次跨两态、`version` 涨 2**：先置 `VALIDATING`，跑完校验再置
`PENDING_APPROVAL` / `NEEDS_CORRECTION`，每次 `version += 1`（`procurement_chase_service.py:510-534`）。
⇒ 乐观锁版本号**不是**「操作次数」。

⚠️ **非法迁移 ⇒ 409 而不是 500**：`assertChaseTransition` 抛 `ValueError`，service 层包成
`ConflictError`（`procurement_chase_service.py:100-105`）。

### 2. 创建：**只信身份对，数量一律服务端回查**

`POST /chase/from-pending` 只接受 `{poNo, poLine}` 身份对；数量 / 日期 / 供应商**全部回查业务库**
（防篡改、防陈旧）（`procurement_chase.py:193-218`）。

⚠️ **回查 SQL 与待到货明细的口径差异有两处，都是有意为之**（`procurement_chase_lookup.py:9-13, 63-66`）：

1. **不带月份窗口** —— 催的是「历史欠交」，带窗口会漏掉逾期很久的行；
2. **WHERE 只有身份对 `IN`，不含任何 `openQty` 条件** —— 所有订单行都可催，
   **脏数据行 / 已到货行同样要能催**。

⇒ 由此产生一个**跨模块口径差**：统计口径（`pending_delivery_query._openQtyCond`）要求
`open_qty > 0 AND open_qty < 1_000_000` ⇒ 脏数据行**被统计剔除**；但催货回查**不看**这个条件
⇒ 脏数据行**可以被催**（并在催货单上打 `isDirty` 红标）。这是设计选择，不是 bug，但**对不上账时先查这里**。

⚠️ **回查走只读红线**：复用 `pending_delivery_query` 同款管线（本体绑定解析 + 只读 adapter），
**绝不在催货链路里造第二条 SQL 路径**（两路口径漂移 = 催错账）（`procurement_chase_lookup.py:14-16`）。

⚠️ **一个供应商一张单**：按 `supplierCode` 分组，每组一张草稿，同批次共享 `request_id`
（`procurement_chase_service.py:149-159, 273`）。供应商不在 `entity_mapping` ⇒ 该组**剔除**并进
`unresolvedSuppliers`（点名，不炸整批）；**整批**解析后没有可用行 ⇒ 422
（不静默产出空催货单）（`procurement_chase_service.py:290-294`）。

⚠️ **幂等键 = `sha256(供应商 + sorted(行身份对) + 期限)`**（`procurement_chase_service.py:76-93`）：
同选行 + 同期限 ⇒ 返回既有草稿（Copilot 重试安全）；**同 key 异 payload ⇒ 409**
（`procurement_chase_service.py:344-349`）。

⚠️ **默认答复期限的「日界」按 UTC 算**：`defaultReplyDeadline` 取「今天 + 3 天的 **23:59:59 UTC**」
⇒ 该瞬时在北京时区是**次日 07:59** ⇒ 对外函上写「Dec 2 07:59（北京时间 UTC+8）」，
**日历日比「今天 + 3 天」多一天**。这是**已登记的遗留**（`2026-11-27-chase-export/summary.md` §10 #4）。
日期粒度是刻意的（否则毫秒级差异会让「同选行重复提交」变成两张草稿 ⇒ 幂等失效）
（`procurement_chase_service.py:623-633`）。

⚠️ **单次上限 200 行**：`MAX_CHASE_LINES = 200`（`procurement_chase_service.py:62`），
回查侧同上限（`procurement_chase_lookup.py:40`）。

### 3. 编号：单号 / 批次号（并发安全）

| 编号 | 形态 | 日口径 |
|---|---|---|
| `chase_no` 催货单号 | `YYYYMMDD` + 4 位日内流水（0001–9999） | **业务日 UTC+8** |
| `request_no` 批次号 | `P` + `YYYYMMDD` + `HHMMSS` + 3 位秒内流水（001–999） | **业务时区 UTC+8** |

（`procurement_chase_numbering.py:73-95, 184-219`）

⚠️ **锁键必须与编号前缀同源派生**：锁键由业务日期 / 秒派生 ⇒ 若锁键按 UTC 日、号按业务日，
「同一天」的两个请求会拿到**不同的锁** ⇒ 互斥失效 ⇒ 撞号。⇒ 两者都来自 `_businessNow`（`procurement_chase_numbering.py:13-15, 191-192`）。

⚠️ **取号必须「剥掉前缀再转 int」**：对整串 `202611280042` 转 int 会得到 202611280042 ⇒
越界误判成「当日已用尽」（`procurement_chase_numbering.py:27-28, 143-144`）。
且转换用 `::numeric` **不用 `::int`**（流水位 ≥ 10 位时 `::int` 抛 `DataError` ⇒ **整事务中止**）。

⚠️ **列不存在 ⇒ fail-fast**：迁移 `0174` 未落地 ⇒ 抛 `ValidationError`，
**不静默从 0001 起算**（静默起算会在列被误删时发出重复号）。列探测用 `pg_catalog`
（**不捕获 SQL 异常**）—— PG 里一条语句失败会**中止整个事务**（`procurement_chase_numbering.py:51-59, 119-132`）。

⚠️ **`request_no` 不能建唯一索引**：一次创建出多张单时它们**共享**同一个批次号
⇒ 该列**不能**是 UNIQUE（`procurement_chase_models.py:79-81`）。
但 `chase_no` **是** UNIQUE ⇒ 撞号时落库 `IntegrityError`，DB 层是最后一道防线
（`procurement_chase_models.py:65-69`）。

⚠️ **取号顺序不能反**：`nextChaseNo` 必须在**写行之前**调用 —— 取号模块按「同前缀已落库的最大号 + 1」
分配 ⇒ 若本行的号还没落库，下一张单会算出**同一个**号（同事务内已 flush 的行才对 `max()` 可见）。
仓内 session 工厂 `autoflush=False` ⇒ `nextChaseNo` 内部**必须显式 `flush()`**
（`procurement_chase_service.py:351-356`；`procurement_chase_numbering.py:41-45, 193`）。

⚠️ **存量行没有业务单号**：`chase_no` / `request_no` 是迁移 `0174` 之后才有的列，存量行为 `NULL`
⇒ 展示 / 文件名回落 `chaseDraftId[:8]`。`displayChaseNo` 被 Word 抬头、Excel 信息 Sheet、
导出文件名**三处共用** ⇒ 口径永远一致（`procurement_chase_export_service.py:116-128`）。
⚠️ 注意 `getattr(draft, "chase_no", None)` 的兜底**只覆盖「值缺失」**，不覆盖「列不存在」
（那种情况 ORM 在 SELECT 阶段就炸了）（`procurement_chase_export_service.py:246-261`）。

### 4. 导出：**对外材料三道护栏**（权威来源：`2026-11-27-chase-export/summary.md` §2.1）

导出服务**只接收 immutable payload，不接触 DB / ORM / FastAPI**；API 层从 ORM 拼好 payload 再调用。

#### 护栏①：Excel 公式注入

外部数据（物料描述 / 供应商名 / 备注 / 单号）以 `=` 开头 ⇒ openpyxl 在**写入时**判定公式 ⇒
置 `data_type='f'` ⇒ 单元格变成**活公式**（`=HYPERLINK(...)` 外链、`=cmd|...` 命令）⇒
供应商在 Excel 里打开即执行。

**修法**：`_writeExcelCell` 在 `cell.value = ...` **之后**再覆盖 `cell.data_type = "s"`。
⚠️ 判定发生在**写入时** ⇒ 覆盖必须在其后；**只处理字符串**（数字 / 日期 / 布尔不动）
（`procurement_chase_export_service.py:315-328`）。

#### 护栏②：对外时间口径（**最容易漏的一条**）

`expected_reply_deadline` 是 `timestamptz`，经 asyncpg 返回 **UTC aware** ⇒ 直接渲染 UTC 墙钟 ⇒
对外承诺期限比页面口径（`toLocaleString()`）**早 8 小时**，且函上**无时区说明** ⇒
供应商无从判断（落款日期同源，可能差一天）。

**修法**：一律按**固定 `+08:00`** 渲染并标注 `（北京时间 UTC+8）`。
⚠️ **不用 `ZoneInfo("Asia/Shanghai")`** —— 容器（`python:3.12-slim`）可能没装 tzdata ⇒
`ZoneInfoNotFoundError`；中国无夏令时 ⇒ 固定 `timezone(timedelta(hours=8))` 完全正确。
⚠️ **naive 视为 UTC**（避免「按容器本地时区解读」这种隐式依赖）
（`procurement_chase_export_service.py:54-63, 170-208`）。

#### 护栏③：合计失实陈述

全部行 `open_qty` 为 `NULL` ⇒ 函上白纸黑字写「合计欠交 0」⇒ **等于向供应商断言「没有欠交」**
（明细单元格层面已正确区分「未知」与「0」，**合计层没跟上**）。

**修法**：三形态（`procurement_chase_export_service.py:396-431`）：

| 情形 | 文案 |
|---|---|
| 全部已知 | `合计欠交 X。` |
| 部分未知 | `合计欠交 X（其中 M 行数量待确认，未计入）。` |
| **全部未知** | `欠交数量待确认（全部 N 行数量未知，未计入合计）。` —— **绝不写「合计欠交 0」** |

⚠️ **NULL vs 0 的两层语义不同**：`_formatQuantity`：`None`（数量未知）⇒ **空串**；`0` 是合法值 ⇒ 显示 `0`。
合计按 0 计（未知量不贡献欠交量），**显示层仍留空** —— 把 NULL 呈现成 `0` 等于凭空断言「已收满」
（`procurement_chase_export_service.py:154-162, 396-402`）。

### 5. 抬头与审批轨迹

⚠️ **抬头公司名走 `system_config` 键 `chase.letter.company_name`**，**未配置 ⇒ 整行不渲染**
（不留空白行、不拿品牌名冒充）—— 写死一个「看起来像公司名」的值比留空**更危险**
（抬头错误的催货函更糟）（`procurement_chase_export_service.py:43-48, 442-443`）。

⚠️ **该键必须被 seed 出来（value = NULL）**：`PUT /admin/system-config/{key}` 对**不存在的 key** 抛 404
⇒ 没有种子行，admin **根本改不了抬头**（`seed_system_config.py:130-146`）。

⚠️ **只有 docx 读抬头**：xlsx 的信息 Sheet 没有公司名行 ⇒ xlsx 路径**不调** `_companyNameOf`
（避免「抬头留空」的噪声 warning）（`procurement_chase.py:379-380, 447-448`）。

⚠️ **读配置用 savepoint（`begin_nested`）隔离**：配置表读失败时 PG 会把当前事务置为 aborted，
不隔离的话后续查询会连环失败 ⇒ 一次配置读取故障就能把整张导出打成 500
（`procurement_chase.py:368-380`）。供应商名查询同理（`procurement_chase.py:102-134`）。

⚠️ **`decisions` 不渲染进任何产物**：审批轨迹是内部治理留痕，催货函与明细都是**外发给供应商**的材料
⇒ 外发会泄露审批过程（`procurement_chase_export_service.py:12-13, 442-480`）。

⚠️ **供应商抬头两产物同口径**：有名字 ⇒ `名字（编码）`；无名字 ⇒ **只显示编码**。
⚠️ 不能写成 `名字 or 编码（编码）` ⇒ 那会产出 `F109（F109）` 这种冗余抬头
（`procurement_chase_export_service.py:211-222`）。

⚠️ **非法 UUID 单号 ⇒ 404 而不是 500**：`chase_draft_id` 是 UUID 列，把任意字符串直接丢给 PG 会抛
`ValueError`（⇒ 500「服务端错误」）⇒ 先规范化（`_normalizedDraftId`）；两条 404（不存在 / 非法单号）
走**同一个异常类型** ⇒ 响应体形状一致（`procurement_chase.py:355-365, 440-444`）。

⚠️ **前端要兼容三种错误包络**：400 ⇒ `{"detail": "..."}`；403（`PermissionDenied`）⇒
`{"detail": {"code","message"}}`；404 ⇒ `{"success": false, "error": "..."}`
（`2026-11-27-chase-export/summary.md` §2.2）。

### 6. 上线动作：**随发版自动播种，无需手工**

| 项 | 口径 |
|---|---|
| 菜单行 `item.procurementChase`（sort 2750） | **随发版自动播种**（`seed_menu_config` 在 `main.py:423` 启动链）⇒ **无需**手工跑脚本 |
| 抬头键 `chase.letter.company_name` | **随发版自动播种**（`seed_chase_letter_config` 在 `main.py:443-445`，`seed_brand_config` 之后）；value 播种为**未配置（NULL）**，admin 随后填法定公司名 |
| 种子语义 | **内容型**通道（行不存在 ⇒ 插入；value 一个字都不动）⇒ admin 改过的抬头**不会被发版重置**。⚠️ 不用 `CHART_CONFIG_SEEDS` 那套 `DO UPDATE set value`（会覆盖 admin 调优） |
| 迁移 | **无 DDL / 无迁移**（导出只读既有表；抬头落在既有 `system_config`） |

### 7. 待交付（待到货）分析的**口径陷阱**

⚠️ **待交付统计不进编排**：欢迎态要求「进入即出数」，走 run 要等 worker 且烧 token ⇒ 直接调
handler / 只读 SQL（同一段口径），**零 LLM 成本**（`procurement_analytics.py:1-10`）。

⚠️ **数据源固定 THBI**（本体绑定唯一确定）；前端历史参数 `datasourceId` **不再接线**
（`procurement_analytics.py:102-103`）。

⚠️ **未处理异常会绕过 CORS 中间件 ⇒ 浏览器只见 CORS 错误**（2026-11-24 实测）⇒
数据源侧失败统一转 **502**；但 `DomainError` **保持原语义**（401/403/404/409/422），**不转 502**
（`procurement_analytics.py:119-129, 219-227, 286-292`）。

⚠️ **守卫顺序**：不可见的数据源（403）**先于**停用（409）—— L0 入口守卫
`guardDatasourceVisible` ⇒ `ensureDatasourceActive`；不可见的源**连「基地字典」都不读取**
（`procurement_analytics.py:157-159, 269-271`）。

⚠️ **多值参数用逗号分隔，不用重复键**：axios 默认把数组序列化成 `key[]=v`，与 FastAPI 的
`list[str]` 参数名对不上 ⇒ **静默收到空列表**（`procurement_analytics.py:64-73`）。

⚠️ **时间窗左闭右开** `[dateFrom, dateTo)`：待到货曾是闭区间、到货跟踪是左闭右开 ⇒
**末日订单在两者间被算进 / 算不进**，同一份数据两个数字（`procurement_query_utils.py:53-62`）。
`monthsBack` 夹紧到 `[1, 36]`（`procurement_query_utils.py:19`）。

⚠️ **Oracle 列名大写 vs 池化后小写**：`business_db_pool` 统一把列名小写化 ⇒ 用大写 key 去 `get`
**永远拿到 None** ⇒ 取值必须大小写不敏感（`colValue` / `_col`）
（`procurement_query_utils.py:65-80`）。

⚠️ **欠交量与脏数据**：`open_qty = PO_QTY - COALESCE(R.RECEIVED_QTY, 0)`；
统计 / 明细 / 计数**共用**同一条件 `open_qty > 0 AND open_qty < OPEN_QTY_SANITY_MAX(1_000_000)`
⇒ 超阈值行被剔除（多半是源侧录入错误，如 150 万）（`pending_delivery_query.py:304-338`）。

⚠️ **`isDirty` 是「开单时冻结」的标记**：欠交量 ≥ `OPEN_QTY_SANITY_MAX` ⇒ 催货单上打红标要求重点核对
（多半是源侧录入错误，催出去会把错值带给供应商）。阈值与待到货 / 到货跟踪**共用**
（`procurement_chase_models.py:131-137`；`procurement_chase_service.py:108-119`）。

⚠️ **明细页分页上限 200**，工具侧 50（明细页允许更多，便于翻页浏览）
（`procurement_analytics.py:230-231, 251`）。

⚠️ **前端表级可用性是 fail-open**：`useFeatureAccess` 在加载中 / 接口失败时先放行，执行层 403 兜底；
但 `canLoad` 在「未决或已判定不可用」时**不拉任何数据**（避免「点进去才 403」）
（`ProcurementPendingDeliveryPage.tsx:58-61`）。前端 `fmtQty` 对 `null/undefined` 显示 `-`（**不是 0**）。

⚠️ **`domain/export_limits.py` 与催货导出无关**：它是**前端 PDF 导出**的防御性上界
（PNG 解码字节 / 像素 / charts 条数）。别被文件名误导（`export_limits.py:1-12`）。

### 8. 其它口径统一

- **导出粒度**：**单张**，**任何状态可下载**（催货函是过程物料，催的时候就要能发出）。
- **导出权限**：统一 `requireAdmin`，与其它催货端点**同源同口径**，不做第二套权限体系。
- **文件含采购敏感数据 ⇒ `Cache-Control: no-store`**（`procurement_chase.py:474-475`）。
- **文件名**：RFC 5987（ASCII 回退名 + `filename*=UTF-8''…` 百分号编码）
  ⇒ `催货单_{单号}.xlsx`（`procurement_chase.py:412-417, 465-473`）。
- **Excel 明细表头固定第 1 行**、数据自第 2 行起 ⇒ 表头位置成为**可被程序化读取的量化契约**，
  下游解析不必猜表头行号（`procurement_chase_export_service.py:331-337`）。

## 架构与数据流

```
待交付明细页 / 采购 Copilot（到货跟踪）
  │
  ├─ GET /procurement/pending-delivery/{summary|lines|sites}
  │    └─ pendingDeliveryHandler / 直接只读 SQL
  │         └─ resolvePendingDeliveryBindings（本体绑定：订单类 + 收货类）
  │              └─ guardDatasourceVisible(403) → ensureDatasourceActive(409)
  │                   └─ adapter.execute_read_only（SQL Guard + 库侧只读）
  │
  └─ POST /procurement/chase/from-pending   （只传 {poNo, poLine}）
       └─ fetchPendingLinesEnriched（服务端回查 + MDM 补名）
            └─ ProcurementChaseService.createDraftFromPending
                 ├─ 分组 supplierCode → 一供应商一单
                 ├─ resolveSupplierEnterpriseKeys（entity_mapping）
                 ├─ nextRequestNo（批次号）→ 逐单 nextChaseNo（单号）
                 └─ 写 procurement_chase_draft + _line（**元数据库**）

催货单页
  ├─ validate / approve / reject / cancel / send
  │    └─ 状态机（ConflictError 409）+ 决策留痕（procurement_chase_decision）
  │         └─ send → ProcurementCommandPort（outbox 留痕）
  └─ GET /drafts/{id}/export?format=xlsx|docx
       ├─ _companyNameOf（system_config「chase.letter.company_name」，savepoint 隔离）
       ├─ _supplierNameOf（MDM 目录，查不到回落编码）
       ├─ buildChaseExportPayload（immutable dataclass）
       └─ renderChaseExcel / renderChaseDocx
            ├─ 护栏① _writeExcelCell → data_type='s'
            ├─ 护栏② _toBusinessTz（固定 +08:00）+ 「（北京时间 UTC+8）」
            └─ 护栏③ _totalSummary（NULL ≠ 0 的三形态）
```

**落点**：业务库**只读**；催货单 / 行 / 决策**只写元数据库**；外发经命令端口（outbox）。

## 接口契约

| 端点 | 鉴权 | 关键错误码 |
|---|---|---|
| `POST /chase/from-pending` | `requireAdmin` | 422（未选行 / 超 200 行 / 期限已过 / 整批无可用行）、409（幂等键冲突）、201 |
| `GET /chase/drafts`、`GET /chase/drafts/{id}` | `requireAdmin` | 404（不存在；⚠️ 旧端点对非法 UUID 仍打成 500 —— 已登记遗留） |
| `POST /chase/drafts/{id}/{validate,approve,reject,cancel,send}` | `requireAdmin` | 409（非法迁移 / 重复动作） |
| `GET /chase/drafts/{id}/export` | `requireAdmin` | 400（`format` 非法）、404（不存在 / 非法单号）、403 |
| `GET /procurement/pending-delivery/*` | **登录即可**（只读） | 403（数据源不可见）、409（数据源停用）、422（非法日期参数）、502（数据源侧失败） |

- **幂等**：`from-pending` 有幂等键（供应商 + 行 + 期限）；其余动作是「读-判-写」的单据状态推进，
  非法迁移一律 409。
- **写库**：`from-pending` 与各状态推进在 API 层 `await session.commit()`（`procurement_chase.py:219, 284, 304, …`）。
- **限流**：router 级 `rateLimitDep`（`main.py:931-935`）。

## 规则与约束

| 约束 | 落法 |
|---|---|
| 只读红线 | 业务库只经只读 adapter（本体绑定 + SQL Guard）；催货单写元数据库 |
| 服务端回查 | 只信 `{poNo, poLine}`；数量 / 日期 / 供应商一律回查 |
| 一个供应商一张单 | 按 `supplierCode` 分组；解析不到 ⇒ 剔除并点名 |
| 幂等 | `sha256(供应商 + sorted(行) + 期限)`；异 payload ⇒ 409 |
| 状态机 | 非法迁移 ⇒ 409；复制 RFQ 矩阵但不复用实现 |
| 导出三道护栏 | 公式注入 / 时区 / 合计失实 |
| 抬头 | `system_config` 唯一事实源；未配置 ⇒ 整行不渲染；**不阻塞导出** |
| 审批轨迹 | 不进对外产物 |
| 播种 | 菜单行 + 抬头键随发版自动播种；抬头种子是**内容型**（value 不覆盖） |
| 脏数据 | `open_qty ≥ 1_000_000` ⇒ 开单时冻结 `isDirty` 红标 |
| 数值格式化 | Decimal 累加避免浮点误差；去尾零且不出科学计数法 |

### 已知缺口

| # | 缺口 |
|---|---|
| 1 | 默认答复期限的「日界」按 **UTC** 算 ⇒ 对外函上的日历日比「今天 + 3 天」多一天（已登记，另批处理） |
| 2 | 既有催货端点对**非法 UUID 单号仍打成 500**（本批只修了新导出端点） |
| 3 | 催货单**真实业务数据在生产跑不通**（生产 DMZ ↔ 业务 Oracle 本就隔离）⇒ 导出功能本身可用（只读已落库的催货单，不直连业务库） |
| 4 | Word 催货函版式朴素（无标题居中 / 字号层级）—— 明确不做 |
| 5 | `notes` 当前**无 UI 输入口**（Copilot 结果卡创建时不暴露）⇒ 实际为空；将来开放须在输入处标注「对供应商可见」 |
| 6 | 并发确认 / 失效的专门并发用例缺失（行锁只有代码层保证） |

## 相关条目

- [[supplier-receipt-workflow]] — 供应商域收货口径（零库存 / 非零库存），是欠交量与收货聚合的业务背景
- [[business-domain]] — 采购域在平台业务域地图中的位置
- [[data-permission]] — 表级数据权限：`pending-delivery` 的 L0 入口守卫（可见性 403 先于停用 409）
- [[audit-log-system]] — 催货单状态推进写决策留痕（`procurement_chase_decision`），与审计面同源
- [[procurement-copilot]] — 兄弟条目：采购 Copilot（催货单的上游入口，结果卡创建成功后带跳转链接）
- [[procurement-bindings]] — 兄弟条目：采购源绑定（待到货 / 到货跟踪依赖的本体绑定解析）
- [[procurement-knowledge]] — 兄弟条目：采购知识（文档 / 实体 / 图谱 / 检索）
- [变更 SSOT：催货单导出（三道护栏的权威来源）](../changes/2026-11-27-chase-export/summary.md)
- [变更 SSOT：催货单闭环](../changes/2026-11-27-delivery-chase-closed-loop/summary.md)
- [变更 SSOT：催货单编号](../changes/2026-11-28-chase-numbering/summary.md)
