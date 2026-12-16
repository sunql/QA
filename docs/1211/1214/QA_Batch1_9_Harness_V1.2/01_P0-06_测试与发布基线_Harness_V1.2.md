# P0-06 测试与发布基线｜第一批 Harness 增量任务书 V1.2

QA-System · 2026-12-14 · 派单序号 01/09 · 测试发布牵头 · 待实际执行

**本批目标**　查明 CI #602 独立差异检查失败原因，交付可重复的测试、迁移和恢复基线。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行 P0-06。本文件可独立使用。读取适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、对应规则及同主题记录。以工作区实际 HEAD 为准，比对[审查点 d4dfb459](https://github.com/sunql/QA/commit/d4dfb4599fb0df78b41da943a93bf358587c2f7c)。禁止覆盖他人改动或重置分支。先列通过、缺口和阻塞清单，再完成本批所有可执行项，包含实现、测试、回退演练和归档。无需等待其他设计附件。

**已有实现处理**　当前 push 的 CI 总结成功，4 个后端单测分片、4 个集成分片和前端共 9 个作业成功。另有 merge-gate / failure-set-diff 失败，读取该作业日志返回 404。旧 be7a2247 的三轮及 exit 5 仅供比对。既有 absolute 判定测试和已清零的密钥豁免不重做。

**并行与前置**　立即与 P0-08 并行。先将隔离环境和测试清单交 P0-01、02、P1-09、ONT-01；最终集合等 P0-09 汇总新增节点后一次冻结。

**执行规则**　复用项找到等价实现及适用证据就记录路径并跳过开发。证据不足先跑原测试，覆盖不足只补测试。只有可复现缺口才先写失败用例再最小修复，最后复跑相关旧套件。对后置项仅登记接口、责任人和复跑条件。勿因一个外部依赖不可用而停止其他工作。序号代表派单顺序，不要求逐包串行。

## 2. 代码定位与改动边界

- [.github/workflows/ci.yml](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/.github/workflows/ci.yml)
- [.github/scripts/check_core_test_set.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/.github/scripts/check_core_test_set.py)
- [backend/app/tests/unit/test_ci_check_core_test_set_absolute.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/tests/unit/test_ci_check_core_test_set_absolute.py)
- [Harness/changes/2026-12-13-p009-joint/G1-checklist.md](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/Harness/changes/2026-12-13-p009-joint/G1-checklist.md)

从仓库根目录定位。如 HEAD 有变化，先确认等价符号与新路径。

```bash
git status --short --branch
git rev-parse HEAD
git log -1 -- .github/workflows/ci.yml
git grep -nE 'coreIntegrationTests|zeroRedMode|failure-set-diff|SECRET_KEY|MINIO_ENDPOINT' -- backend frontend/src .github Harness/changes
git ls-files backend/app/tests frontend | grep -Ei 'p0_06|coreIntegrationTests|zeroRedMode|failure-set-diff|SECRET_KEY|MINIO_ENDPOINT'
```

