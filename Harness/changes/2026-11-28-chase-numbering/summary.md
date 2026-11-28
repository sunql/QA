# 变更：2026-11-28-chase-numbering（催货单编号体系：业务单号 + 批次号 + 供应商名称）

- **日期**：2026-11-28
- **作者**：Claude
- **Phase**：采购 · 催货单闭环（feat/delivery-chase-closed-loop 之上）
- **状态**：✅ **已发版生产（2026-11-28）**——迁移 0174 已执行（alembic_version=0174）、
  三容器已切换（backend/worker 同镜像 + frontend）、验收通过（真实数据创建 ⇒ 单号
  `202611280001` + 批次 `P20261128224354001` + 供应商名称（编码） + 导出抬头/文件名）。
  发版方案见 [2026-11-28-release-1128-numbering/runbook.md](../2026-11-28-release-1128-numbering/runbook.md)。
  （终审已过：0 Critical / 0 Important；本轮修了 2 条 Important + 2 个附带项）
- **关联变更**：
  [2026-11-27-chase-export](../2026-11-27-chase-export/summary.md)（催货单导出 + 菜单入口）、
  [2026-11-27-delivery-chase-closed-loop](../2026-11-27-delivery-chase-closed-loop/summary.md)（催货单闭环首发）、
  [2026-11-27-release-1127-chase01](../2026-11-27-release-1127-chase01/summary.md)（首发发版）
- **迁移版本**：**`0173`（催货行 `is_dirty`）+ `0174`（催货单编号两列）**
- **设计稿**：[docs/superpowers/specs/2026-11-28-chase-numbering-design.md](../../../docs/superpowers/specs/2026-11-28-chase-numbering-design.md) ·
  **实施计划**：[docs/superpowers/plans/2026-11-28-chase-numbering.md](../../../docs/superpowers/plans/2026-11-28-chase-numbering.md)
- **MEMORY**：[qa-system-chase-numbering-deploy-order.md](../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-chase-numbering-deploy-order.md)

---

## 1. 需求

**做什么**：给催货单一套**对外可读**的编号，并让用户在界面上看到它。

| 能力 | 落地 |
|---|---|
| 催货单号（业务单号） | `YYYYMMDD` + 4 位日内流水（`0001`–`9999`），例 `202611290001` |
| 批次号（对外批次标识） | `P` + `YYYYMMDD` + `HHMMSS` + 3 位秒内流水（`001`–`999`），例 `P20261129070012001` |
| 供应商可读 | 列表/详情/导出统一显示「名称（编码）」；MDM 查不到 ⇒ 只显示编码 |
| 对外材料一致 | 导出的 Word 抬头 / Excel 信息行 / 文件名**共用**新单号 |

**为什么**：改造前催货单只有 UUID（`a51fb946-…`）与不可读的 `CHASE-2026…-ab12cd34` ⇒
采购员对供应商念单号、供应商回信引用单号都对不上；批次号 `CHASE-…` 无序号含义、
无法按批次检索。

**验收标准（用户视角）**：新建催货单 ⇒ 列表第一列显示 `202611290001`；
点「详情」弹窗看到**同一个**单号与**同一个**批次号；供应商列显示「浙江省台州名门汽配有限公司（B034）」；
下载 Word，抬头写的是 `202611290001` 而非 UUID 片段。

## 2. 设计评审

### 2.1 编号体系（≥ 2 候选）

| 候选 | 结论 | 理由 |
|---|---|---|
| **A. 新增列 `chase_no` / `request_no`**（保留 UUID 主键） | ✅ **采用** | UUID 是内部主键，导出文件名/路由参数/幂等键全基于它 ⇒ 换主键是破坏性变更且零收益 |
| B. 把 UUID 换成业务号做主键 | ❌ | 存量数据、幂等键、导出文件名、路由参数全部要改 ⇒ 风险与收益完全不成比例 |
| C. 用 PG sequence 生成单号 | ❌ | 序列**全局递增** ⇒ 得不到「日内 4 位」；且仓内无序列先例 |

