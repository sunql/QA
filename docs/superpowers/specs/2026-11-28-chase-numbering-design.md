# 催货单编号体系改造 —— 设计（2026-11-28）

## 背景与目标

现状（`backend/app/services/procurement_chase_service.py`）：

- `chase_draft_id`：**UUID**，内部主键与业务引用（导出文件名、路由参数、幂等键）都基于它
- `request_id`（批次）：`CHASE-{YYYYMMDDHHMMSS}-{uuid8}`，不可读、无序号含义

目标：

1. **催货单号** = `年月日` + **4 位流水码**（按日递增 `0001`–`9999`）
2. **批次号** = `P` + `年月日` + `时分秒` + **3 位流水码**（秒内递增 `001`–`999`）
3. **列表与详情**：供应商显示 **编码 + 姓名**（`名称（编码）`），查不到姓名时只显示编码

## 关键决策（用户确认）

| 决策点 | 结论 | 理由 |
|---|---|---|
| 单号字段 | **新增列**，不改 UUID 主键 | 存量数据、导出文件名、路由参数、幂等键全基于 UUID；换主键是破坏性变更且无收益 |
| 4 位流水作用域 | **按日递增** `0001`–`9999`，次日归 1 | 行业惯例（发票号）；单号内日期与流水自洽 |
| 3 位批次流水作用域 | **秒内递增** `001`–`999` | 与批次号的「时分秒」段配套 |
| **单号/批号的日期口径** | **业务日（UTC+8）** | 用户 2026-11-28 拍板：单号日期须对上用户当天的日历日 ⇒ 北京时间 11-29 07:00 创建的单号是 `202611290001`（**不是** UTC 日的 `202611280001`）。锁键派生与取号**必须用同一时区常量**，否则同日互斥失效 |
| 取号时机 | **创建事务内**（advisory lock + 取号 + 写行） | 号与数据同生共死 ⇒ 事务回滚不留「取了号没建单」的空洞 |
| 并发安全 | **PostgreSQL advisory lock**（同事务内） | 不用 PG sequence：仓库无序列先例，且序列全局递增、无法自然得到「日内 4 位」 |
| 存量单（无新号） | **回落显示 UUID 前 8 位**（如 `a51fb946`） | 不阻断使用；UUID 片段已是现有列表的展示形态 |

## 编号格式

| 编号 | 格式 | 示例 |
|---|---|---|
| 催货单号 `chase_no` | `YYYYMMDD`（**业务日 UTC+8**）+ 4 位日内流水 | `202611290001` |
| 批次号 `request_no` | `P` + `YYYYMMDD` + `HHMMSS`（**业务时区 UTC+8**）+ 3 位秒内流水 | `P20261129071512001` |

- 单号上限 **9999/日**、批次上限 **999/秒**；超限抛业务错误（不静默截断）
- 一次创建按供应商分组出**多张单**，**共享同一个批次号**（批次号每次创建只取一次）

## 数据模型

`backend/app/domain/procurement_chase_models.py` 新增两列（nullable，存量行 NULL）：

```python
chase_no:   Mapped[str | None]   # 业务单号 YYYYMMDD0001
request_no: Mapped[str | None]   # 批次号 P20261128071512001
```

迁移（alembic `0174`）：新增两列 + **唯一**索引 `ix_chase_draft_no`（按单号检索；两列 nullable ⇒ 存量 NULL 不受影响）。
**不回填存量行**。唯一索引是「取号逻辑出偏差 ⇒ 重复号静默落库」的 DB 级兜底。

## 取号实现

新增独立模块 `backend/app/services/procurement_chase_numbering.py`（单一职责：只管取号）：

```python
async def nextChaseNo(session) -> str          # YYYYMMDD0001
async def nextRequestNo(session) -> str        # P20261128071512001
```

实现要点：

