# OPS-02｜服务健康、容量与恢复监控 · P1

QA-System · V1.5.1 ｜ D_平台与运营 ｜ 第 2 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 OPS-02，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | 已有状态、队列和耗时面板 |
| 立即开始 | 补容量趋势、告警、恢复验证与事件追溯 |
| 真实联调所需 | INT-08 性能记录、服务清单、D 当前租约语义 |
| 交接方向 | 发布负责人接收告警与恢复手册 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/OpsDashboardPage.tsx) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/main.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/main.py)
- main · [backend/app/services/agent_orchestration_store.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/agent_orchestration_store.py)
- main · [backend/app/services/embedding_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/embedding_service.py)
- main · [frontend/src/pages/OpsDashboardPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/OpsDashboardPage.tsx)
- main · [frontend/src/pages/ServiceStatusPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/ServiceStatusPage.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'ServiceStatusPage|OpsDashboardPage|main|agent_orchestration_store|embedding_service|ops_02|OPS-02' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　在 ServiceStatusPage、OpsDashboardPage、既有健康检查和任务日志上增量建设。先完成功能差异表，性能对照引用 INT-08，后台任务复用租约和心跳。

**建设顺序**　覆盖 PG、Milvus、MinIO、可选 Neo4j、外部数据源、LLM、Embedding、文档队列、索引延迟、后台任务、备份、迁移及服务版本。区分未配置、停用、未知、异常和正常。按服务展示最近成功时间、处置建议和恢复记录。支持告警去重与恢复通知，外发渠道仅在获准后启用。

**验收与交付**　在隔离环境模拟超时、探针中断、队列积压、过期备份及恢复。未知状态不显示正常，可选组件停用不误判全站故障。告警无密码、连接串和敏感正文，恢复通知不重复。交付探针清单、阈值来源、故障演练和运维步骤。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。

### OPS-02.Δ　首项差异验证

- [ ] 逐服务核实心跳、最后采样时间、积压及恢复事件来源。
- [ ] 停止隔离采样后再恢复并重复上报。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### OPS-02.T01　建立差异表

- [ ] 对照 既有健康检查、心跳、状态与用量页，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### OPS-02.T02　为每项探针登记来源、时限、最后成功与责任人

- [ ] 为每项探针登记来源、时限、最后成功与责任人。先固定“未配置Neo4j、主动停用及超时”的输入与断言，再补缺口。
- [ ] 完成条件为状态可区分，可选组件不误判全站故障。记录实际测试节点、前后差异和受影响的旧入口。

### OPS-02.T03　复用现有连接检查并限制并发及超时

- [ ] 复用现有连接检查并限制并发及超时。先固定“隔离环境阻断单项探针”的输入与断言，再补缺口。
- [ ] 完成条件为仅目标降级，其他组件仍更新，响应无连接串。记录实际测试节点、前后差异和受影响的旧入口。

### OPS-02.T04　接入队列、索引、任务心跳与租约

- [ ] 接入队列、索引、任务心跳与租约。先固定“积压、过期心跳与活跃执行同时存在”的输入与断言，再补缺口。
- [ ] 完成条件为定位积压和过期项，监控不擅自重领任务。记录实际测试节点、前后差异和受影响的旧入口。

### OPS-02.T05　核对备份时间、恢复记录、迁移版本与构建版本

- [ ] 核对备份时间、恢复记录、迁移版本与构建版本。先固定“过期备份及版本偏差”的输入与断言，再补缺口。
- [ ] 完成条件为提示对应处置，不能把有备份等同恢复成功。记录实际测试节点、前后差异和受影响的旧入口。

### OPS-02.T06　按组件和故障周期去重

- [ ] 按组件和故障周期去重，恢复后关闭。先固定“连续三次异常后恢复两次”的输入与断言，再补缺口。
- [ ] 完成条件为一个故障周期与一次恢复，未批准外发为零。记录实际测试节点、前后差异和受影响的旧入口。

### OPS-02.T07　跨模块联验

- [ ] 检查页面刷新与历史探针过期。验证失联显示未知或陈旧，不能继续显示实时正常。提供可复查的输入、原始结果与证据路径。发布负责人接收告警与恢复手册。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### OPS-02.T08　恢复和交付

- [ ] 停新轮询与通知，保留原健康端点、任务队列及历史审计。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| OPS-02.C01 | T02 | 未配置Neo4j、主动停用及超时 | 状态可区分，可选组件不误判全站故障 | 待验证 |
| OPS-02.C02 | T03 | 隔离环境阻断单项探针 | 仅目标降级，其他组件仍更新，响应无连接串 | 待验证 |
| OPS-02.C03 | T04 | 积压、过期心跳与活跃执行同时存在 | 定位积压和过期项，监控不擅自重领任务 | 待验证 |
| OPS-02.C04 | T05 | 过期备份及版本偏差 | 提示对应处置，不能把有备份等同恢复成功 | 待验证 |
| OPS-02.C05 | T06 | 连续三次异常后恢复两次 | 一个故障周期与一次恢复，未批准外发为零 | 待验证 |
| OPS-02.C06 | T07 | 检查页面刷新与历史探针过期 | 失联显示未知或陈旧，不能继续显示实时正常 | 待验证 |
| OPS-02.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| OPS-02.C08 | T08 | 停新轮询与通知，保留原健康端点、任务队列及历史审计 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| OPS-02.C09 | Δ | 停止隔离采样后再恢复并重复上报 | 采样过期显示未知或过期，恢复只关闭对应事件，不把缺数据当健康 | 待验证 |

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。缺失节点必须列出，不得静默通过。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/unit/test_v14_b05_three_rounds.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_b05_three_rounds.py)
- main · [backend/app/tests/unit/test_v14_d04_usage_gap.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_d04_usage_gap.py)
- main · [backend/app/tests/unit/test_v14_p106_contract.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_p106_contract.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_v14_b05_three_rounds.py app/tests/unit/test_v14_d04_usage_gap.py app/tests/unit/test_v14_p106_contract.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_ops_02*.py; do suites+=("$f"); done
  test "${#suites[@]}" -gt 0
  for f in "${suites[@]}"; do test -f "$f"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

前端沿用当前页面与请求封装，分页按现有规范。以下为建议新增测试名，已覆盖时替换为真实路径。验证空态、超时、错误重试、长文本、键盘、窄屏、中英文、失权及旧深链，留脱敏截图与实际响应。先确认依赖与测试服务。

```bash
(
  set -e
  cd frontend
  npm run test -- src/pages/__tests__/v15_ops_02.test.tsx
  npm run build
  npm run test:e2e -- e2e/v15_ops_02.spec.ts
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-ops-02/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　停新轮询与通知，保留原健康端点、任务队列及历史审计。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　发布负责人接收告警与恢复手册。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