### 2.2 单号/批次号的日期口径

| 候选 | 结论 | 理由 |
|---|---|---|
| A. **业务日（UTC+8）** | ✅ **采用** | 用户 2026-11-28 拍板：单号日期须对上用户当天的日历日 ⇒ 北京时间 11-29 07:00 创建的单号是 `202611290001`，**不是** UTC 日的 `202611280001` |
| B. UTC 日 | ❌ | 单号日期比用户看到的当天早一天 ⇒ 用户不认 |

⇒ **锁键与取号必须用同一个时区常量派生**（否则同日的两个请求拿到**不同的锁** ⇒ 互斥失效 ⇒ 撞号）。

### 2.3 并发安全

| 候选 | 结论 | 理由 |
|---|---|---|
| A. **`pg_advisory_xact_lock`（事务级锁）** | ✅ **采用** | 事务回滚 ⇒ 号随之回滚（不留「取了号没建单」的空洞）；锁键由日期/秒派生 ⇒ 同日/同秒串行化 |
| B. 应用层 asyncio 锁 | ❌ | 多 worker/多进程下失效 |
| C. `SELECT ... FOR UPDATE` | ❌ | 表内无「当前最大号」行可锁 |

### 2.4 列存在性探测

| 候选 | 结论 | 理由 |
|---|---|---|
| A. **`pg_catalog` 探列**（`pg_attribute` + `to_regclass`） | ✅ **采用** | 探测查询本身永不失败 ⇒ **不污染事务** |
| B. 捕获 SQL 异常 | ❌ | PG 里一条语句失败会**中止整个事务** ⇒ 后续语句全报 `InFailedSQLTransaction` ⇒ 一次探测失败连累整个创建事务 |

### 2.5 索引（`ix_chase_draft_no`）

| 候选 | 结论 | 理由 |
|---|---|---|
| A. **UNIQUE** 索引 | ✅ **采用** | 取号逻辑（锁内查最大号 + 1）若出偏差会算出重复号 ⇒ DB 层兜底 ⇒ `IntegrityError`（**响亮失败**），而不是静默写进两条一模一样的单号 |
| B. 普通索引 | ❌ | 撞号时无声写入 ⇒ 单号不再是唯一标识 |
| — | **`request_no` 刻意不建唯一索引** | 一次创建按供应商出**多张单** ⇒ 它们**共享**同一个批次号 ⇒ 加唯一索引会直接让第二批创建失败 |

### 2.6 存量行

迁移 **零回填** ⇒ 存量行两列 NULL ⇒ 展示**回落**：
催货单号回落 UUID 前 8 位（`a51fb946`）；批次号回落旧内部标识 `requestId`；供应商回落只显示编码。
**回落而非 fail-fast**：存量单必须仍可列表、可详情、可导出。

## 3. 数据模型变更

**表**：`procurement_chase_draft`（既有表）**加两列 + 一个唯一索引**。`procurement_chase_line` / `procurement_chase_decision` **不变**。

### 3.1 迁移 `0173_procurement_chase_line_dirty_flag.py`（随本批发版）

| 列 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `procurement_chase_line.is_dirty` | BOOLEAN | NOT NULL，default `false` | 欠交量异常（≥ 1,000,000）标记 ⇒ 催货单上打红色标识要求重点核对 |

`downgrade 0172` ⇒ 只 drop 这一列（**催货单数据不丢**）。

### 3.2 迁移 `0174_procurement_chase_numbering.py`（随本批发版）

| 列 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `procurement_chase_draft.chase_no` | VARCHAR(32) | **可空** | 业务单号 `YYYYMMDD` + 4 位日内流水；存量行 NULL |
| `procurement_chase_draft.request_no` | VARCHAR(32) | **可空** | 批次号 `P` + `YYYYMMDD` + `HHMMSS` + 3 位秒内流水；存量行 NULL |

索引：`ix_chase_draft_no(chase_no)` —— **UNIQUE**（见 §2.5）。
PG 的 UNIQUE 允许多个 NULL ⇒ 存量行不冲突、不回填。

