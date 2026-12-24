# D06 · 历史归属与治理读取

QA-System　｜　Harness V1.4　｜　W2–3　｜　P0-08 · J07、J08

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 #232 管理员受审计只读及禁止修改他人会话规则。独立治理角色与旧依赖策略须查正式决策。

**协作与依赖**　与 D07 共用 #238 决策记录。D06 维护历史读取逻辑，D07 汇总结论，不重复写联合用例。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/api/v1/session.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/session.py)
- [backend/app/services/history_visibility.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/history_visibility.py)
- [backend/app/services/session_fork_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/session_fork_service.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'unowned|audit|dependency_status' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **D06.01**　只读汇总正常、混合、无主和旧依赖未知四类数量，按样本哈希登记。无生产授权不得执行存量变更
- [ ] **D06.02**　核对 J07 正文授权决策与实际角色，分别验证元数据和正文、审计成功和失败。缺角色只交差异及实现依赖
- [ ] **D06.03**　J08 按已批准规则验证缺依赖消息的隔离与重新授权。未定建议保持隔离，不补造历史指纹
- [ ] **D06.04**　验证恢复后续问、复制、图表、摘要与导出。以隔离副本完成幂等预演及逆向对账



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D06-C01 | 用户自己的合法会话 | 正常读写 |
| D06-C02 | 治理读取审核失败 | 返回受限结果，不交正文 |
| D06-C03 | 他人会话 | 管理员不能续问、删除或复制 |
| D06-C04 | 旧消息缺依赖且权限恢复 | 按新策略复核，未知不能凭缓存放行 |

**原包回归边界**　拒绝访问不新增消息、任务或副本，审计按既有规则写入。混合归属列表不暴露他人预览，未知依赖策略未决不签验收。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_d06_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_session_guard_api.py app/tests/integration/test_p0_08_c05.py app/tests/integration/test_chat_history_api.py)
  for x in app/tests/{integration,unit}/test_v14_d06*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　role-matrix.csv、ownership-counts.csv、audit-proof.md → D07。

**回退验证**　关闭新增授权例外，恢复隔离样本。禁止批量重写生产历史。

在 Harness/changes/实际日期-v14-d06/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