所有包共用 [CI #602](https://github.com/sunql/QA/actions/runs/49265834633) 的证据索引。总体 success 与[独立差异检查失败](https://github.com/sunql/QA/actions/runs/49265834633/job/151603626245)并存，后者日志读取返回 404。只由 P0-06 追查原因，P0-09 汇总裁决，其他包提供测试节点。业务库仅走原受控只读路径，沿用已有权限、版本、审计与计量逻辑。禁止重复创建公共表、独立授权服务或并行抢占迁移号。

## 3. 可勾选增量任务

### P0-06.T01　锁定测试集合（R1）【核对】

解析实际工作流、核心清单和分片映射。以旧 41 套为参照，对比当前收集节点，将新增、缺失、重命名分开。

- [ ] **完成判据**　baseline.csv 覆盖每个预期作业、节点和所属分片，取消、收集 0、缺结束标记不能算通过。

### P0-06.T02　复现环境差异（R1）【补证】

在专用 PG、MinIO 和隔离命名空间复跑环境差异用例；检查前后对象计数及清理逻辑。

- [ ] **完成判据**　给其他包提供去敏的环境别名、依赖可用表与复跑命令，阻塞仅限缺失依赖。

### P0-06.T03　清理密钥豁免（R2）【复用】

读取当前豁免清单与历史六个节点的执行结果。仅缺证才重跑单节点和所属套件，保留无效密钥负例。

- [ ] **完成判据**　零豁免有证据则结束本项，不修改已通过的密钥初始化或放宽断言。

### P0-06.T04　验证对象存储（R2）【补证】

对照旧 15+7+2+5 共 29 项对象存储测试，真实读写、删除和失败清理；逐一说明节点增减。

- [ ] **完成判据**　真实对象存储无残留、无未解释跳过。Milvus 使用替身的部分独立标识。

### P0-06.T05　校验迁移和镜像（R2）【补证】

核对 alembic heads 和实际 DB revision，空库及脱敏旧库分别升至当前头，记录 0209 依赖列。验证 linux/amd64 镜像启动、带身份查询与对象读写。

- [ ] **完成判据**　记录镜像摘要、单头、行数差异、漂移原因、备份及恢复耗时；交 P0-09 复用同次演练。

### P0-06.T06　验证门禁强制性（R3）【优先处理】

查 #602 对应 Check Run、基线 SHA、原始差异附件和分支必需项。按新增失败、消失、取消、缺日志、配置变更分类；本地负例验证已知核心失败一定阻断。

- [ ] **完成判据**　给出可复现差集及原因；无日志或规则权限时留待核，不能推定与旧 exit 5 相同。只修已复现的判定错误。

### P0-06.T07　同版本三次复跑（R3）【联合验证】

与 P0-09 对齐新增专项节点后冻结所有输入，复用同 SHA、同清单、同配置的有效证据，缺几轮补几轮。

- [ ] **完成判据**　runs.csv 各轮含 run、attempt、SHA、收集、失败、跳过、独立裁决。连续三轮核心失败 0，前端原 80% 门槛不降低。

### P0-06.T08　恢复演练（R4）【交付】

演练恢复上一可用应用、数据库和配置，复查登录、授权、对象、消息与索引。

- [ ] **完成判据**　出具基线可用性及最终放行两种结论。新漂移或旧漂移无处置则最终结论待核。

## 4. 最小验收矩阵

下表是复验与补测清单。保留原节点，新增 X 项可直接扩展等价测试。状态按本批实测更新。

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| P0-06.C01 | 核心用例出现一项失败 | 核心检查非零 | 待复验 |
| P0-06.C02 | 分片取消或收集为零 | 结果不可用，不计绿 | 待复验 |
| P0-06.C03 | 测试密钥无效 | 保留配置错误负例 | 待复验 |
| P0-06.C04 | 无真实MinIO | 依赖缺失，不得静默跳过 | 待复验 |
| P0-06.C05 | 升级前后 | 单头、保留存量数据、差异有处置 | 待复验 |
| P0-06.X01 | CI 总结成功但独立检查失败 | 保留两个结论及作业 ID，不能自动签署 | 待验证 |
| P0-06.X02 | 仅更换测试集合或修改提交 | 原轮次不并入新基线 | 待验证 |

## 5. 验证命令与证据

先确认应用、测试与 Alembic 实际连接均为独立可销毁的专用 PG，夹具可能清表。隔离对象前缀、向量集合与图测试库，同库串行。无隔离环境仅做静态及不依赖共享环境的单测。不得使用生产数据、真实外发、共享库写入或 SQLite 替代 PG 验收。以下为 Bash 命令，从仓库根目录运行。旧路径若已移动则替换为同一测试的实际位置，新增节点优先放现有合适套件。不得用空集、收集成功或模拟结果替代真实验收。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_ci_check_core_test_set_absolute.py)
  for suite in "${suites[@]}"; do test -f "$suite"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
```

上列命令只覆盖起始回归。将本批新增场景逐项映射到 pytest 或前端节点，另跑新增测试和实际依赖演练；仓库根目录执行 `git diff --check`。记录命令、退出码、通过/失败/跳过、覆盖率、环境别名与原始证据相对路径。遵循仓库 TDD 和覆盖率要求，不降低原有 80% 门槛。关键用例失败、依赖缺失、越权或不可恢复则阻止对应放行。

**专项交付**　baseline.csv、runs.csv、gate-diff.md、migration-recovery.md。P0-06 唯一维护 CI 清单与三轮原始记录，P0-09 只引用和裁决。

## 6. 回退、归档与交接

**回退**　撤回引发异常的检查改动，保留严格失败判定与已清空豁免。仅在隔离库从备份恢复并对账。

沿用同主题 Harness 目录；无对应记录时新建 `Harness/changes/<日期>-p0-06-batch1/`。仅存去敏样本、计数和相对路径，不写凭据或生产正文。

| 文件 | 必须记录 |
|---|---|
| baseline.md | SHA、工作区、原实现位置、复用依据、失败复现 |
| design.md | 唯一改动归属、接口、兼容性、迁移或无需迁移说明 |
| tasks.md | 逐项 T 编号、已复用、仅补测、新增开发、阻塞或后置、证据链接 |
| verification.md | 每个验收编号对应节点、输入与输出、运行结果、未测原因和复跑命令 |
| rollback.md | 恢复前后核对、耗时及遗留风险 |
| summary.md | 本批是否可交接、整包是否可关闭、尚缺的环境或批准、接收方 |

向用户报告实际改动文件、未重写的现有能力、测试结果和未解除阻塞。只做授权范围内的开发与验证，不自行修改远端规则、回填生产、发版、推送或合并。单包通过不能替代 G1、G2 或生产批准。
