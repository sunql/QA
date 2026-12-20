# ONT-04 · Design（契约 / 配置 / 迁移决定）

## 1. 设计取舍（候选方案对比）

### 1.1 实例查询放在哪一层？

| 候选 | 优点 | 缺点 | 判定 |
|---|---|---|---|
| A. 改 `pending_delivery_query` 为强制组织/状态 | 唯一 SQL 构形 | 改变既有工具语义/既有测试与生产绑定（缺新属性会全挂） | ❌ |
| B. 新增受控构形层 `object_instance_query.py`，复用共享常量/片段 | 既有工具零回归；新口径强校验绑定能力；可独立演示 | 两处构形需靠共享常量与测试保持一致 | ✅ |
| C. 直接从 C4 取数 | 唯一权威 | **C4 未交付** ⇒ 无法执行 | 阻塞（契约预留） |

**采纳 B**：共享 `OPEN_QTY_SANITY_MAX`、`dateWindowPredicate`、`receiptAggregate`
（加性 `groupColumns`）；`SqlDialect` 增加 `postgresql` 分支（Oracle/MySQL 输出逐字不变）。

### 1.2 缺组织键/状态键时怎么办？

- 候选 A：回落全量（不可接受，串单/误算）；
- 候选 B：前端去重（禁止，任务书明确）；
- **采纳 C**：服务端拒绝（`UNAVAILABLE` + reason，不返回任何行/合计），登记给上游修复。
- 关闭行字面量 `CLOSED/CLOSE/CANCELLED/CANCELED/已关闭`（大写归一）；异常阈值沿用 `1e6`。

### 1.3 缓存隔离

- 进程内 TTL=60s（跨天自然过期）；key 含：**身份（scope user/roles/orgs） + 过滤范围 +
  权限版本（`policy_version_service.readVersion`） + 语义版本占位（`UNSET`） + 知识版本占位 +
  绑定签名 + today + 分页 + metricCode**；
- 权限版本读不到 ⇒ 不读不写缓存（执行守卫仍逐次判权）；
- `clearObjectInstanceCache()` 供回退/身份切换；前端身份变化立即清空状态并重拉。

### 1.4 工作台页签与开关

- 新增独立开关 **`ENABLE_OBJECT_KNOWLEDGE`（默认 `false`）**；关闭时整组
  `/api/v1/object-knowledge` 不注册（404），工作台回落到原页面（C12）。
- 页签注册复用 ONT-03 `objectWorkbenchSections.tsx`（追加 `objectKnowledge`，
  探测 `getObjectKnowledge(code)`，404/失败 ⇒ 不出现）。

## 2. 接口契约（`/api/v1/object-knowledge/workbench/{code}`）

| 方法/路径 | 用途 | 权限 / 状态 |
|---|---|---|
| `GET /instances` | 实例列表（过滤/稳定分页/行键/恢复位置/汇总/异常行） | 对象头表资产授权，fail-closed；403 不返回总数/金额；状态 `READY/EMPTY/NO_BINDING/UNAVAILABLE` |
| `GET /metrics/{metricCode}` | 指标解释 | 指标定义取自 `kpi_catalog`（挂接该对象）；C4 未交付时 `c4.available=false`、`semanticVersion=null`；legacy 汇总 |
| `GET /knowledge` | 制度依据 / 候选 / 仍可核实事实 | P1-05 授权生效关联；候选不参与正式判断；失败降级 `UNAVAILABLE` 保留事实 |
| `GET /evidence/{evidenceId}` | 按版本定位证据 | 每次重验文档密级 + `ai_context_enabled` + 版本归属；会话证据先归属/数据权限复核；不返回 `originalPointer`/SQL/凭据 |

**实例 DTO 关键字段**：`rowKey="{org}:{poNo}:{poLine}"`、`isOverdue`、`dateMissing`、
`supplierHref`、`summary{open/normalOpen/overdue/missingDate/excludedRows}`、
`excludedRows[]`（单列）、`resume{offset,limit,nextOffset,total}`、`filters`。

**指标 DTO 关键字段**：`metric{grain,unit,formula,...}`、`c4{available,provider,reason,requiredContract}`、
`semanticVersion=null`、`source=LEGACY_PENDING_DELIVERY_QUERY`、`summary`、`excludedRows`、
`drilldownPath`、`time`、`warnings`。

**知识 DTO**：`basisState∈{VERIFIED,EXPIRED,NOT_YET_EFFECTIVE,CONFLICT,MISSING_BASIS,UNAVAILABLE}`；
`formal[]`（`policyVersion`、`versionLabel`、`appliesTo`、`basisStatus`、`evidencePath`）；
`candidates[]`（`reviewHref`、`blocksFormal`）；`verifiableFacts[]`。

**证据 DTO**：`status∈{resolved,no_version,unknown_version}` + `reason` + 白名单 locator
（`pdf` page/bbox/coordSystem、`excel` sheet/cellRange、`image`/`excelImage` hash/angle/anchor）；
`sourcePath/previewPath` 为站内相对路径（逐次鉴权），**不含**存储地址/原文摘录。

## 3. 数据模型 / 迁移决定

- **无迁移**（不改 schema）：本包不新增表/列；`document_entity_relation` 有效期列缺口仍归
  D02/D03（P1-05 草案）；`pending_delivery_query` 绑定缺口归采购查询服务/P1-04。
- `procurement_source_binding` 合同要求新增「组织键 + 状态键」属性（生产绑定未含 ⇒
  新面板 `UNAVAILABLE`，安全失败关闭；不改既有表结构）。
- `SqlDialect` 增 PostgreSQL 分支（用于测试替身与未来 PG 源）；默认 Oracle/MySQL 输出不变。
- `receiptAggregate` 增 `groupColumns` 默认空 ⇒ 既有调用输出逐字节一致。

## 4. C4 / C5 契约与真实阻塞

- 详细字段映射见 `deliverables/C4-C5-map.md`。
- C4 未交付（P1-04）⇒ T04 只做契约 + legacy；T07 联合验收真实阻塞；
- C5 复用 A03/P1-05；关系有效期 schema 缺口未关闭；
- 共享契约维护方：C4=P1-04，C5=A03/P1-05；本包不建第二份权威表。

## 5. 前端交互（渐进加载 + 可访问性）

- `ObjectKnowledgePanel` 渐进：实例列表 → 指标解释 → 制度依据 → 证据定位；
- 行详情通过按钮（键盘可达）；筛选/翻页/重置；状态分列（无绑定/空/不可用/无权）；
- 切换对象或身份清空筛选/选中与旧数据；请求序号丢弃迟到响应；
- 中英双语文案同键集（`i18n` 测试守卫）；窄屏 `Space wrap` + `Table scroll x`；
- 供应商跳转 `/procurement/pending-delivery?supplierKeys=<code>`（原页面支持该入口参数）。
