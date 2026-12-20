# ONT-06 · 设计（design）

> 原则：**复用优先**（采购 Copilot / 待到货 / 明细页 / 权限引擎 / 证据链全部复用），
> 只在可独立执行处补测试与证据；已复现缺口**如实登记**，不为了演示改预期或放宽权限。

## 1. 范围与边界（任务书 §2 / V1.4 范围）

| 决定 | 说明 |
|---|---|
| 采购只做**脱敏只读演示** | 不新建采购看板/独立统计 SQL；不接通 ERP 写回；不实际催交/发送 |
| 旧写入场景 E06/E07/E08 **退出采购验收** | 仅记录 E06R～E08R 新增只读检查；**不把旧写入场景记为通过** |
| `procurement_chase` 仅作隔离检查对象 | 测试探针拦截其写服务/命令端口；仅对**已失权身份**验证旧动作链接 403（不调用真实写操作） |
| 三种身份 A / A+B / none | 用真实 `data_permission_asset_grant` 行谓词 + 旧表级授权表达；不使用 mock 权限 |
| 数据源只读 | 生产 Oracle THBI 本机不可用且全仓测试禁止真实 Oracle 连接 ⇒ 用真实 PG 独立 schema 替身（见 §3） |
| 不新建复制/导出能力 | T05 记录当前不可达（404/405），不为其新建接口 |
| 不替代 G1/G2 签署 | 不把模拟结果计入 G3；无批准不发布（T07 阻塞） |

## 2. 契约与配置决定

### 2.1 复用面（未改生产代码）

- 入口：`POST /api/v1/procurement/copilot/messages`（mode=task/stream）、会话详情/列表；
- 确定性统计：`GET /api/v1/procurement/pending-delivery/{summary,lines,sites}`；
- 权限：`resolveEffectiveAssets`（资产键 + 行谓词）、`assertTablesAllowed`（执行层唯一安全边界）、
  `resolveObjectDirectoryScope`（目录过滤先于统计/分页）、`computeFeatureAccess`；
- 催货单写入口保持既有 `requireAdmin`（未放宽、未改动）。

### 2.2 测试用固定时钟（不改生产时钟）

- 任务书：固定工厂当地日期 `2026-12-14`，按日比较。
- 实现：测试进程内把 `pending_delivery_query.date` / `procurement_analytics.date` 换成
  `FixedDate`（`today()` 恒返回 2026-12-14），仅影响测试进程；生产默认不变。
- 记录时区：`Asia/Shanghai（工厂当地日期，按日比较）`。

### 2.3 三种身份的权限表达

| 身份 | 资产授权（asset 口径） | 行谓词 | 旧表级授权（feature-access） |
|---|---|---|---|
| `ont06-a`（A） | 订单行 / 收货行 / 基地字典 | 订单+收货 `ORG_CODE = 'A'`；基地 `FCY_0 = 'SITE_A'` | 三张必需表 |
| `ont06-ab`（A+B） | 同上 | 订单+收货 `ORG_CODE IN ('A','B')`；基地 `FCY_0 IN ('SITE_A','SITE_B')` | 三张必需表 |
| `ont06-none`（none） | **无** | — | **无** |

- 资产授权需同时授 `DWD_PURCHASE_ORDER_DTL` / `DWD_GOODS_RECEIPT_DTL` / `DIM_FACILITY`
  （后者服务 `/sites` 端点；其行谓词按 `FCY_0` 而非 `ORG_CODE`）。
- 旧表级授权只为 `GET /data-permissions/feature-access`（既有实现读取旧口径）与
  工作台兼容判定；两套口径方向一致（都按身份给/不给）。

### 2.4 目录对象与「附属域不扩权」

- 对象：`PO`（头类 `DWD_PURCHASE_ORDER_DTL`）、`GR`（`DWD_GOODS_RECEIPT_DTL`）、
  `SUPPLIER`（`ThbiDimSupplier`，**附 QUALITY 域但不授权**）、`NCR`（QUALITY，未绑类）。
- A / A+B 只授订单与收货两张表 ⇒ 目录只见 `GR,PO`；`SUPPLIER` 虽附 QUALITY 仍不可见；
  `NCR` 跨域不可见；none 目录为空、直链 403 且不含受限标题。
- 工作台 `GET /object-workbench/{code}` 按既有契约「读开放（元数据）」：无权身份
  返回 `canQueryInstances=false`（数据实例不可达）。本文档如实记录该既有边界（D01/D03
  已登记「读开放 ≠ 数据可读」）。

## 3. 源库替身边界（真实 PG 独立 schema + 真实守卫）

生产业务源是 Oracle THBI，本机无 Oracle 实例且全仓测试**禁止真实 Oracle 连接**
（`forbidRealOracleConnections`）。为了既满足「真实数据库对象」又不碰共享/生产库：

