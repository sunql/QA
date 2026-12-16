# P0-01 统一数据权限｜第一批 Harness 增量任务书 V1.2

QA-System · 2026-12-14 · 派单序号 03/09 · 安全后端牵头 · 待实际执行

**本批目标**　验证查询权限从主体、数据源到完整资产键的一致性，补齐调度、行列、聚合及目录可见范围。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行 P0-01。本文件可独立使用。读取适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、对应规则及同主题记录。以工作区实际 HEAD 为准，比对[审查点 d4dfb459](https://github.com/sunql/QA/commit/d4dfb4599fb0df78b41da943a93bf358587c2f7c)。禁止覆盖他人改动或重置分支。先列通过、缺口和阻塞清单，再完成本批所有可执行项，包含实现、测试、回退演练和归档。无需等待其他设计附件。

**已有实现处理**　已有 TableRef、extractReferencedRefs、assertTablesAllowed 的 asset 与 legacy 路径、EffectiveTableAccess 及同名表门禁测试。复用完整资产键，不重新实现解析器。

**并行与前置**　授权矩阵立即做；真实联调等 P0-06 提供可复跑基线。先发主体和范围样例给 P0-07、P1-03、ONT-01，无需等待三轮 CI。

**执行规则**　复用项找到等价实现及适用证据就记录路径并跳过开发。证据不足先跑原测试，覆盖不足只补测试。只有可复现缺口才先写失败用例再最小修复，最后复跑相关旧套件。对后置项仅登记接口、责任人和复跑条件。勿因一个外部依赖不可用而停止其他工作。序号代表派单顺序，不要求逐包串行。

## 2. 代码定位与改动边界

- [backend/app/services/data_table_keys.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/data_table_keys.py)
- [backend/app/services/data_access_guard.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/data_access_guard.py)
- [backend/app/services/data_permission_service.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/data_permission_service.py)
- [backend/app/services/policy_decision_recorder.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/policy_decision_recorder.py)

从仓库根目录定位。如 HEAD 有变化，先确认等价符号与新路径。

```bash
git status --short --branch
git rev-parse HEAD
git log -1 -- backend/app/services/data_table_keys.py
git grep -nE 'extractReferencedRefs|assertTablesAllowed|_assertAssetMode|_assertLegacyMode|agent_schedule' -- backend frontend/src .github Harness/changes
git ls-files backend/app/tests frontend | grep -Ei 'p0_01|extractReferencedRefs|assertTablesAllowed|_assertAssetMode|_assertLegacyMode|agent_schedule'
```

所有包共用 [CI #602](https://github.com/sunql/QA/actions/runs/49265834633) 的证据索引。总体 success 与[独立差异检查失败](https://github.com/sunql/QA/actions/runs/49265834633/job/151603626245)并存，后者日志读取返回 404。只由 P0-06 追查原因，P0-09 汇总裁决，其他包提供测试节点。业务库仅走原受控只读路径，沿用已有权限、版本、审计与计量逻辑。禁止重复创建公共表、独立授权服务或并行抢占迁移号。

## 3. 可勾选增量任务

### P0-01.T01　建立授权矩阵（R1）【核对】

追踪问数、指标、固定查询、Agent 工具、调度、导出、目录，记录主体解析、计划源、执行源、表引用与交付复核。

- [ ] **完成判据**　access.csv 每个入口一正一负，标执行前和交付前的负责函数。

### P0-01.T02　核对存量调度（R1）【补证】

在隔离库按启用状态统计调度身份有效、缺失、停用和来源冲突；重放新建、编辑、执行。

- [ ] **完成判据**　身份缺失不得回退管理员，业务查询 0 次且有告警；仅给出补录预演，生产数未知单列。

### P0-01.T03　冻结权限契约（R2）【核对】

冻结主体、数据源、完整资产集合、行范围、列策略、策略指纹和拒绝原因。明确目录对象授权到资产的映射，含未绑类的维护权限。

- [ ] **完成判据**　计划源与执行源缺失或不同即拒绝；给 ONT-01 全权、两对象、无权三份夹具。附属域不自动授权。

### P0-01.T04　迁移资产键（R2）【复用】

比对旧裸名与完整键决策，优先复跑同名 owner 用例。仅剩余歧义进入影子核对，不重复迁移。

- [ ] **完成判据**　同名异域不能误放；未映射或歧义不扩大授权，登记兼容期和旧记录处置。

### P0-01.T05　接入执行服务（R2）【按失败补修】

用合法 CTE、嵌套查询、同名真实表、无效语法及未解析视图验证三个方言，缺口统一修在现有执行守卫。

- [ ] **完成判据**　拒绝时业务查询调用 0；所有引用都需授权，保留固定查询原过滤。

### P0-01.T06　落实行列与脱敏（R2）【补证】

两采购员同供应商不同订单，分别查明细、总数、金额、分组和禁用列聚合。核对策略在聚合前生效。

- [ ] **完成判据**　只汇总本人可见行，禁用列聚合按策略拒绝；交 P1-03 和 P0-09 同一真值。

### P0-01.T07　跨入口回放（R3）【联合验证】

对相同身份跨入口回放，注入权威库故障和执行源变化。

- [ ] **完成判据**　越权样本全部拒绝，异常无原始 SQL 结果或敏感日志；P0-09 使用同一 J01 样本。

### P0-01.T08　灰度与恢复（R4）【交付】

核对灰度配置与回退，输出不带敏感值的差异清单、身份核查和策略例。

- [ ] **完成判据**　启用任务缺身份数有可信的零值证据才可建议生产开放；未知不得写零。

## 4. 最小验收矩阵

下表是复验与补测清单。保留原节点，新增 X 项可直接扩展等价测试。状态按本批实测更新。

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| P0-01.C01 | 仅授权 PURCHASE.ORDER_DETAIL | FINANCE 同名表拒绝 | 待复验 |
| P0-01.C02 | 计划源A、执行源B | 不触发数据库调用 | 待复验 |
| P0-01.C03 | 同一供应商两名采购员 | 仅汇总本人可见订单 | 待复验 |
| P0-01.C04 | 授权表再关联未授权表 | 拒绝整条查询 | 待复验 |
| P0-01.C05 | 缺失调度身份 | 不执行且产生告警 | 待复验 |
| P0-01.C06 | 权威元数据不可用 | 受控失败，无数据 | 待复验 |
| P0-01.X01 | 授权保留但金额列被禁用 | 不可通过聚合返回旧金额 | 待验证 |
| P0-01.X02 | 未绑类对象与附属域 | 可维护与可查询分开判定，不能借附属域扩权 | 待验证 |

## 5. 验证命令与证据

先确认应用、测试与 Alembic 实际连接均为独立可销毁的专用 PG，夹具可能清表。隔离对象前缀、向量集合与图测试库，同库串行。无隔离环境仅做静态及不依赖共享环境的单测。不得使用生产数据、真实外发、共享库写入或 SQLite 替代 PG 验收。以下为 Bash 命令，从仓库根目录运行。旧路径若已移动则替换为同一测试的实际位置，新增节点优先放现有合适套件。不得用空集、收集成功或模拟结果替代真实验收。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_table_acl_end_to_end.py app/tests/integration/test_agent_scheduler_identity.py app/tests/integration/test_p0_09_t01_asset_key_gate.py)
  for suite in "${suites[@]}"; do test -f "$suite"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
```

上列命令只覆盖起始回归。将本批新增场景逐项映射到 pytest 或前端节点，另跑新增测试和实际依赖演练；仓库根目录执行 `git diff --check`。记录命令、退出码、通过/失败/跳过、覆盖率、环境别名与原始证据相对路径。遵循仓库 TDD 和覆盖率要求，不降低原有 80% 门槛。关键用例失败、依赖缺失、越权或不可恢复则阻止对应放行。

**专项交付**　access.csv、asset-diff.csv、scheduler-check.md、scope-fixtures.json。P0-01 负责决策，P0-07 负责失效，P1-03 只记录，ONT-01 仅消费。

## 6. 回退、归档与交接

**回退**　关闭新增适配入口，恢复上一个严格策略版本。歧义资产继续隔离，禁止回退裸表名通配授权。

沿用同主题 Harness 目录；无对应记录时新建 `Harness/changes/<日期>-p0-01-batch1/`。仅存去敏样本、计数和相对路径，不写凭据或生产正文。

| 文件 | 必须记录 |
|---|---|
| baseline.md | SHA、工作区、原实现位置、复用依据、失败复现 |
| design.md | 唯一改动归属、接口、兼容性、迁移或无需迁移说明 |
| tasks.md | 逐项 T 编号、已复用、仅补测、新增开发、阻塞或后置、证据链接 |
| verification.md | 每个验收编号对应节点、输入与输出、运行结果、未测原因和复跑命令 |
| rollback.md | 恢复前后核对、耗时及遗留风险 |
| summary.md | 本批是否可交接、整包是否可关闭、尚缺的环境或批准、接收方 |

向用户报告实际改动文件、未重写的现有能力、测试结果和未解除阻塞。只做授权范围内的开发与验证，不自行修改远端规则、回填生产、发版、推送或合并。单包通过不能替代 G1、G2 或生产批准。