- **零回填** ⇒ 存量行两列保持 NULL（展示回落，见 §2.6）。
- `downgrade 0173` ⇒ drop 唯一索引 + drop 两列（**催货单数据本身仍保留**）。

## 4. 接口契约变更

**无新增端点、无状态机变化**。既有 DTO 补三个可空字段（`ChaseDraftRead` ⇒ camelCase 输出）：

| 字段 | 类型 | 语义 |
|---|---|---|
| `chaseNo` | `string \| null` | 业务单号；存量行 null ⇒ 前端回落 UUID 前 8 位 |
| `requestNo` | `string \| null` | **本单自己创建时**的批次号；存量行 null |
| `supplierName` | `string \| null` | MDM 目录里的供应商名称；查不到 / 查询失败 ⇒ null（前端回落编码） |

- 填充端点：`GET /procurement/chase/drafts`（列表）、`GET /procurement/chase/drafts/{id}`（详情）、
  以及 validate / approve / reject / cancel / send 的**详情响应**、**创建响应**。
- ⚠️ **`requestNo` 是「本单自己的批次号」**，不是「最近一次请求的批次号」：幂等复用时
  （`createDraftFromPending` 命中既有单）该单保留**它原来那个**批次号，本次请求新算的批次号被丢弃
  ⇒ 列表/详情返回各单**自己**的 `request_no` 是**正确语义**，不要为了「同批一致」去改写既有单。

## 5. 实现要点

| 文件 | 职责 |
|---|---|
| `backend/app/services/procurement_chase_numbering.py` | **纯取号**：`nextChaseNo` / `nextRequestNo`；业务时区归一、advisory lock、`pg_catalog` 探列、剥前缀转数值（`::numeric` 避免溢出）、上限抛业务错 |
| `backend/app/domain/procurement_chase_models.py` | ORM 加两列 + UNIQUE 索引 |
| `backend/alembic/versions/0174_procurement_chase_numbering.py` | 加两列 + 唯一索引 |
| `backend/app/services/procurement_chase_service.py` | 创建事务内取号（**批次号循环外取一次**、单号逐张取）并写行 |
| `backend/app/api/v1/procurement_chase.py` | `_draftRead` 填三字段；`_supplierNames` **批量**查 MDM（一次查询无 N+1，**savepoint 隔离** ⇒ 目录读故障不打 500） |
| `backend/app/schemas/procurement_chase.py` | DTO 补三字段 |
| `backend/app/services/procurement_chase_export_service.py` | `displayChaseNo` = `chaseNo or chaseDraftId[:8]`；Word 抬头 / Excel 信息行 / 文件名**共用**它 |
| `frontend/src/api/procurementChase.ts` | `ChaseDraft` 补三字段（保留旧 `requestId` —— 存量回落依赖它） |
| `frontend/src/pages/ProcurementChasePage.tsx` | **列表与详情共用同一组格式化函数**（见 §5.1） |

### 5.1 前端口径统一（2026-11-28 整支终审 Important ①）

**问题**：详情弹窗渲染 `detail.draft.requestId`（旧内部标识），列表渲染 `requestNo`
⇒ 两处 i18n 标签都是「批次」⇒ **同一个概念在两个界面显示两个不同的值**；
且详情没显示供应商名称（后端早已送到，只差前端）⇒ 新批次号**只在列表可见**，
而用户对外引用时看的恰恰是详情弹窗（列表只给 20 条一页）。

**修法**（**口径由结构保证**，不靠人工对齐）：

- 三个**模块级**格式化函数 `formatChaseNo` / `formatSupplier` / `formatRequestNo`
  —— 入参刻意收窄成「展示所需的最小字段」的 interface（不是整张 `ChaseDraft`）
  ⇒ 列表行与详情草稿**只能**走同一组函数，详情**不可能**另写一份口径；
