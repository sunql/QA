# P0-07 权限撤销与缓存｜第一批 Harness 增量任务书 V1.2

QA-System · 2026-12-14 · 派单序号 04/09 · 平台后端牵头 · 待实际执行

**本批目标**　验证跨进程撤权、缓存竞争、敏感交付和无缓存恢复。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行 P0-07。本文件可独立使用。读取适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、对应规则及同主题记录。以工作区实际 HEAD 为准，比对[审查点 d4dfb459](https://github.com/sunql/QA/commit/d4dfb4599fb0df78b41da943a93bf358587c2f7c)。禁止覆盖他人改动或重置分支。先列通过、缺口和阻塞清单，再完成本批所有可执行项，包含实现、测试、回退演练和归档。无需等待其他设计附件。

**已有实现处理**　当前 DEFAULT_CACHE_TTL_SECONDS 为 2 秒，已有 PermissionCacheMonitor、bumpPolicyVersion、notifyPolicyVersion 和 readVersion。旧任务书的 60 秒描述已过时。禁止重建监听器或仅靠改 TTL 交付。

**并行与前置**　可先建双进程测量；真实授权等 P0-01 主体与决策契约。向 P0-08、09 和 ONT-01 提供复核能力。

**执行规则**　复用项找到等价实现及适用证据就记录路径并跳过开发。证据不足先跑原测试，覆盖不足只补测试。只有可复现缺口才先写失败用例再最小修复，最后复跑相关旧套件。对后置项仅登记接口、责任人和复跑条件。勿因一个外部依赖不可用而停止其他工作。序号代表派单顺序，不要求逐包串行。

## 2. 代码定位与改动边界

- [backend/app/services/data_permission_service.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/data_permission_service.py)
- [backend/app/services/policy_version_service.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/policy_version_service.py)
- [backend/app/services/permission_cache_monitor.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/permission_cache_monitor.py)
- [backend/app/services/pending_delivery_query.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/pending_delivery_query.py)

从仓库根目录定位。如 HEAD 有变化，先确认等价符号与新路径。

```bash
git status --short --branch
git rev-parse HEAD
git log -1 -- backend/app/services/data_permission_service.py
git grep -nE 'PermissionCacheMonitor|notifyPolicyVersion|readVersion|_PENDING_RESULT_CACHE|registerCacheInvalidator' -- backend frontend/src .github Harness/changes
git ls-files backend/app/tests frontend | grep -Ei 'p0_07|PermissionCacheMonitor|notifyPolicyVersion|readVersion|_PENDING_RESULT_CACHE|registerCacheInvalidator'
```

所有包共用 [CI #602](https://github.com/sunql/QA/actions/runs/49265834633) 的证据索引。总体 success 与[独立差异检查失败](https://github.com/sunql/QA/actions/runs/49265834633/job/151603626245)并存，后者日志读取返回 404。只由 P0-06 追查原因，P0-09 汇总裁决，其他包提供测试节点。业务库仅走原受控只读路径，沿用已有权限、版本、审计与计量逻辑。禁止重复创建公共表、独立授权服务或并行抢占迁移号。

## 3. 可勾选增量任务

### P0-07.T01　复现跨进程旧值（R1）【补证】

启动两个独立应用进程共用专用 PG，A 变更授权，B 预热授权和采购结果缓存，父进程记录时间。

- [ ] **完成判据**　证明不同 PID 与同一权威库，首读有权且预热命中。

### P0-07.T02　确定版本粒度（R1）【复用】

核实主体与数据源版本键、策略指纹与缓存范围；查所有缓存失效注册和退出清理。

- [ ] **完成判据**　列清决策缓存、结果缓存、会话引用各自失效条件，不能拿单调版本代替策略指纹。

### P0-07.T03　事务更新与通知（R2）【复用】

验证变更与版本递增事务一致，分别提交和回滚；监听重复或旧通知。

- [ ] **完成判据**　回滚不改变有效版本；提交后最终一致；乱序消息不降版本。

### P0-07.T04　处理断线和缓存竞争（R2）【按失败补修】

切断监听、模拟通知丢失和陈旧查询迟到，在重连时核实权威版本，再允许命中缓存。

- [ ] **完成判据**　旧结果无法覆盖新拒绝；无从验证的缓存不可作为授权来源。

### P0-07.T05　敏感操作复核（R2）【补证】

分别在执行前、生成期间、交付前撤权，提供服务端权威复核调用例。会话 PDF 的接入交 P0-09。

- [ ] **完成判据**　新敏感请求不享受 5 秒宽限，失权拒绝，权威库不可用时受控失败。

### P0-07.T06　量化传播延迟（R3）【测量】

以 A 收到提交成功回执为起点，父进程单调时钟每 100ms 观测 B。正常、丢通知、重连各计划 30 次，报告样本数、最大、P95 和超时。

- [ ] **完成判据**　普通传播每次不超过 5000ms；错误拒绝不算成功传播，缺样本标待复验。

### P0-07.T07　联合长任务验证（R3）【联合验证】

在长查询、流式后续帧、调度、导出及目录切换身份间撤权，记录交付时刻与版本。

- [ ] **完成判据**　撤权后后续敏感交付被阻断，恢复后按当前策略重算，不能重用历史允许。

### P0-07.T08　验证无缓存回退（R4）【交付】

停用可疑缓存，回归权威直读，再恢复监听并触发同步。

- [ ] **完成判据**　直读与同步后结果一致；按入口交付实测时间线和故障样本。

## 4. 最小验收矩阵

下表是复验与补测清单。保留原节点，新增 X 项可直接扩展等价测试。状态按本批实测更新。

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| P0-07.C01 | A事务回滚 | 版本不变，B仍按原有效权限服务 | 待复验 |
| P0-07.C02 | A提交、B正常监听 | 普通缓存5秒内失效 | 待复验 |
| P0-07.C03 | B丢通知 | 权威核对仍满足时限 | 待复验 |
| P0-07.C04 | B收到旧序号 | 不回退且不覆盖新值 | 待复验 |
| P0-07.C05 | 权威库不可用 | 敏感请求拒绝 | 待复验 |
| P0-07.C06 | 已生成未领取的导出 | 撤权后下载失败 | 待复验 |
| P0-07.X01 | 授权读取中途撤权后旧响应晚到 | 不能写回可用的旧许可 | 待验证 |
| P0-07.X02 | 同日采购筛选不变但身份改变 | 无跨用户缓存复用 | 待验证 |

## 5. 验证命令与证据

先确认应用、测试与 Alembic 实际连接均为独立可销毁的专用 PG，夹具可能清表。隔离对象前缀、向量集合与图测试库，同库串行。无隔离环境仅做静态及不依赖共享环境的单测。不得使用生产数据、真实外发、共享库写入或 SQLite 替代 PG 验收。以下为 Bash 命令，从仓库根目录运行。旧路径若已移动则替换为同一测试的实际位置，新增节点优先放现有合适套件。不得用空集、收集成功或模拟结果替代真实验收。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_table_acl_end_to_end.py app/tests/integration/test_p0_08_c05.py)
  for suite in "${suites[@]}"; do test -f "$suite"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
```

上列命令只覆盖起始回归。将本批新增场景逐项映射到 pytest 或前端节点，另跑新增测试和实际依赖演练；仓库根目录执行 `git diff --check`。记录命令、退出码、通过/失败/跳过、覆盖率、环境别名与原始证据相对路径。遵循仓库 TDD 和覆盖率要求，不降低原有 80% 门槛。关键用例失败、依赖缺失、越权或不可恢复则阻止对应放行。

**专项交付**　propagation.csv、cache-scope.md、delivery-timeline.md。交 P0-09 一份可复用的撤权屏障夹具，不重复实现会话导出。

## 6. 回退、归档与交接

**回退**　停用异常缓存并走权威复核；权威不可用则拒绝敏感操作，不恢复 60 秒窗口。

沿用同主题 Harness 目录；无对应记录时新建 `Harness/changes/<日期>-p0-07-batch1/`。仅存去敏样本、计数和相对路径，不写凭据或生产正文。

| 文件 | 必须记录 |
|---|---|
| baseline.md | SHA、工作区、原实现位置、复用依据、失败复现 |
| design.md | 唯一改动归属、接口、兼容性、迁移或无需迁移说明 |
| tasks.md | 逐项 T 编号、已复用、仅补测、新增开发、阻塞或后置、证据链接 |
| verification.md | 每个验收编号对应节点、输入与输出、运行结果、未测原因和复跑命令 |
| rollback.md | 恢复前后核对、耗时及遗留风险 |
| summary.md | 本批是否可交接、整包是否可关闭、尚缺的环境或批准、接收方 |

向用户报告实际改动文件、未重写的现有能力、测试结果和未解除阻塞。只做授权范围内的开发与验证，不自行修改远端规则、回填生产、发版、推送或合并。单包通过不能替代 G1、G2 或生产批准。