| 层 | 夹具做法 | 是否真实 |
|---|---|---|
| 元数据库（权限/目录/本体/绑定/对象/用户） | 专用 PG `localhost:5434/qa_metadata_test_v14ont06`，alembic `upgrade head` | ✅ 真实 PG 行 |
| 业务源表 | 同测试实例独立 schema `thbi`（`DROP/CREATE SCHEMA` 每用例隔离），真实表 + 真实行（D1–D7） | ✅ 真实 PG 对象 |
| 执行层守卫 | `LocalThbiAdapter` 先调真实 `assertTablesAllowed`（用户作用域 + 资产口径 + 行谓词） | ✅ 真实守卫 |
| 连接/方言 | 适配器把 Oracle 片段（`NVL` / `TRUNC(date)` / sqlglot 重生成的 `TO_DATE` / `FETCH FIRST`）确定性翻译为 PG 后，在真实 PG 只读事务（`SET TRANSACTION READ ONLY`）执行 | ⚠️ 方言替身（只覆盖当前 builder 片段） |

- 该替身**只替换业务库连接与方言**；不复制查询/权限引擎，不 mock 数据层。
- 证据里记录替身边界；生产 Oracle 行为仍待真实环境验证（`unknown`，不写 0）。

## 4. 绑定缺口登记（不迁就实现）

当前 `seed_procurement_bindings` 绑定/查询只消费：

- 订单：`PO_NO / PO_LINE_NO / PO_QTY / ORDER_DATE / SUPPLIER_CODE / ITEM_CODE / EXP_RCV_DATE / PUR_SITE_CODE`
- 收货：`PO_NO / PO_LINE_NO / RCV_QTY_STU`
- 基地：`FCY_0 / FCYNAM_0`

D1–D7 需要的口径与现值对照：

| 口径 | 现有绑定/实现 | 结论 |
|---|---|---|
| 组织键 | 未绑定组织列；`_receiptJoin` 只按 `PO_NO+PO_LINE_NO` 汇总 | **缺口**：A+B 同号跨组织碰撞（D1/D5 各算 10 而非 30/80） |
| 关闭行排除 | 无关闭标记/过滤 | **缺口**：D7（已关闭）被计入欠交与逾期 |
| 无日期异常单列 | `OVERDUE_DAYS` 为 NULL ⇒ 不计逾期，但 summary 无异常计数 | **缺口**：D4 不单列 |
| 冲销 | 收货 `SUM(RCV_QTY_STU)` 接受负数量行 | **可表示**（D6 60-10=50 ⇒ 未交 30） |
| 单位 | 无单位属性，直接求和 | **结构缺口**（本夹具全为「件」不触发混加） |
| 来源系统 | 未绑定/未分组 | **缺口**（按来源→组织→订单号→行号汇总未实现） |

处置：**保持任务书预期不变**；C03/C04/C10 标 FAIL/缺口并交责任包（采购查询 / 绑定线）。
测试 `test_v14_ont06_fixture_scope.py` 明确断言「真值 ≠ 现实现」并写入
`evidence/reconciliation.csv`、`evidence/binding-gaps.json`。

## 5. T06 只读探针设计

- `WriteProbe` 拦截：`ProcurementChaseService` 全部写方法、`ProcurementRfqService`
  写方法、`WorkflowOrchestrator.drive`、`SimulatedErpSrmAdapter.send*/query*`、
  RFQ outbox consumer（`pollRfqOutboxOnce`/`_dispatch`）、`httpx.AsyncClient.send`
  非 `http://test`（ASGI 被测 app）主机；命中即记录并抛错。
- 零写入判据：业务表（chase/rfq/workflow 实例/步骤/命令/审批）与队列表
  （`workflow_outbox` / `research_event_outbox`）增量 **0**；权限配置表增量 **0**；
  正常会话/审计（`agent_orchestration_*` / `audit_outbox` / copilot 会话）允许增量。
- E08R：SSE 超时只发 `copilot_error(errorType=timeout)`，不发 `copilot_done`，
  run 保持 `QUEUED`（不伪装成功）；重试后仍零副作用；流式终态答案与
  `/agent-runs/{runId}` 非流式读取逐字一致。

## 6. T04/T05 可独立复验 + 缺口登记

| 项 | 现有实现 | 结论 |
|---|---|---|
| 缓存 key 含身份/权限版本/筛选/limit | `_pendingCacheKey`（`pending_delivery_query.py`） | PASS（A 与 A+B 不串、撤权 bump 版本后不复用旧缓存） |
| 追问筛选切换 | `supplierKeys` 进入 key | PASS（甲→清除筛选结果不同） |
| 同日源数据变更 | 缓存 key **无数据新鲜度戳**；TTL 到当日午夜 | **缺口**：同日补收后同参仍返回旧值（C10 FAIL） |
| Copilot 会话历史重验 | `getCopilotConversation` 直接返回 `run.final_answer` | **缺口**：撤 B 后旧答案仍含 B 信息/旧 140（C07 FAIL） |
| 复制/导出 | Copilot 无此类端点 | 记录不可达（404/405），不新建 |

注：Copilot **同日复用键**已有数据戳（`_scenarioDataStamp`，0171 既有实现 +
`test_copilot_reuse_data_stamp.py` 复用），但确定性待到货结果缓存的同源新鲜度
未接入 ⇒ 属同族缺口，交 P1-08 / 采购查询责任包统一处理。

## 7. 迁移决定

**无迁移、无 DDL、无接口契约变更、无生产代码改动**（本包为测试 + 归档 + 脱敏素材）。
alembic head 保持 `0219`。