- 详情 Descriptions **新增「催货单」项**（`formatChaseNo`）、**「批次」项**改用 `requestNo`
  （null 回落 `requestId`，与列表同口径）、**「供应商」项**改用 `formatSupplier`
  （名称（编码）/ 只显示编码，与列表同口径）。

## 6. 测试

| 文件 | 覆盖 |
|---|---|
| `backend/app/tests/unit/test_procurement_chase_numbering.py` | 单号/批次号格式与递增、跨日归 1、**并发不撞号**（双 session，5 路同号）、上限抛业务错、探列 fail-fast（列缺失 ⇒ 抛错不静默从 0001 起算）、四项变异自证（锁键时区 / 编号时区 / `::numeric`→`::int` / fail-fast→静默 0） |
| `backend/app/tests/integration/test_procurement_chase_numbering_api.py` | 创建落两列且格式正确、**业务日 ≠ UTC 日**、同批多张单共享批次号、同批多张单**单号互不相同**、存量行两列 NULL、重复单号被 UNIQUE 索引挡下（`IntegrityError`） |
| `backend/app/tests/integration/test_procurement_chase_supplier_name_api.py` | 列表带供应商名 + 两个新编号字段、**MDM 一次查询（无 N+1）**、查不到 ⇒ null、**MDM 异常 ⇒ 列表/详情仍 200**、详情带名、幂等复用单保留**自己**的批次号；**终审新增**：**列表与详情的批次值一致（不变式）** + **详情在 `chaseNo` 为 null 时不崩** |
| `backend/app/tests/unit/test_procurement_chase_export_service.py` | payload 拼装 / Excel 结构 / Word 关键文本 / 抬头未配置不渲染 / 决策不外泄 / 数量 0 与未知的区分 / Excel 公式注入 / 业务时区渲染 / 合计三形态 / 供应商抬头两产物一致 / **单号优先 + 回落 UUID 前 8 位** |
| `backend/app/tests/integration/test_procurement_chase_export_api.py` | 200 + 附件 / 合法 OOXML / 404 / 400 / 401 / 403 / 公司名未配置仍可导出 / MDM 命中与回落 / 启动链播种守卫；**终审新增**：导出抬头与文件名用**业务单号**（端到端） |
| `frontend/src/tests/ProcurementChaseExport.test.tsx` | 请求形状 / 三种错误包络 / 文件名（RFC5987 + 本地兜底）；菜单 seed ↔ i18n ↔ 路由三方对齐；创建后跳转链接；点某行 Excel ⇒ 用**那一行**的 draftId；列表三列展示与存量回落；**终审新增**：**详情弹窗的批次值与列表一致**（旧 `requestId` 不再出现）+ **详情显示「名称（编码）」与业务单号** + **详情在 `chaseNo`/`requestNo` 为 null 时不崩且回落同一口径** |
| `frontend/src/tests/chasePageDirtyMarker.test.tsx` | 欠交量异常行红色标识 |

**结果**：后端 **56 passed**（本轮涉及三个文件：supplier-name integration + export integration + export unit）；
前端 **18 passed**；`ruff` 全绿；`tsc --noEmit` exit 0。

**不变式测试的承重自证**：把详情弹窗改回渲染 `requestId` / `supplierCode` ⇒ 前端
**3 个新用例全红**（批次一致 / 供应商名 / 存量回落）⇒ 断言真的咬住了 ①，不是摆设。

## 7. 安全审查

- **触发 `security-reviewer`**（对外材料 + 外部数据写入文件 + 认证端点）。
- **CRITICAL（已修）**：Excel 公式注入（外部数据 → 活公式，供应商打开即执行）⇒ 写入后强制 `data_type='s'`。
- **HIGH（已修）**：对外时间无时区标注且用 UTC 墙钟 ⇒ 对外承诺期限比系统口径早 8 小时 ⇒ 业务时区 + 时区标注。
- **HIGH（已修）**：数量未知时「合计欠交 0」⇒ 对供应商的失实陈述 ⇒ 合计层跟上明细层的「未知 vs 0」区分。
- **MEDIUM（已修）**：供应商抬头两产物口径不一致 / `F109（F109）` 冗余 ⇒ 统一为「有名字 `名字（编码）`、无名字只显示编码」。
- **MEDIUM（本批·Important ①）**：列表与详情**同一概念两个值** ⇒ 口径统一到一组格式化函数（§5.1）。
- **LOW（本批·附带 ③）**：导出服务 `getattr(draft, "chase_no", None)` 的注释比代码乐观
  ⇒ **只改注释**（不改行为）：明确「列不存在 ⇒ ORM 在 SELECT 阶段就抛异常，默认值永远轮不到；
  本 `getattr` 只处理**存量行的 None**」。
