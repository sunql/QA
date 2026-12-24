# D05 · 跨副本撤权与缓存恢复

QA-System　｜　Harness V1.4　｜　W2–3　｜　P0-07

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 #235 的屏障、同机双进程和交付前复核。仅补多容器、通知丢失及新资源类型。

**协作与依赖**　D08 和 B04 提供失效事件，D06 提供历史副本，向 D07 交时间线及故障复验。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/data_permission_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/data_permission_service.py)
- [backend/app/services/policy_version_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/policy_version_service.py)
- [backend/app/services/permission_cache_monitor.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/permission_cache_monitor.py)
- [backend/app/services/pending_delivery_query.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/pending_delivery_query.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE '_Gate|policy_version|pending_delivery' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **D05.01**　在隔离部署标记两个应用实例，记录版本提交、通知、失效、首次拒绝、最终交付时点及来源
- [ ] **D05.02**　使用已有同步屏障触发查询中、生成后交付前、旧缓存回填时的权限变化，验证最终读取而非只查缓存
- [ ] **D05.03**　模拟通知延迟、断线重连与恢复授权，确认以新版本重新判断。联合验证工具停用与规则版本切换
- [ ] **D05.04**　按实例交原始时序、最大值和样本量，未取得多副本环境明确待验



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D05-C01 | 两副本权限收窄 | 旧结果不得交付，记录传播时延 |
| D05-C02 | 通知丢失 | 敏感操作复核且旧值不能覆盖新策略 |
| D05-C03 | 撤权后下载 | 无受保护文件字节 |
| D05-C04 | 恢复授权 | 按最新范围重新计算，旧缓存不直接放行 |

**原包回归边界**　事务回滚不产生无效撤权，已提交撤权后的敏感交付为0。同问不同身份不串缓存，监听恢复不复活旧权限。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_d05_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_table_acl_end_to_end.py app/tests/integration/test_p0_08_c05.py app/tests/integration/test_p0_07_acceptance.py app/tests/integration/test_p0_07_v13_d05.py app/tests/integration/test_p0_07_v13_d05_timeline.py)
  for x in app/tests/{integration,unit}/test_v14_d05*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　timeline.csv、cache-recovery.md → D07。

**回退验证**　恢复隔离测试拓扑，清理本次命名空间，保留版本复核和审计。

在 Harness/changes/实际日期-v14-d05/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