- **advisory lock**：`pg_advisory_xact_lock(<hash>)` —— 锁键由「日期」/「秒」派生 ⇒ 同日/同秒的并发请求串行化。
  锁键与取号**共用同一个业务时区常量**（UTC+8）⇒ 不得各算各的。
  ⚠️ **仓内无生产代码先例**（仅测试 mock 里出现过该函数名）⇒ 已实测 PG 侧函数存在且可调用
  （`pg_proc` 有 2 个重载），但**锁粒度与超时行为需在本批测试中自证**（并发用例）。
- 取号：锁内查当日/该秒已分配的最大号 ⇒ +1 ⇒ 补零到 4/3 位
- **同一事务内**：取号与写行共用一个事务 ⇒ 回滚不留空洞
- `nextRequestNo` 在一次创建里**只调用一次**（多张单共享）
- 单号重复（理论上不该发生）⇒ 唯一索引兜底 + 明确报错，不静默重试

## 供应商编码 + 姓名

- `ChaseDraftRead` 新增 `supplierName: str | None`
- 列表接口（`GET /chase/drafts`）与详情接口（`GET /chase/drafts/{id}`）填充：
  **批量**查 MDM 目录（`loadMdmDirectory(session, entityType="SUPPLIER", codes=(...))`，一次查全部 ⇒ 无 N+1），
  查不到 ⇒ `None` ⇒ 前端回落显示编码
- 展示格式：`浙江省台州名门汽配有限公司（B034）`（有姓名）/ `B034`（无姓名）
- 与导出服务口径一致（导出已用 MDM 查名 + `名称（编码）` 格式）

## 前端

`frontend/src/pages/ProcurementChasePage.tsx`：

- 单号列：显示 `chaseNo`，为 NULL 时**回落 UUID 前 8 位**（存量单）
- 供应商列：显示 `名称（编码）`（无姓名则只显示编码）
- 批次列：显示 `requestNo`（新单），存量行回落 `requestId`（旧格式）

`frontend/src/api/procurementChase.ts` + `types`：补 `chaseNo` / `requestNo` / `supplierName` 字段

## 导出服务

`backend/app/services/procurement_chase_export_service.py`：

- 「催货单号」抬头行优先用 `chase_no`；为 NULL 时**回落 UUID 前 8 位**（与列表一致）
- 文件名同步：`催货单_{chase_no 或 uuid8}.xlsx`

## 错误处理

| 场景 | 行为 |
|---|---|
| 单号超过 9999/日 | 抛业务错误（HTTP 422），提示「当日单号已用尽，请联系管理员」 |
| 批次超过 999/秒 | 抛业务错误（同上口径） |
| MDM 查不到供应商名 | `supplierName=None` ⇒ 显示编码，**不阻塞**列表与导出 |
| 存量单（`chase_no` NULL） | 回落 UUID 前 8 位，不报错 |

## 测试

**后端**
- 取号：同日连续取号递增（0001、0002…）；跨日归 1；批次秒内递增
- 并发：两个并发请求取号**不撞号**（advisory lock 生效）
- 上限：日 9999 / 秒 999 抛业务错
- 列表/详情：`supplierName` 正确填充；MDM 查不到时为 `None`
- 迁移：`alembic upgrade head` 后两列存在、存量行为 NULL

**前端**
- 列表渲染 `名称（编码）`；无姓名时只显示编码
- 存量单单号列回落 UUID 前 8 位

## 影响面与部署

- **含 DDL**：alembic 迁移 `0174`（新增两列 + 索引）⇒ 发版须做迁移校验与回滚边界
  （回滚需 `alembic downgrade`，回滚边界 = 迁移前版本）
- 后端：模型 + 迁移 + 取号新模块 + service 取号与列表填充 + schema 补字段 + 导出服务改抬头/文件名
- 前端：类型 + API + 列表页展示
- 不改：状态机、审批流、幂等键算法、UUID 主键、导出格式结构

## 关联

- 导出功能 spec：`docs/superpowers/specs/2026-11-27-chase-export-design.md`
- 催货单变更记录：`Harness/changes/2026-11-27-chase-export/summary.md`
- 发版纪律：`Harness/skills/thdeploy/SKILL.md`