- **NOTE（不做）**：Word 催货函版式美化（标题/居中/字号）—— 属观感优化，本批不做。

## 8. 部署验证

### 8.1 ⚠️ 发版顺序硬约束（本批最硬的部署约束）

**生产当前 alembic = `0172`**（2026-11-27 实测）⇒ 本批要带 **`0173` + `0174` 两个迁移**。

> **必须先 `alembic upgrade head`（含 0173 + 0174），再切新镜像。**

**为什么顺序反了会「整体不可用」（而不只是「创建 422」）**：

- 读路径**直接依赖 ORM 映射**：`_draftRead` 读 `draft.chase_no` / `draft.request_no`
  ⇒ ORM 的 SELECT 会带上这两列 ⇒ **迁移 0174 未落地 ⇒ 列表 / 详情 / 导出全部 500**
  （PG 报 `column does not exist`）。
- 只有**创建路径**有 fail-fast 保护（取号模块自己用 `pg_catalog` 探列 ⇒ 缺列时抛业务错 ⇒ 422）；
  **读路径没有**（它直接依赖 ORM 映射 ⇒ SELECT 阶段就炸）。
- ⇒ 顺序反了 ⇒ **催货单模块整体不可用**（列表 / 详情 / 导出 500），**不只是创建失败**。

**回滚边界**：新代码必须**先退到 0173 之前**（即先 `alembic downgrade 0173`，再回滚镜像）——
理由同上：旧镜像的 ORM 不含这两列，库留在 0174 时旧镜像**能读**（多两列无害），
但**新镜像 + 0172 的库**才是致命组合。**回滚顺序与升级顺序相反：先降库，再换镜像。**

| 项 | 口径 |
|---|---|
| 生产当前 alembic | **`0172`** ⇒ 本批带 **`0173` + `0174`** |
| 升级顺序 | **先 `alembic upgrade head`（0172 → 0173 → 0174），再切新镜像** |
| 升级顺序反了的后果 | **列表 / 详情 / 导出全部 500**（`column does not exist`），催货单模块**整体不可用**（不只是创建 422） |
| 回滚顺序 | **先 `alembic downgrade 0173`（drop `ix_chase_draft_no` + 两列），再回滚镜像** |
| 回滚代价 | `0174` downgrade 只 drop 一索引 + 两列 ⇒ **催货单数据本身不丢**；`0173` downgrade 只 drop 一列 |
| 存量行 | 两列 NULL ⇒ 列表/详情/导出**统一回落** UUID 前 8 位（批次回落旧 `requestId`） |

### 8.2 冒烟结果

**本地（真实 PG + 完整 API 链路）**

```bash
cd backend
PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PGPW}@127.0.0.1:5433/qa_metadata_test_sdd" \
TEST_NEO4J_URI=bolt://localhost:7688 \
  uv run pytest app/tests/integration/test_procurement_chase_supplier_name_api.py \
                   app/tests/integration/test_procurement_chase_export_api.py \
                   app/tests/unit/test_procurement_chase_export_service.py -q
uv run ruff check app/services/procurement_chase_export_service.py
```

→ `56 passed in 51.70s`；`ruff` → `All checks passed!`

```bash
cd frontend
npx vitest run src/tests/ProcurementChaseExport.test.tsx   # → 18 passed (18)
npx tsc --noEmit                                            # → exit 0
```

