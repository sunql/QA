# C03 · 研究任务租约与实例恢复

QA-System　｜　Harness V1.4　｜　W2–3　｜　FIX-06 · V24

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　启动回收当前只按 leased 状态，历史设计假定单进程。先核实际运行拓扑、任务寿命与续租来源。

**协作与依赖**　复用现有任务台账，向第四批 P1-06 交持有者和续租语义。与 D09 错开 main.py 修改。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/research_task_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/research_task_service.py)
- [backend/app/main.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/main.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'reapOrphanedTasks|lease_until|claimTask|active_run_id' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **C03.01**　定位 claim、执行、完结、启动回收及 pending 窗口，画出实例与租约时序，核查真实部署副本数
- [ ] **C03.02**　用隔离双实例与可控时间复现第二个实例启动时活跃任务被回收的行为。核查长任务是否真有续租
- [ ] **C03.03**　按已确认多实例要求，复用持有者、租约和条件更新；若缺续租则同时补续租和失主拒写，禁止只加过期过滤。无多实例需求先交兼容方案和复现
- [ ] **C03.04**　验证同会话不同执行号不会互相释放，pending 中断有独立处置记录，未批准不自动重派



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| C03-C01 | 另一实例启动且租约有效 | 活跃任务不变 |
| C03-C02 | 过期任务两实例竞争回收 | 仅一次成功，原持有者不可覆盖新结果 |
| C03-C03 | 已完成及失败任务 | 不改变终态 |
| C03-C04 | 长任务续租、崩溃、重启 | 可恢复且无重复副作用 |

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_c03_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  mapfile -t suites < <(git ls-files app/tests | grep -E "/test_.*(research_task|research_session).*\.py$" | sort -u)
  for x in app/tests/{integration,unit}/test_v14_c03*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　lease-timeline.csv、双实例测试、runtime-contract.md → D07/P1-06。

**回退验证**　恢复单实例调度并停止新增领取，保留台账，按持有者核对后再恢复。

在 Harness/changes/实际日期-v14-c03/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
