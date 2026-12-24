# D08 · 工具停用与目录状态

QA-System　｜　Harness V1.4　｜　W1 优先　｜　FIX-04 · V5、V9

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　已有工具注册表 invalidate 与 reload_one，执行缓存命中时缺少当前状态证据；目录 runnable 仅由工具状态推导。

**协作与依赖**　D05 复用本包的进程内样本做跨副本复核。交 P1-06 通用执行约束。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/agent_tool_config_registry.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/agent_tool_config_registry.py)
- [backend/app/services/agent_tool_config_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/agent_tool_config_service.py)
- [backend/app/services/agent_runtime_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/agent_runtime_service.py)
- [backend/app/services/agent_catalog.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/agent_catalog.py)
- [backend/app/api/v1/agent_tools.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/agent_tools.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE '_resolveTool|reload_one|toggleEnabled|runnable' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **D08.01**　在隔离同一应用实例预热无副作用的计数工具，先验证可用，再用正常管理流程禁用、删除或改配置，观察目录及实际调用计数
- [ ] **D08.02**　检查提交后事件、缓存命中和未命中。已实现的通知不重建，缺失时提交成功后精确失效并复用版本机制，回滚不发布
- [ ] **D08.03**　统一目录和执行的状态判据，核 Agent 状态、绑定、工具配置、许可。执行前遇到不确定状态应停止，新请求不得用陈旧工具。记录在途处置边界
- [ ] **D08.04**　覆盖重新启用、同名更新、并发失效和跨实例，记录版本与审计，不操作任何真实业务工具



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D08-C01 | 热缓存后禁用 | 新调用计数增量 0，目录不可运行 |
| D08-C02 | 已废弃 Agent 配启用工具 | 目录和运行均受限 |
| D08-C03 | 更新回滚 | 原配置仍有效，无多余广播 |
| D08-C04 | 重新启用及另一副本 | 只使用新有效版本，许可仍生效 |

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_d08_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  mapfile -t suites < <(git ls-files app/tests | grep -E "/test_.*(agent_tool_config|agent_runtime|agent_catalog).*\.py$" | sort -u)
  for x in app/tests/{integration,unit}/test_v14_d08*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　tool-state.csv、cache-replay.jsonl、execution-policy.md → D05/D07。同步给 D10 提供 V29、V33 的实际行为、源码定位及回归结果。

**回退验证**　保留执行前复核，关闭异常工具，按有效配置重建缓存。

在 Harness/changes/实际日期-v14-d08/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
