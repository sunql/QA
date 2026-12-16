# P0-09 联合验收与剩余整改｜第一批 Harness 增量任务书 V1.2

QA-System · 2026-12-14 · 派单序号 06/09 · 安全后端与测试发布牵头 · 待实际执行

**本批目标**　修复复制前过滤、复制原子性和 PDF 交付前复核，消费逐步快照，汇总 G1 证据。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行 P0-09。本文件可独立使用。读取适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、对应规则及同主题记录。以工作区实际 HEAD 为准，比对[审查点 d4dfb459](https://github.com/sunql/QA/commit/d4dfb4599fb0df78b41da943a93bf358587c2f7c)。禁止覆盖他人改动或重置分支。先列通过、缺口和阻塞清单，再完成本批所有可执行项，包含实现、测试、回退演练和归档。无需等待其他设计附件。

**已有实现处理**　已有四入口可见性、公共示例只读与审计、资产键和单步指纹消费。forkSessionCopy 将 sourceRows 写入后 commit 再 claimSessionOwnership；exportSessionPdf 构建 PDF 后返回字节，需验证生成窗口内撤权。保留已有安全判定。

**并行与前置**　立即处理 T02、T03 和验证夹具。J03 等 P1-03 最小快照，J01/J04/J07 等 P0-01/07/08，最终门禁复用 P0-06。

**执行规则**　复用项找到等价实现及适用证据就记录路径并跳过开发。证据不足先跑原测试，覆盖不足只补测试。只有可复现缺口才先写失败用例再最小修复，最后复跑相关旧套件。对后置项仅登记接口、责任人和复跑条件。勿因一个外部依赖不可用而停止其他工作。序号代表派单顺序，不要求逐包串行。

## 2. 代码定位与改动边界

- [backend/app/services/session_fork_service.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/session_fork_service.py)
- [backend/app/api/v1/session.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/api/v1/session.py)
- [backend/app/services/history_visibility.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/history_visibility.py)
- [Harness/changes/2026-12-13-p009-joint/G1-checklist.md](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/Harness/changes/2026-12-13-p009-joint/G1-checklist.md)

从仓库根目录定位。如 HEAD 有变化，先确认等价符号与新路径。

```bash
git status --short --branch
git rev-parse HEAD
git log -1 -- backend/app/services/session_fork_service.py
git grep -nE 'forkSessionCopy|claimSessionOwnership|exportSessionPdf|HistoryVisibility|_citationsUnverifiable|isolateUnverifiableHistory' -- backend frontend/src .github Harness/changes
git ls-files backend/app/tests frontend | grep -Ei 'p0_09|forkSessionCopy|claimSessionOwnership|exportSessionPdf|HistoryVisibility|_citationsUnverifiable|isolateUnverifiableHistory'
```

所有包共用 [CI #602](https://github.com/sunql/QA/actions/runs/49265834633) 的证据索引。总体 success 与[独立差异检查失败](https://github.com/sunql/QA/actions/runs/49265834633/job/151603626245)并存，后者日志读取返回 404。只由 P0-06 追查原因，P0-09 汇总裁决，其他包提供测试节点。业务库仅走原受控只读路径，沿用已有权限、版本、审计与计量逻辑。禁止重复创建公共表、独立授权服务或并行抢占迁移号。

## 3. 可勾选增量任务

### P0-09.T01　资产标识与策略收窄【增量开发】

接 P1-03 步骤依赖，复用 J01 完整资产键；对旧聚合、图表、步骤和附件逐项复核。缺策略或复合结果不可分时隔离受影响事实，保留无关有权消息。

- [ ] **完成判据**　J01、03、08：真实执行写入再缩小行或禁金额列，旧值不可见，恢复后重新核对；不以表仍可查判定聚合可见。

### P0-09.T02　统一可见内容【优先修复】

fork 取源后、构造新行前调用统一可见性；核查 content、question、SQL、图表、表格、引用、计划、步骤与 trace。PDF 在 build 后、响应交付前重验确切依赖，权限变化放弃旧字节。

- [ ] **完成判据**　J02、04、05：用两条不同表回答逐入口比对内容和 PDF 实际文本，拒绝时无附件；失权与权威故障明确区分，检查导出取号事务。

### P0-09.T03　复制与管理员边界【优先修复】

将副本写入与归属登记置于同一事务，必要时使原登记服务可接受调用方会话，禁止内部先提交。保留可复核的依赖，副本不伪造模型遥测。

- [ ] **完成判据**　J06、07：注入登记失败后消息和归属均无残留；并发副本与原件隔离。全部消息不可复制时受控无结果，必要审计失败不放行。

### P0-09.T04　核心测试集合【交接】

向 P0-06 提交 T01、02、03、索引及 dependency 契约专项测试清单与实际节点。

- [ ] **完成判据**　核对核心清单和回归范围，门禁文件仅 P0-06 维护；不复制测试套件。

### P0-09.T05　测试豁免【复用】

引用零豁免核对结果和独立差异裁决，确认原无效配置负例保留。

- [ ] **完成判据**　无需再次清理。当前差异检查无原因时保持待核，不能默认豁免。

### P0-09.T06　连续迁移【联合验证】

复用 P0-06 的空库、脱敏旧库从 0205 到实际头和恢复演练，专项核归属、消息、依赖列及双索引指针。

- [ ] **完成判据**　对账包括旧数据和迁移后写入样本、漂移处置、镜像及恢复耗时。

### P0-09.T07　同版联合回归【联合验证】

最终候选一次冻结，引用 P0-06 三轮，逐行核实 J01～08 与专项新增测试、跳过、差异裁决。

- [ ] **完成判据**　同一 SHA、相同输入，核心失败 0，未解释跳过 0。旧 be7a2247 和当前单轮不可拼接。

### P0-09.T08　存量核查准备【交付】

汇总 P0-01 调度身份、P0-08 归属隔离、P0-07 延迟和权威故障。按环境区分演练结果与上线前清单。

- [ ] **完成判据**　分别给出 G1 建议和生产判断，存量待核不得填 0，未批准的歧义和未决身份不得扩大授权。

## 4. 最小验收矩阵

下表是复验与补测清单。保留原节点，新增 X 项可直接扩展等价测试。状态按本批实测更新。

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| P0-09.J01 | 同一数据源的两个 Owner 有同名表，初始均授权，之后只保留其一 | 新查询和历史交付均按完整资产键判断 | 待复验 |
| P0-09.J02 | 同一会话两条回答分别依赖不同表，只撤销其中一张 | 页面、PDF、引用、续问上下文一致，保留仍有权的内容 | 待复验 |
| P0-09.J03 | 表访问仍在，采购员范围缩小或金额列改为不可见 | 旧汇总、图表和附件不得继续展示受限值 | 待复验 |
| P0-09.J04 | 撤销制度文档访问，结构化数据权限保留 | 数字可按权限展示，失权条款、摘录和引用不可见，结论标明依据不足 | 待复验 |
| P0-09.J05 | 在导出生成与交付间撤权，或权威库不可用 | 不交付文件，明确区分无权与服务异常 | 待复验 |
| P0-09.J06 | 普通用户读取、复制、续问、修改和删除公共示例 | 原副本不变，个人副本独立，未授权用户不能访问原件 | 待复验 |
| P0-09.J07 | 无主、混合归属、管理员和经授权治理人员分别访问 | 默认隔离，授权例外可审计，未授权不返回正文 | 待复验 |
| P0-09.J08 | 旧消息缺少资产依赖，或策略发生变化后恢复授权 | 不确定结果先隔离，恢复后按最新策略重新判定，不复用旧允许缓存 | 待复验 |
| P0-09.X01 | 复制登记故障注入与并发 | 无孤立副本，合法并发各自归属正确 | 待验证 |
| P0-09.X02 | 构建 PDF 后暂停，撤权再继续 | 无字节交付；权威服务不可用时受控失败 | 待验证 |
| P0-09.X03 | 副本生成后再撤权 | 副本仍能按原依赖复核，不泄露图表或旧摘要 | 待验证 |

## 5. 验证命令与证据

先确认应用、测试与 Alembic 实际连接均为独立可销毁的专用 PG，夹具可能清表。隔离对象前缀、向量集合与图测试库，同库串行。无隔离环境仅做静态及不依赖共享环境的单测。不得使用生产数据、真实外发、共享库写入或 SQLite 替代 PG 验收。以下为 Bash 命令，从仓库根目录运行。旧路径若已移动则替换为同一测试的实际位置，新增节点优先放现有合适套件。不得用空集、收集成功或模拟结果替代真实验收。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_p0_09_t01_asset_key_gate.py app/tests/integration/test_p0_09_t02_visible_history.py app/tests/integration/test_p0_09_t03_public_example.py app/tests/integration/test_p103_dependency_contract.py)
  for suite in "${suites[@]}"; do test -f "$suite"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
```

上列命令只覆盖起始回归。将本批新增场景逐项映射到 pytest 或前端节点，另跑新增测试和实际依赖演练；仓库根目录执行 `git diff --check`。记录命令、退出码、通过/失败/跳过、覆盖率、环境别名与原始证据相对路径。遵循仓库 TDD 和覆盖率要求，不降低原有 80% 门槛。关键用例失败、依赖缺失、越权或不可恢复则阻止对应放行。

**专项交付**　J01-J08.csv、fork-atomicity.md、pdf-recheck.md、G1-checklist.md。引用 P0-06 的 runs.csv，不另起第二组三轮。

## 6. 回退、归档与交接

**回退**　先停用受影响的复制、导出和不可核验历史入口，再恢复已验证策略。禁止恢复全量复制或跳过授权。

沿用同主题 Harness 目录；无对应记录时新建 `Harness/changes/<日期>-p0-09-batch1/`。仅存去敏样本、计数和相对路径，不写凭据或生产正文。

| 文件 | 必须记录 |
|---|---|
| baseline.md | SHA、工作区、原实现位置、复用依据、失败复现 |
| design.md | 唯一改动归属、接口、兼容性、迁移或无需迁移说明 |
| tasks.md | 逐项 T 编号、已复用、仅补测、新增开发、阻塞或后置、证据链接 |
| verification.md | 每个验收编号对应节点、输入与输出、运行结果、未测原因和复跑命令 |
| rollback.md | 恢复前后核对、耗时及遗留风险 |
| summary.md | 本批是否可交接、整包是否可关闭、尚缺的环境或批准、接收方 |

向用户报告实际改动文件、未重写的现有能力、测试结果和未解除阻塞。只做授权范围内的开发与验证，不自行修改远端规则、回填生产、发版、推送或合并。单包通过不能替代 G1、G2 或生产批准。
