# A02 · Chat编排真实绑定与回退

QA-System　｜　Harness V1.4　｜　W1–2　｜　P1-01

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 #229 执行上下文、幂等、取消及七场景回放。已有 Chat、Agent、API 执行号不得另建。

**协作与依赖**　仅本包修改 chat_service.py 主编排。先跑旧事件基线，联调消费 A01、A03、D04，A05 只调用入口。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/api/v1/chat.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/chat.py)
- [backend/app/domain/schemas.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/domain/schemas.py)
- [backend/app/services/chat_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/chat_service.py)
- [docs/1211/1214/P1-01/chat-event-baseline.json](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/docs/1211/1214/P1-01/chat-event-baseline.json)
- [backend/app/services/agent_orchestration_runner.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/agent_orchestration_runner.py)
- [backend/app/services/evidence_record_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/evidence_record_service.py)
- [backend/app/services/retrieval_execution_port.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/retrieval_execution_port.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'RetrievalPort|executionId|buildDocumentContextResult' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **A02.01**　沿同步、流式、Agent、直接 API 追踪实际注入的 RetrievalPort，实现缺失接线。区分计划与回答检索，记录每阶段次数
- [ ] **A02.02**　绑定同一父执行号、独立步骤号、调用尝试和证据。比对真实模型请求与计量，不把重试当新问答
- [ ] **A02.03**　对照旧事件顺序、错误、引用和落库次数，增加断连、取消后迟到响应与重复请求，检查业务写入
- [ ] **A02.04**　在隔离环境逐个切回，记录入口、版本、恢复耗时和残余缓存。新旧路径不得双写



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| A02-C01 | 同请求并发重放 | 只有一次逻辑回答落库，计量按实际调用 |
| A02-C02 | 流式客户端提前断开 | 停止后继工作且无成功尾事件 |
| A02-C03 | 四入口独立运行 | 执行号可贯通检索、证据和用量 |
| A02-C04 | 候选超时切回 | 旧入口可用且没有重复消息 |

**原包回归边界**　同步、流式、Agent、直调 API 各自对外执行号与其持久化记录一致。断流取消无后续工具调用，重复请求无重复消息与业务写入。依赖变更后续问重新核权，旧客户端可以忽略新增字段。开关关闭回到旧事件顺序，保留计量和权限检查。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_a02_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_p101_chat_event_baseline.py app/tests/integration/test_p103_dependency_contract.py app/tests/integration/test_v13_a02_p101_contracts.py app/tests/integration/test_v13_a02_shadow_replay.py app/tests/unit/test_v13_a02_execution_context.py)
  for x in app/tests/{integration,unit}/test_v14_a02*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　event-contract.md、shadow-diff.jsonl、persist-count.csv → A03/A05，后续 P1-04/06。同步给 D10 提供 V28、V32 的实际行为、源码定位及回归结果。

**回退验证**　恢复前一适配器和独立开关，禁止覆盖原执行记录。

在 Harness/changes/实际日期-v14-a02/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
