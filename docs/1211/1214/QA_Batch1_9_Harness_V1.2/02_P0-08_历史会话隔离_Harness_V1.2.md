# P0-08 历史会话隔离｜第一批 Harness 增量任务书 V1.2

QA-System · 2026-12-14 · 派单序号 02/09 · 安全后端牵头 · 待实际执行

**本批目标**　核清历史归属与隔离，补齐遗留回填、跨用户拒绝及无副作用证据。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行 P0-08。本文件可独立使用。读取适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、对应规则及同主题记录。以工作区实际 HEAD 为准，比对[审查点 d4dfb459](https://github.com/sunql/QA/commit/d4dfb4599fb0df78b41da943a93bf358587c2f7c)。禁止覆盖他人改动或重置分支。先列通过、缺口和阻塞清单，再完成本批所有可执行项，包含实现、测试、回退演练和归档。无需等待其他设计附件。

**已有实现处理**　已有会话归属、公共只读、审计和 HistoryVisibility。已有本人撤权 C05 及 session guard 测试。先跑特征测试，缺陷确认后才改。

**并行与前置**　立即开工。归属和新写约束可独立验证，撤销及恢复联 P0-07；副本和 PDF 的具体修复统一交 P0-09。

**执行规则**　复用项找到等价实现及适用证据就记录路径并跳过开发。证据不足先跑原测试，覆盖不足只补测试。只有可复现缺口才先写失败用例再最小修复，最后复跑相关旧套件。对后置项仅登记接口、责任人和复跑条件。勿因一个外部依赖不可用而停止其他工作。序号代表派单顺序，不要求逐包串行。

## 2. 代码定位与改动边界

- [backend/app/api/v1/session.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/api/v1/session.py)
- [backend/app/services/history_visibility.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/history_visibility.py)
- [backend/app/services/session_fork_service.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/session_fork_service.py)

从仓库根目录定位。如 HEAD 有变化，先确认等价符号与新路径。

```bash
git status --short --branch
git rev-parse HEAD
git log -1 -- backend/app/api/v1/session.py
git grep -nE 'claimSessionOwnership|MSG_SESSION_NOT_OWNED|untagged_legacy|HistoryVisibility|recent_questions' -- backend frontend/src .github Harness/changes
git ls-files backend/app/tests frontend | grep -Ei 'p0_08|claimSessionOwnership|MSG_SESSION_NOT_OWNED|untagged_legacy|HistoryVisibility|recent_questions'
```

所有包共用 [CI #602](https://github.com/sunql/QA/actions/runs/49265834633) 的证据索引。总体 success 与[独立差异检查失败](https://github.com/sunql/QA/actions/runs/49265834633/job/151603626245)并存，后者日志读取返回 404。只由 P0-06 追查原因，P0-09 汇总裁决，其他包提供测试节点。业务库仅走原受控只读路径，沿用已有权限、版本、审计与计量逻辑。禁止重复创建公共表、独立授权服务或并行抢占迁移号。

## 3. 可勾选增量任务

### P0-08.T01　建立路径清单（R1）【核对】

逐条追踪列表、搜索、最近问题、详情、流式与同步续问、引用、复制、导出、删除，记录入口读取归属及正文的先后顺序。

- [ ] **完成判据**　routes.csv 标注路由、主体来源、归属条件、受控副作用及现有节点。

### P0-08.T02　固定旧行为（R1）【复用】

构造本人、他人、无主、混合、公共、全新六类会话，保留现有负例。区分无消息但已有登记和从未创建。

- [ ] **完成判据**　相同客户端 ID 不能将历史无主记录当成新会话认领。

### P0-08.T03　先封闭历史入口（R2）【按失败补修】

对缺失校验的入口接原归属守卫。拒绝必须早于正文加载、模型调用、文件生成或删除；检查搜索和分页总数。

- [ ] **完成判据**　拒绝不含标题、费用、附件地址和所有者，无业务副作用；允许必要的安全审计。

### P0-08.T04　隔离与回填（R2）【补证】

复用现有回填脚本，在隔离库 dry-run 区分唯一可确定、无主、混合、已登记冲突；提交时按批次与原值做条件更新。

- [ ] **完成判据**　互斥分类之和等于存量总数，重复执行新增修改 0；人工更改不被覆盖，歧义只隔离。

### P0-08.T05　公共示例和新写约束（R2）【复用】

验证新会话绑定当前身份、公共示例仅公开脱敏副本，治理授权与普通管理员分开；缺明确正文授权时拒绝。

- [ ] **完成判据**　旧客户端仍可正常新建；公共原件不可达，审计失败不返回需审计正文。

### P0-08.T06　验证读写与副作用（R3）【补证】

在命中旧记录与无结果路径统计模型、SQL 业务查询、文件生成、业务写入次数，核查异常响应。

- [ ] **完成判据**　无权请求上述副作用均为 0；本人正常读写用例仍成功。

### P0-08.T07　验证撤权与恢复（R3）【联合验证】

接 P0-07 权威版本，先访问再撤销单表或文档并恢复，逐入口检查历史状态。

- [ ] **完成判据**　本人所有权不覆盖数据授权；交 J04/J07/J08 证据，复制或 PDF 缺陷报 P0-09。

### P0-08.T08　回退回填批次（R4）【交付】

回退隔离库内指定回填批次，故意插入一条后续人工修订，核对回退冲突与剩余无主数。

- [ ] **完成判据**　仅撤销本批未再变更记录，隔离条件持续生效，输出冲突和待治理清单。

## 4. 最小验收矩阵

下表是复验与补测清单。保留原节点，新增 X 项可直接扩展等价测试。状态按本批实测更新。

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| P0-08.C01 | 本人已归属 | 可读，正常续问 | 待复验 |
| P0-08.C02 | 普通他人 | 读取、删除、导出均拒绝 | 待复验 |
| P0-08.C03 | 历史无主或混合所有者 | 隔离，不自动认领 | 待复验 |
| P0-08.C04 | 全新合法会话 | 服务端绑定当前用户 | 待复验 |
| P0-08.C05 | 本人已失权 | 旧结果、引用、下载不可用 | 待复验 |
| P0-08.C06 | 公开副本 | 可读脱敏内容，原件不可达 | 待复验 |
| P0-08.X01 | 已登记空会话与遗留无主同测 | 不能自动认领其他会话 | 待验证 |
| P0-08.X02 | 回填后人工修改再回退 | 保留人工修改并登记冲突 | 待验证 |

## 5. 验证命令与证据

先确认应用、测试与 Alembic 实际连接均为独立可销毁的专用 PG，夹具可能清表。隔离对象前缀、向量集合与图测试库，同库串行。无隔离环境仅做静态及不依赖共享环境的单测。不得使用生产数据、真实外发、共享库写入或 SQLite 替代 PG 验收。以下为 Bash 命令，从仓库根目录运行。旧路径若已移动则替换为同一测试的实际位置，新增节点优先放现有合适套件。不得用空集、收集成功或模拟结果替代真实验收。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_session_guard_api.py app/tests/integration/test_p0_08_c05.py)
  for suite in "${suites[@]}"; do test -f "$suite"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
```

上列命令只覆盖起始回归。将本批新增场景逐项映射到 pytest 或前端节点，另跑新增测试和实际依赖演练；仓库根目录执行 `git diff --check`。记录命令、退出码、通过/失败/跳过、覆盖率、环境别名与原始证据相对路径。遵循仓库 TDD 和覆盖率要求，不降低原有 80% 门槛。关键用例失败、依赖缺失、越权或不可恢复则阻止对应放行。

**专项交付**　routes.csv、ownership-dry-run.csv、batch-restore.md。向 P0-09 提供无主、混合、已隔离数量以及 J07 角色矩阵。

## 6. 回退、归档与交接

**回退**　暂停回填，仅回退本批且未被后续修改的记录；恢复原严格守卫，不允许无主放行。

沿用同主题 Harness 目录；无对应记录时新建 `Harness/changes/<日期>-p0-08-batch1/`。仅存去敏样本、计数和相对路径，不写凭据或生产正文。

| 文件 | 必须记录 |
|---|---|
| baseline.md | SHA、工作区、原实现位置、复用依据、失败复现 |
| design.md | 唯一改动归属、接口、兼容性、迁移或无需迁移说明 |
| tasks.md | 逐项 T 编号、已复用、仅补测、新增开发、阻塞或后置、证据链接 |
| verification.md | 每个验收编号对应节点、输入与输出、运行结果、未测原因和复跑命令 |
| rollback.md | 恢复前后核对、耗时及遗留风险 |
| summary.md | 本批是否可交接、整包是否可关闭、尚缺的环境或批准、接收方 |

向用户报告实际改动文件、未重写的现有能力、测试结果和未解除阻塞。只做授权范围内的开发与验证，不自行修改远端规则、回填生产、发版、推送或合并。单包通过不能替代 G1、G2 或生产批准。
