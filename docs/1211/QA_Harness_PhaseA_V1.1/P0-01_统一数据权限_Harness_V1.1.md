# P0-01 统一数据权限｜开发 Agent 独立任务书 V1.1

QA-System · 阶段 A · 2026-12-12 · 安全后端牵头 · 6–10 人日 · 状态为待执行

## 1. 直接交给 Agent 的指令

> 在 sunql/QA 检出目录执行本文件。先读取适用的 AGENTS.md 和 Harness 约定，记录当前提交及工作区已有改动。核对第2节，按 T01 起逐项完成实现、回归和归档。只处理本包涉及的最小改动，保留无关修改。能复用的实现先验证，证据充分就关闭该项。不要停在分析或计划。最终按第6节报告实际结果和未解除阻塞。无需其他设计附件。

**联调依赖**　P0-06 提供联调基线。可提前完成 R1。与 P0-07 共用策略版本及缓存接口。

**基线判断**　已有按源表级 ACL、授权合并、CTE 识别和部分执行守卫。当前裸名归一存在歧义，作用域比对依赖调用方传入实际数据源。本包负责统一决策与落地，版本传播交给 P0-07。

计划依据为 V1.1 总体设计、P0 详细设计和 WBS。评估基线为 [05042c6](https://github.com/sunql/QA/commit/05042c6d800ff046c85a8766e2c7e9b4fdf5bbfb)。开发以实际 HEAD 为准。发生变更时先更新差异清单，禁止重置分支或还原用户修改。

## 2. 定位与安全预检

- `backend/app/services/data_table_keys.py`
- `backend/app/services/data_access_guard.py`
- `backend/app/services/data_permission_service.py`
- `backend/app/tests/integration/test_table_acl_end_to_end.py`
- `backend/app/tests/integration/test_agent_scheduler_identity.py`
- `Harness/changes/2026-12-09-data-table-permission/summary.md`

从仓库根目录只读定位。若路径已迁移，按符号查调用者和测试，登记实际文件及行号。

```bash
git rev-parse HEAD
git status --short
git grep -nE 'assertTablesAllowed|normalizeTableName|RequestScope|resolveEffective|agent_schedule' -- backend/app .github
```

使用独立工作目录和脱敏夹具。测试库可能被清空，须核对 DATABASE_URL、TEST_DATABASE_URL、Alembic 实际连接均指向本包专用且可销毁的 PG 实例。不得与其他任务共享可写库、向量集合或对象前缀。同库串行运行。不得记录凭据、正文或完整连接串。没有隔离环境时只做静态核查、实现与可安全执行的测试，依赖真实环境的验收标为阻塞。

## 3. 有序工作清单

原 WBS 的 .01 对应 R1，.02、.03.xx 对应 R2，.04 对应 R3，.05 对应 R4。每项以本包编号加 T 序号追踪。R2 首次改动前记录接口、数据变更、兼容与恢复方案；如有迁移先核对其他分支迁移头，避免占用相同版本。

### P0-01.T01　建立授权矩阵（R1）

枚举 Chat、流式、KPI、采购固定查询、导出、Agent、调度、MCP、知识检索与数据质量全量入口。逐条登记身份、角色、组织、请求源、计划源、执行源及实际守卫，标记无 datasourceId 的全量路径。

- [ ] **完成判据**　access.csv 每条入口至少一个允许和拒绝用例，记录 SQL 前及结果交付前两个检查点。

### P0-01.T02　核对存量调度（R1）

只读盘点0202后启用任务的执行身份、有效用户及数据源。组织编码不能当用户名，缺少映射由责任人确认。实现缺身份时暂停执行并告警，记录原因，避免静默跳过。

- [ ] **完成判据**　沙箱验证有效、空值、失效用户和新建任务。提交核对脚本及补录预演；真实环境未核对时不得宣称启用任务缺身份为0。

### P0-01.T03　冻结权限契约（R2）

扩展现有 RequestScope，服务端填充用户、应用、组织、数据源、trace 和策略版本。有效权限沿用已批准的主体合并规则，并与应用范围、请求范围取交集。统一返回允许、行谓词、允许列、脱敏、原因及版本。

- [ ] **完成判据**　计划与执行源缺失或不同即拒绝受控请求；元数据不可用返回受控错误。普通请求不得回退到管理员主体。

### P0-01.T04　迁移资产键（R2）

引入数据源、数据库、Schema或Owner、对象类型、名称的结构化键，保留引号和方言大小写；同步授权写入、索引、召回、漂移及执行判断。旧裸名仅唯一匹配时转换，零匹配或多匹配进入待认领。

- [ ] **完成判据**　先预演后影子对照；新旧差异逐项解释。歧义不扩权，未映射受限对象拒绝。不要在迁移后重新按裸名兜底。

### P0-01.T05　接入执行服务（R2）

复用 sqlglot 与 CTE 作用域判断，递归核对真实表、视图、JOIN、子查询、UNION各分支。限定只读单语句，绑定参数；解析失败、未知引用及无法可靠施加策略时拒绝。

- [ ] **完成判据**　分别验证合法CTE、同名真实表、跨源、无效语法、未解析视图和三种方言的引用，拒绝时底层查询调用0次。

### P0-01.T06　落实行列与脱敏（R2）

先梳理现有采购员过滤条件，用同一数据集对照迁移。按源关系在聚合前施加行限制；校验投影、排序、过滤、分组和派生字段，星号仅按授权列展开。输出及导出统一脱敏，知识上下文不得带入禁用字段。

- [ ] **完成判据**　用两个采购员同供应商不同订单验证金额与总行数；禁用列参与聚合按策略拒绝，原固定查询过滤不得丢失。

### P0-01.T07　跨入口回放（R3）

用户、角色、组织授权分别测试，再测组合。比较 Chat、导出、Agent、MCP 与定时任务在相同主体和版本下的结果及拒绝码；对已关闭表级开关的数据源验证原有可见范围。

- [ ] **完成判据**　矩阵覆盖正常、无权、策略服务不可用和执行源改变，越权拦截100%，无业务数据进入日志或响应。

### P0-01.T08　灰度与恢复（R4）

在测试源先跑影子差异，再启用一个测试数据源，确认其他源无变化。恢复上一严格策略快照；旧规则无法表达新限制时暂停对应入口。

- [ ] **完成判据**　交付资产映射、策略决策样例、身份核对单、迁移回退和权限矩阵。启用任务未确认身份数必须为0才能放行。

## 4. 测试执行入口

以下为基线命令，使用 Bash 从仓库根目录进入 backend。完成隔离核对后逐条运行，失败先留证并定位。首次运行记录基线，改动后在同一配置复跑。不可仅凭收集成功判定通过。

```bash
cd backend
uv sync --frozen --extra dev
uv run pytest --collect-only -q app/tests/integration/test_table_acl_end_to_end.py app/tests/integration/test_agent_scheduler_identity.py
uv run pytest -q -p no:randomly app/tests/integration/test_table_acl_end_to_end.py app/tests/integration/test_agent_scheduler_identity.py
git grep -nE 'normalizeGrantSet|buildSchemaTableIndex|extractReferencedTables|_dispatchSingleTool' -- app
uv run pytest app/tests/integration/test_l0_entry_guards.py -q
```

建议将新增回归放入 `backend/app/tests/integration/test_p0_01_acceptance.py`，如已有等价测试则扩展原文件。创建后从 backend 运行以下命令，复用旧文件时换成实际路径。需纳入核心集合的变更按仓库复核流程单列，不能仅依靠本地通过。

```bash
uv run pytest -vv -p no:randomly app/tests/integration/test_p0_01_acceptance.py
git diff --check
```

## 5. 必测场景与停止条件

| 编号 | 输入与预期 | 实测状态 |
|---|---|---|
| P0-01.C01 | 仅授权 PURCHASE.ORDER_DETAIL → FINANCE 同名表拒绝 | 未执行 |
| P0-01.C02 | 计划源A、执行源B → 不触发数据库调用 | 未执行 |
| P0-01.C03 | 同一供应商两名采购员 → 仅汇总本人可见订单 | 未执行 |
| P0-01.C04 | 授权表再关联未授权表 → 拒绝整条查询 | 未执行 |
| P0-01.C05 | 缺失调度身份 → 不执行且产生告警 | 未执行 |
| P0-01.C06 | 权威元数据不可用 → 受控失败，无数据 | 未执行 |

所有 T 项判据和场景均需留证。涉及越权、数据丢失、迁移不可逆、现有保护被放宽或关键测试未执行时，停止对应放行，继续其他独立任务。仅在隔离环境演练。生产回填、修改远端分支规则、推送、合并及发版不属于本包执行范围。不能取得外部结果时列明待核验项。不得将未运行、跳过或模拟结果当作真实通过。

## 6. 归档与交接模板

优先续写同主题 Harness 变更目录，否则使用 `Harness/changes/<实际日期>-p001-phase-a/`。遵循仓库命名约定。每次恢复任务先读取 tasks.md，核验上次 SHA 和未完成项。

| 文件 | 最少内容 |
|---|---|
| baseline.md | 基线与当前 SHA、环境别名、实际路径、旧行为、可复用范围 |
| design.md | 接口及调用者、数据变更、兼容、上线顺序、影响边界 |
| tasks.md | T 编号、状态、实际改动、证据路径、下一步 |
| verification.md | C 编号、用例节点、命令、实际结果、退出码、通过失败及跳过数 |
| rollback.md | 触发条件、恢复前提、操作顺序、恢复后复验和残留 |
| summary.md | 变更清单、负责人、未决事项、依赖交接及是否建议放行 |

```text
工作包  P0-01
基线 SHA / 实测 SHA / 工作区差异
已复用 / 已修改 / 已验证 / 受阻的 T 编号
实测命令与 C 编号结果
数据迁移和回退演练结论
证据相对路径
跨包影响及待复核人
结论  待复核 / 阻塞 / 已验收（附评审记录）
```

开发 Agent 完成自测后交测试负责人复核。权限和历史数据变动须经安全复核，数据库变更须经迁移复核。G1 由四包证据汇总判定，单包通过不代表阶段已放行。
