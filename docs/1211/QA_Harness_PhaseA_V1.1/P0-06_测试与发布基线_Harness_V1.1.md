# P0-06 测试与发布基线｜开发 Agent 独立任务书 V1.1

QA-System · 阶段 A · 2026-12-12 · 测试发布牵头 · 4–6 人日 · 状态为待执行

## 1. 直接交给 Agent 的指令

> 在 sunql/QA 检出目录执行本文件。先读取适用的 AGENTS.md 和 Harness 约定，记录当前提交及工作区已有改动。核对第2节，按 T01 起逐项完成实现、回归和归档。只处理本包涉及的最小改动，保留无关修改。能复用的实现先验证，证据充分就关闭该项。不要停在分析或计划。最终按第6节报告实际结果和未解除阻塞。无需其他设计附件。

**联调依赖**　无。与 P0-08 并行，给 P0-01 提供可复跑的测试与迁移基线。

**基线判断**　已有 absolute 核心判定、分片完成标记、MinIO 服务配置。历史通过记录早于最新环境调整。先核对当前清单，不再新增一套门禁。输出同一 SHA 三轮可追溯的结果，并证明失败确实能阻止放行。

计划依据为 V1.1 总体设计、P0 详细设计和 WBS。评估基线为 [05042c6](https://github.com/sunql/QA/commit/05042c6d800ff046c85a8766e2c7e9b4fdf5bbfb)。开发以实际 HEAD 为准。发生变更时先更新差异清单，禁止重置分支或还原用户修改。

## 2. 定位与安全预检

- `.github/workflows/ci.yml`
- `.github/workflows/merge-gate.yml`
- `.github/ci-core-test-set.json`
- `.github/ci-known-flaky-tests.json`
- `backend/app/tests/conftest.py`
- `Harness/changes/2026-12-11-p006-test-baseline/core-set.md`

从仓库根目录只读定位。若路径已迁移，按符号查调用者和测试，登记实际文件及行号。

```bash
git rev-parse HEAD
git status --short
git grep -nE 'SECRET_KEY|resetFernet|MINIO_ENDPOINT|absolute|test_ci_check_core_test_set_absolute' -- backend/app .github
```

使用独立工作目录和脱敏夹具。测试库可能被清空，须核对 DATABASE_URL、TEST_DATABASE_URL、Alembic 实际连接均指向本包专用且可销毁的 PG 实例。不得与其他任务共享可写库、向量集合或对象前缀。同库串行运行。不得记录凭据、正文或完整连接串。没有隔离环境时只做静态核查、实现与可安全执行的测试，依赖真实环境的验收标为阻塞。

## 3. 有序工作清单

原 WBS 的 .01 对应 R1，.02、.03.xx 对应 R2，.04 对应 R3，.05 对应 R4。每项以本包编号加 T 序号追踪。R2 首次改动前记录接口、数据变更、兼容与恢复方案；如有迁移先核对其他分支迁移头，避免占用相同版本。

### P0-06.T01　锁定测试集合（R1）

解析核心清单、豁免文件和工作流，导出 job、分片、nodeid、依赖服务、超时、基线结果。将 ERROR、FAILED、SKIPPED、取消及未收集分别计数。

- [ ] **完成判据**　baseline.csv 每个预期任务有状态；取消、空分片及缺完成标记不能算通过。

### P0-06.T02　复现环境差异（R1）

在专用 PG 库核对种子数据，给每轮分配独立的 Milvus 集合和 MinIO 前缀。分别跑固定替身及真实依赖套件，登记真实模型不可用时的明确状态。

- [ ] **完成判据**　复跑前后资源数量可对账；未配置的真实服务标阻塞，不能用 Mock 结果替代。

### P0-06.T03　清理密钥豁免（R2）

从清单提取历史6条 datasource_service_probe 用例，检查环境占位值、配置缓存及加密实例初始化顺序。只在隔离测试运行器创建临时有效密钥，先设置再加载配置，按实际缓存接口重置，测试结束复原。保留无效配置应失败的负例。

- [ ] **完成判据**　独立及整组各跑一次，逐条通过后再删除对应豁免。若当前已清零，仅归档差异。不得输出密钥。

### P0-06.T04　验证对象存储（R2）

区分应用 MinIO 与 Milvus 内部存储。核对健康检查、桶权限、测试前缀与清理边界；对 artifact_read、artifact_lifecycle、dictionary、sync_index_chain 四组按节点逐一核对。

- [ ] **完成判据**　基线数量15+7+2+5=29。实际数变化须列出更名、新增、删除映射；无跳过、无残留，标明哪些向量依赖仍为替身。

### P0-06.T05　校验迁移和镜像（R2）

分别在临时空库和脱敏旧版副本执行升级；先确认单头和目标库。比对 ORM、外键、唯一约束、可空性和0202调度身份。历史漂移单列，禁止直接以自动生成脚本覆盖现库。

- [ ] **完成判据**　记录起止 revision、表行数及差异归因；linux/amd64 镜像以摘要锁定，验证启动、登录态查询和对象存储读写。

### P0-06.T06　验证门禁强制性（R3）

在隔离分支或本地门禁夹具制造一个未豁免失败，检查核心判定为失败；再测空分片、超时取消及不完整日志。只读查看规则集、必需检查、直推限制和 CODEOWNERS，区分 workflow 成功与仓库阻止合并。

- [ ] **完成判据**　保存负例报告。缺仓库规则读取权限则将强制性标待管理员核实；CI 文件变更触发人工仲裁时保留裁决记录。

### P0-06.T07　同版本三次复跑（R3）

固定最终候选 SHA、依赖锁、服务镜像和配置版本，按 CI 原有流程串行完成三轮，每轮覆盖前端、全部单元分片、集成分片和合并门禁。不得以重试成功覆盖原失败。

- [ ] **完成判据**　runs.csv 包含 run_id、SHA、分片、收集数、失败、跳过原因、豁免和裁决。代码变化后重新计三轮；核心失败0，前端原80%门槛不降低。

### P0-06.T08　恢复演练（R4）

保留失败日志并停止发布。在沙箱恢复上一验证镜像与配套库快照，重跑最小查询和存储读写。

- [ ] **完成判据**　交付节点对账、规则截图或脱敏导出、升级与恢复耗时、三轮报告。新漂移未消除或存量漂移无处置决定时不签发基线。

## 4. 测试执行入口

以下为基线命令，使用 Bash 从仓库根目录进入 backend。完成隔离核对后逐条运行，失败先留证并定位。首次运行记录基线，改动后在同一配置复跑。不可仅凭收集成功判定通过。

```bash
cd backend
uv sync --frozen --extra dev
uv run pytest --collect-only -q app/tests/unit/test_ci_check_core_test_set_absolute.py app/tests/unit/test_datasource_service_probe.py
uv run pytest -q -p no:randomly app/tests/unit/test_ci_check_core_test_set_absolute.py app/tests/unit/test_datasource_service_probe.py
# 以下仅查询本地测试配置与迁移头
uv run alembic heads
git ls-files app/tests | grep -E 'artifact_read|artifact_lifecycle|dictionary|sync_index_chain'
# 以下只对已确认可销毁的空库或旧版副本逐库运行
uv run alembic current
uv run alembic upgrade head
uv run alembic check
```

建议将新增回归放入 `backend/app/tests/integration/test_p0_06_acceptance.py`，如已有等价测试则扩展原文件。创建后从 backend 运行以下命令，复用旧文件时换成实际路径。需纳入核心集合的变更按仓库复核流程单列，不能仅依靠本地通过。

```bash
uv run pytest -vv -p no:randomly app/tests/integration/test_p0_06_acceptance.py
git diff --check
```

## 5. 必测场景与停止条件

| 编号 | 输入与预期 | 实测状态 |
|---|---|---|
| P0-06.C01 | 核心用例出现一项失败 → 核心检查非零 | 未执行 |
| P0-06.C02 | 分片取消或收集为零 → 结果不可用，不计绿 | 未执行 |
| P0-06.C03 | 测试密钥无效 → 保留配置错误负例 | 未执行 |
| P0-06.C04 | 无真实MinIO → 依赖缺失，不得静默跳过 | 未执行 |
| P0-06.C05 | 升级前后 → 单头、保留存量数据、差异有处置 | 未执行 |

所有 T 项判据和场景均需留证。涉及越权、数据丢失、迁移不可逆、现有保护被放宽或关键测试未执行时，停止对应放行，继续其他独立任务。仅在隔离环境演练。生产回填、修改远端分支规则、推送、合并及发版不属于本包执行范围。不能取得外部结果时列明待核验项。不得将未运行、跳过或模拟结果当作真实通过。

## 6. 归档与交接模板

优先续写同主题 Harness 变更目录，否则使用 `Harness/changes/<实际日期>-p006-phase-a/`。遵循仓库命名约定。每次恢复任务先读取 tasks.md，核验上次 SHA 和未完成项。

| 文件 | 最少内容 |
|---|---|
| baseline.md | 基线与当前 SHA、环境别名、实际路径、旧行为、可复用范围 |
| design.md | 接口及调用者、数据变更、兼容、上线顺序、影响边界 |
| tasks.md | T 编号、状态、实际改动、证据路径、下一步 |
| verification.md | C 编号、用例节点、命令、实际结果、退出码、通过失败及跳过数 |
| rollback.md | 触发条件、恢复前提、操作顺序、恢复后复验和残留 |
| summary.md | 变更清单、负责人、未决事项、依赖交接及是否建议放行 |

```text
工作包  P0-06
基线 SHA / 实测 SHA / 工作区差异
已复用 / 已修改 / 已验证 / 受阻的 T 编号
实测命令与 C 编号结果
数据迁移和回退演练结论
证据相对路径
跨包影响及待复核人
结论  待复核 / 阻塞 / 已验收（附评审记录）
```

开发 Agent 完成自测后交测试负责人复核。权限和历史数据变动须经安全复核，数据库变更须经迁移复核。G1 由四包证据汇总判定，单包通过不代表阶段已放行。
