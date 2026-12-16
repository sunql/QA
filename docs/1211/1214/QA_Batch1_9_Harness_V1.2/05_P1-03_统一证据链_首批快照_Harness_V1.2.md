# P1-03 统一证据链_首批快照｜第一批 Harness 增量任务书 V1.2

QA-System · 2026-12-14 · 派单序号 05/09 · 证据链后端牵头 · 待实际执行

**本批目标**　先交付 J03 可用的逐执行、逐步骤依赖快照和兼容读写。完整文档证据与结论链留待 P1-02 联调。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行 P1-03。本文件可独立使用。读取适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、对应规则及同主题记录。以工作区实际 HEAD 为准，比对[审查点 d4dfb459](https://github.com/sunql/QA/commit/d4dfb4599fb0df78b41da943a93bf358587c2f7c)。禁止覆盖他人改动或重置分支。先列通过、缺口和阻塞清单，再完成本批所有可执行项，包含实现、测试、回退演练和归档。无需等待其他设计附件。

**已有实现处理**　0209 已有 policy_fingerprint、policy_version 与资产依赖。policy_decision_recorder 的 ContextVar 与 chat_context._policySnapshotColumns 目前读取最后一次判定。禁止重复建三列或将整个请求最后一次授权套给所有步骤。

**并行与前置**　T01、T03、T04 为本批主线，T02 提供回归，T06～08 本批只验快照。无需等待完整 P1-02。与 P0-01 冻结资产、P0-07 区分计数和指纹，交 P0-09 消费。

**执行规则**　复用项找到等价实现及适用证据就记录路径并跳过开发。证据不足先跑原测试，覆盖不足只补测试。只有可复现缺口才先写失败用例再最小修复，最后复跑相关旧套件。对后置项仅登记接口、责任人和复跑条件。勿因一个外部依赖不可用而停止其他工作。序号代表派单顺序，不要求逐包串行。

## 2. 代码定位与改动边界

- [backend/app/services/policy_decision_recorder.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/policy_decision_recorder.py)
- [backend/app/services/chat_context.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/chat_context.py)
- [backend/app/services/data_access_guard.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/data_access_guard.py)
- [backend/app/services/history_visibility.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/history_visibility.py)
- [backend/app/tests/integration/test_p103_dependency_contract.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/tests/integration/test_p103_dependency_contract.py)

从仓库根目录定位。如 HEAD 有变化，先确认等价符号与新路径。

```bash
git status --short --branch
git rev-parse HEAD
git log -1 -- backend/app/services/policy_decision_recorder.py
git grep -nE 'recordPolicyDecision|peekPolicyDecision|_policySnapshotColumns|_storeSessionMessages|dependency-v1' -- backend frontend/src .github Harness/changes
git ls-files backend/app/tests frontend | grep -Ei 'p1_03|recordPolicyDecision|peekPolicyDecision|_policySnapshotColumns|_storeSessionMessages|dependency-v1'
```

所有包共用 [CI #602](https://github.com/sunql/QA/actions/runs/49265834633) 的证据索引。总体 success 与[独立差异检查失败](https://github.com/sunql/QA/actions/runs/49265834633/job/151603626245)并存，后者日志读取返回 404。只由 P0-06 追查原因，P0-09 汇总裁决，其他包提供测试节点。业务库仅走原受控只读路径，沿用已有权限、版本、审计与计量逻辑。禁止重复创建公共表、独立授权服务或并行抢占迁移号。

## 3. 可勾选增量任务

### P1-03.T01　冻结最小契约【增量开发】

在已有 snapshot 基础上定义稳定 execution_id、step_id、数据源、资产集合、指纹、版本、完整性与可选文档和语义版本。区分有数据但缺依赖与纯闲聊。

- [ ] **完成判据**　给出单步、两步、旧记录、无数据四个可读样例；随执行传递，不能事后按当前授权伪造原指纹。

### P1-03.T02　复现旧链路【先写失败测试】

同一轮先查 A 再查 B，两步不同资产和行列策略，再并发两个独立请求并交错完成。

- [ ] **完成判据**　证明当前末次判定覆盖风险，记录现状；若已修则锁定回归，不重复编码。

### P1-03.T03　设计存储【增量开发】

优先复用现有步骤快照或可扩展字段，以执行和步骤稳定标识关联消息。核对存储唯一性、重试、失败回滚；只有不可表达才提新迁移。

- [ ] **完成判据**　同一步重放只留一份有效依赖，旧版单步可读，缺失不默认为有权；不得编辑已应用的 0209。

### P1-03.T04　记录事实【增量开发】

在实际授权成功和执行边界捕获依赖，按步骤回传至持久化层，异步子任务显式带回；重试、异常、取消时清理请求状态。

- [ ] **完成判据**　两步各自取到正确资产，不串请求；多源汇总保留完整依赖集合。旧三列保留兼容读取。

### P1-03.T05　定位原文【后续登记】

本批只保留文档版本、片段、语义版本等可空引用及缺失状态。P1-02、PDF、Excel 就绪再做七类证据、页框和锚点。

- [ ] **完成判据**　留出后续任务、生产方及复测条件，不伪造占位证据或宣称已全量定位。

### P1-03.T06　适配交付【联合验证】

将逐步快照读取约定交 P0-09。只撤销 A，B 仍有权，复合事实无法拆分时按完整依赖隔离。

- [ ] **完成判据**　消费方可区分未授权、缺失、可复核与有权状态；不在本包再实现会话交付过滤。

### P1-03.T07　联合验证【本批验收】

验证真实执行、持久化、缩权、旧数据、回放及恢复。覆盖旧记录无指纹、版本计数变化但指纹未变的情况。

- [ ] **完成判据**　交 J03 非空实测结果；全量事实证据覆盖率保留到完整证据联验。

### P1-03.T08　交付交接【交付】

发布字段字典、稳定样本、兼容读取和回退说明，标出后续 claim 与 evidence 的接入位置。

- [ ] **完成判据**　单独报告最小快照是否可交接，T05 与全链路 T04～08 余项仍开放。

## 4. 最小验收矩阵

下表是复验与补测清单。保留原节点，新增 X 项可直接扩展等价测试。状态按本批实测更新。

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| P1-03.C01 | 一条数字加两项规则 | 结论和来源逐一对应 | 后续全链路 |
| P1-03.C02 | 同一证据跨结论复用 | 引用无重复写，删除关联不误删其他证据 | 后续全链路 |
| P1-03.C03 | 文档换版或Excel插行 | 旧证据回原版或明确不可用 | 后续全链路 |
| P1-03.C04 | 流式取消再重试 | 不产生两份有效结论 | 后续全链路 |
| P1-03.C05 | 行权限变窄或字段转为脱敏 | 旧值隔离或经授权重新计算 | 待复验 |
| P1-03.C06 | 撤销文档权限 | 失权摘录、链接和缩略图均不可读 | 后续全链路 |
| P1-03.C07 | 来源缺失或日志含敏感字段 | 不认定为可追溯，敏感信息不进入日志 | 后续全链路 |
| P1-03.X01 | 两步查询只收窄第一步行权限 | 第一步不可继续展示旧值，第二步依赖仍可识别 | 待验证 |
| P1-03.X02 | 取消后复用工作进程再发请求 | 不存在前一执行的快照 | 待验证 |
| P1-03.X03 | 双步骤重试与旧记录混读 | 步骤不重复，旧依赖未知时可安全隔离 | 待验证 |

## 5. 验证命令与证据

先确认应用、测试与 Alembic 实际连接均为独立可销毁的专用 PG，夹具可能清表。隔离对象前缀、向量集合与图测试库，同库串行。无隔离环境仅做静态及不依赖共享环境的单测。不得使用生产数据、真实外发、共享库写入或 SQLite 替代 PG 验收。以下为 Bash 命令，从仓库根目录运行。旧路径若已移动则替换为同一测试的实际位置，新增节点优先放现有合适套件。不得用空集、收集成功或模拟结果替代真实验收。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_p103_dependency_contract.py app/tests/integration/test_p0_09_t01_asset_key_gate.py)
  for suite in "${suites[@]}"; do test -f "$suite"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
```

上列命令只覆盖起始回归。将本批新增场景逐项映射到 pytest 或前端节点，另跑新增测试和实际依赖演练；仓库根目录执行 `git diff --check`。记录命令、退出码、通过/失败/跳过、覆盖率、环境别名与原始证据相对路径。遵循仓库 TDD 和覆盖率要求，不降低原有 80% 门槛。关键用例失败、依赖缺失、越权或不可恢复则阻止对应放行。

**专项交付**　dependency-v1.json、step-map.csv、j03-handoff.md。原 C01～04、C06～07 全链路验收后置，C05 本批执行；不能以局部通过关闭整个 P1-03。

## 6. 回退、归档与交接

**回退**　停新写入并保留兼容读取；旧消费者无法验证多步时隔离相关历史，禁止恢复成只取末步后放行。

沿用同主题 Harness 目录；无对应记录时新建 `Harness/changes/<日期>-p1-03-batch1/`。仅存去敏样本、计数和相对路径，不写凭据或生产正文。

| 文件 | 必须记录 |
|---|---|
| baseline.md | SHA、工作区、原实现位置、复用依据、失败复现 |
| design.md | 唯一改动归属、接口、兼容性、迁移或无需迁移说明 |
| tasks.md | 逐项 T 编号、已复用、仅补测、新增开发、阻塞或后置、证据链接 |
| verification.md | 每个验收编号对应节点、输入与输出、运行结果、未测原因和复跑命令 |
| rollback.md | 恢复前后核对、耗时及遗留风险 |
| summary.md | 本批是否可交接、整包是否可关闭、尚缺的环境或批准、接收方 |

向用户报告实际改动文件、未重写的现有能力、测试结果和未解除阻塞。只做授权范围内的开发与验证，不自行修改远端规则、回填生产、发版、推送或合并。单包通过不能替代 G1、G2 或生产批准。
