# P0-02 知识版本与索引一致性｜第一批 Harness 增量任务书 V1.2

QA-System · 2026-12-14 · 派单序号 07/09 · 知识后端牵头 · 待实际执行

**本批目标**　验证真实向量可见性、版本化归属、并发切换、恢复和回退，交付解析及检索可复用的发布夹具。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行 P0-02。本文件可独立使用。读取适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、对应规则及同主题记录。以工作区实际 HEAD 为准，比对[审查点 d4dfb459](https://github.com/sunql/QA/commit/d4dfb4599fb0df78b41da943a93bf358587c2f7c)。禁止覆盖他人改动或重置分支。先列通过、缺口和阻塞清单，再完成本批所有可执行项，包含实现、测试、回退演练和归档。无需等待其他设计附件。

**已有实现处理**　原 T01 状态图和 T02 双版本夹具有据；已有 expectedChunkIdsOfRun、_chunkSetMatches、超时复查、部分禁用过滤和回退。现有测试含替身，不能单凭集合对账证明真实 Milvus 检索正确。

**并行与前置**　P0-06 提供隔离环境即可并行。向 P0-03、04、P1-02 提前交有效版本接口，联合放行另核 P0-09。

**执行规则**　复用项找到等价实现及适用证据就记录路径并跳过开发。证据不足先跑原测试，覆盖不足只补测试。只有可复现缺口才先写失败用例再最小修复，最后复跑相关旧套件。对后置项仅登记接口、责任人和复跑条件。勿因一个外部依赖不可用而停止其他工作。序号代表派单顺序，不要求逐包串行。

## 2. 代码定位与改动边界

- [backend/app/services/document_index_publish_service.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/document_index_publish_service.py)
- [backend/app/tests/integration/test_p0_02_acceptance.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/tests/integration/test_p0_02_acceptance.py)
- [backend/app/services/knowledge/document_search.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/knowledge/document_search.py)

从仓库根目录定位。如 HEAD 有变化，先确认等价符号与新路径。

```bash
git status --short --branch
git rev-parse HEAD
git log -1 -- backend/app/services/document_index_publish_service.py
git grep -nE 'verifyAndPublishIndexRun|_reconcileForPublish|_promoteAndSwitchPointer|rollbackToVerifiedRun|sweepStaleIndexRuns' -- backend frontend/src .github Harness/changes
git ls-files backend/app/tests frontend | grep -Ei 'p0_02|verifyAndPublishIndexRun|_reconcileForPublish|_promoteAndSwitchPointer|rollbackToVerifiedRun|sweepStaleIndexRuns'
```

所有包共用 [CI #602](https://github.com/sunql/QA/actions/runs/49265834633) 的证据索引。总体 success 与[独立差异检查失败](https://github.com/sunql/QA/actions/runs/49265834633/job/151603626245)并存，后者日志读取返回 404。只由 P0-06 追查原因，P0-09 汇总裁决，其他包提供测试节点。业务库仅走原受控只读路径，沿用已有权限、版本、审计与计量逻辑。禁止重复创建公共表、独立授权服务或并行抢占迁移号。

## 3. 可勾选增量任务

### P0-02.T01　盘点真实状态机【复用】

查原状态图和写入者，仅标注 HEAD 新增或变化的转换、指针和事务边界。

- [ ] **完成判据**　已有状态图可定位且无漂移时直接引用，不重画。

### P0-02.T02　构建基线【复用】

复跑双版本、重复运行及唯一标记样本，区分假存储和真实服务。

- [ ] **完成判据**　沿用原夹具 ID，记录旧版、候选、失败、已退役断言及真实依赖清单。

### P0-02.T03　隔离候选【补证】

在专用 Milvus 集合写半批后中断，重放相同请求及换维度请求，核查主键、模型和运行隔离。

- [ ] **完成判据**　旧版有命中，候选正式命中 0；重试无重复有效片段，不允许混维度。

### P0-02.T04　核验真正可查【按失败补修】

保留 ID 去重和集合相等检查。构造相同 ID 但错误文档、版本或运行的记录，通过正式查询核实过滤。另测缺失版本旧路径和向量未可见。

- [ ] **完成判据**　受污染候选不得切换；若上游已保证过滤只补证。给出真实 topK 标记和归属对账，不能只比条数。

### P0-02.T05　原子发布【联合验证】

两运行在同一旧指针处同步起跑，分别注入提交前后失败，查版本、索引指针、旧版退役和发布事件。

- [ ] **完成判据**　恰有一个有效赢家，失败方不退役赢家、不产生生效事件。外部索引异常可补偿。

### P0-02.T06　治理读路径【按失败补修】

对同步读、异步读、缓存、AI 上下文和引用以同一时点检查启用、归档、权限、有效期及发布指针。

- [ ] **完成判据**　生效前候选不可检索，切换后正式只读新版，禁用、失权或过期结果为零。

### P0-02.T07　验证恢复【补证】

覆盖 flush 超时但已写、查询故障、重复或乱序消息、提交后消费者重启。检查恢复任务是否实际接线。

- [ ] **完成判据**　记录恢复耗时、重试、残留和图向量对账，旧事件不能覆盖新指针；只有确认缺失时补消费者逻辑。

### P0-02.T08　演练交接【交付】

在真实隔离环境执行可用回退和目标撤权、失效、缺向量三种拒绝；验证两种指针与实际检索。

- [ ] **完成判据**　release-fixture.json 提供有效、候选、退役、不可恢复四种状态，交付解析、证据与融合检索方。

## 4. 最小验收矩阵

下表是复验与补测清单。保留原节点，新增 X 项可直接扩展等价测试。状态按本批实测更新。

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| P0-02.C01 | 旧版有效，候选写到一半中断 | 旧版仍可读且候选命中0 | 待复验 |
| P0-02.C02 | 两个运行并发争用旧指针 | 一次成功，另一运行可重试且不覆盖赢家 | 待复验 |
| P0-02.C03 | 片段数量相等但ID不符或向量不可见 | 禁止发布 | 待复验 |
| P0-02.C04 | flush 超时后实际已落库 | 复查后不重复插入 | 待复验 |
| P0-02.C05 | 提交后消息重复、乱序或进程重启 | 图和向量最终对账一致 | 待复验 |
| P0-02.C06 | 发布后旧缓存命中、禁用或删除 | 正式结果违规命中0 | 待复验 |
| P0-02.C07 | 回退目标已失效或权限收回 | 拒绝回退，安全下架 | 待复验 |
| P0-02.X01 | 正确 ID 集合但错误文档或版本 | 真实读取不能越界，污染候选不得生效 | 待验证 |
| P0-02.X02 | 旧无版本数据与当前候选共存 | 按兼容范围核验，缺归属不得进入正式结果 | 待验证 |

## 5. 验证命令与证据

先确认应用、测试与 Alembic 实际连接均为独立可销毁的专用 PG，夹具可能清表。隔离对象前缀、向量集合与图测试库，同库串行。无隔离环境仅做静态及不依赖共享环境的单测。不得使用生产数据、真实外发、共享库写入或 SQLite 替代 PG 验收。以下为 Bash 命令，从仓库根目录运行。旧路径若已移动则替换为同一测试的实际位置，新增节点优先放现有合适套件。不得用空集、收集成功或模拟结果替代真实验收。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_p0_02_acceptance.py)
  for suite in "${suites[@]}"; do test -f "$suite"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
```

上列命令只覆盖起始回归。将本批新增场景逐项映射到 pytest 或前端节点，另跑新增测试和实际依赖演练；仓库根目录执行 `git diff --check`。记录命令、退出码、通过/失败/跳过、覆盖率、环境别名与原始证据相对路径。遵循仓库 TDD 和覆盖率要求，不降低原有 80% 门槛。关键用例失败、依赖缺失、越权或不可恢复则阻止对应放行。

**专项交付**　release-fixture.json、pointer-race.csv、milvus-visibility.csv、replay.md。附检索前后有效版本、chunk ID、运行 ID、失败注入时点和结果。

## 6. 回退、归档与交接

**回退**　停止新发布与清理，核验上一版本权限及真实可查性后由原回退服务切换。目标不可用则安全下架，保留故障数据用于对账。

沿用同主题 Harness 目录；无对应记录时新建 `Harness/changes/<日期>-p0-02-batch1/`。仅存去敏样本、计数和相对路径，不写凭据或生产正文。

| 文件 | 必须记录 |
|---|---|
| baseline.md | SHA、工作区、原实现位置、复用依据、失败复现 |
| design.md | 唯一改动归属、接口、兼容性、迁移或无需迁移说明 |
| tasks.md | 逐项 T 编号、已复用、仅补测、新增开发、阻塞或后置、证据链接 |
| verification.md | 每个验收编号对应节点、输入与输出、运行结果、未测原因和复跑命令 |
| rollback.md | 恢复前后核对、耗时及遗留风险 |
| summary.md | 本批是否可交接、整包是否可关闭、尚缺的环境或批准、接收方 |

向用户报告实际改动文件、未重写的现有能力、测试结果和未解除阻塞。只做授权范围内的开发与验证，不自行修改远端规则、回填生产、发版、推送或合并。单包通过不能替代 G1、G2 或生产批准。