**人工验收（浏览器 / 端点）**

1. 采购 Copilot → 到货跟踪 → 勾选未到货行 → 「按供应商创建催货单」⇒ 提示里出现「查看催货单」链接；
2. `/procurement/chase` 列表：第一列显示 `202611290001`（不是 UUID 片段）、供应商列显示「名称（编码）」、
   「批次」列显示 `P20261129070012001`；
3. 点某行「详情」⇒ 弹窗里的**催货单**= `202611290001`、**批次**= `P20261129070012001`
   （**与列表逐字相同**）、**供应商**= 「名称（编码）」；
4. 存量单（迁移前建的）⇒ 三处都回落（UUID 前 8 位 / 旧 `requestId` / 只显示编码），**不崩**；
5. 下载 Word ⇒ 抬头「催货单号」= `202611290001`；文件名 = `催货单_202611290001.docx`。

**生产**

- ⚠️ 生产 DMZ 到业务 Oracle `192.168.205.70:1521` **本就隔离**（2026-09-30 已有先例）
  ⇒ 催货单的**真实业务数据**在生产跑不通（见
  [2026-11-27-release-1127-chase01](../2026-11-27-release-1127-chase01/summary.md) §5.1）；
- ⇒ 发版 runbook 的验收探针要写明这一点，别让生产验收把「业务库不可达」误判成催货功能坏了。

## 9. 关联

- 设计稿：[docs/superpowers/specs/2026-11-28-chase-numbering-design.md](../../../docs/superpowers/specs/2026-11-28-chase-numbering-design.md)
- 实施计划：[docs/superpowers/plans/2026-11-28-chase-numbering.md](../../../docs/superpowers/plans/2026-11-28-chase-numbering.md)
- 导出变更：[2026-11-27-chase-export](../2026-11-27-chase-export/summary.md)
- 闭环变更：[2026-11-27-delivery-chase-closed-loop](../2026-11-27-delivery-chase-closed-loop/summary.md)
- 发版纪律：[thdeploy 技能](../../skills/thdeploy/SKILL.md)
- Rules：[变更记录强制规范](../../rules/变更记录强制规范.md)、[测试规范](../../rules/测试规范.md)
- Wiki：[数据模型（采购催货单编号两列）](../../wiki/data-model.md)
- Memory：[qa-system-chase-numbering-deploy-order.md](../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-chase-numbering-deploy-order.md)
- SDD 报告：`.superpowers/sdd/2026-11-28-chase-numbering/task-{1..5}-report.md` + `final-fix-report.md`

---

## 10. 已知遗留

| # | 遗留 | 处置 |
|---|---|---|
| 1 | **旧 `requestId` 字段仍在类型与 DTO 里**（`CHASE-{ts}-{uuid8}`） | **保留**：存量行的批次回落**依赖**它；且它是幂等键/内部追踪的一部分。后续若下线须先做存量回填 |
| 2 | **详情 Descriptions 本批已改**（见 §5.1）：新增「催货单」项、批次改 `requestNo`、供应商改「名称（编码）」 | 已修（Important ①） |
| 3 | **`request_no` 无索引** ⇒ 按批次号检索会全表扫 | 按批次查是已知低频场景；真需要时加普通索引（**不能**加唯一索引 —— 同批多张单共享批次号） |
| 4 | **`chase_no` 取号上限 9999/日、`request_no` 999/秒** | 超限抛业务错（不静默截断）；量大时需扩位 |
| 5 | **编号列的 `pg_catalog` 探列只在创建路径**；读路径直接依赖 ORM 映射 | 有意为之（读路径加探列 = 每次查询多一次系统表查询）；代价就是 §8.1 的**发版顺序硬约束** |
| 6 | **生产业务 Oracle 不可达** ⇒ 催货单真实业务数据在生产跑不通 | 产品/运维决策（见 §8.2） |
| 7 | **`alembic check` 在本仓有既有红项**（与本批无关的既有 baseline） | 逐条比对 baseline 全集确认非本批引入 |
