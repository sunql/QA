# D09 · 启动校验与路由去重

QA-System　｜　Harness V1.4　｜　W1　｜　FIX-01 · V1、V2、V25

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　main.py 存在 auth 两次导入注册及 validateProduction 全局校验。V2 仅检查工作流开关，绝不拆分采购配置。

**协作与依赖**　早于 C03 修改 main.py，D07 引用路由与启动结果。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/main.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/main.py)
- [backend/app/config.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/config.py)
- [backend/app/api/v1/auth.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/auth.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'rateLimitDep|validateProduction|enableWorkflow|include_router' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **D09.01**　在隔离进程创建测试应用，按请求方法、规范路径与依赖名统计，核实重复注册。不要仅根据 OpenAPI 或 HTTP 次数得出结论
- [ ] **D09.02**　确认重复后保留携带所需限流的唯一注册，核对白名单路径、强制改密及路由生成，不影响其余路由
- [ ] **D09.03**　按现有全局规则覆盖生产配置的纯配置校验与测试配置启动。独立进程隔离缓存，模块告警与启动拒绝分别记录
- [ ] **D09.04**　工作流开关只做既有行为对照。记录修改前后通用入口差异，无其他功能变更



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D09-C01 | 认证路由方法与路径组合 | 每种注册唯一且依赖不丢 |
| D09-C02 | 已允许的公开路径 | 正常，受限操作仍受原约束 |
| D09-C03 | 错误生产配置 | 全局校验拒绝，合规模拟配置通过纯校验 |
| D09-C04 | 开关启停 | 工作流入口与现有约定一致 |

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_d09_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  mapfile -t suites < <(git ls-files app/tests | grep -E "/test_.*(auth_router|production_config|workflow_flag|auth_misconfig).*\.py$" | sort -u)
  for x in app/tests/{integration,unit}/test_v14_d09*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　route-diff.csv、startup-matrix.csv → D07/C03。

**回退验证**　仅回退路由变更并复核既有限流约束，不移除全局校验。

在 Harness/changes/实际日期-v14-d09/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
