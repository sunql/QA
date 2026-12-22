# INT-05｜开放 REST/MCP 真实授权与调用 · P0

QA-System · V1.5.1 ｜ D_平台与运营 ｜ 第 1 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 INT-05，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | #273 已接 AiApplicationDelegationResolver。默认 UnboundOpenApiDomainPort 返回 503 |
| 立即开始 | 先核实际依赖注入，再补只读端口。用 tools/list 与 tools/call 核实工具可见且可执行 |
| 真实联调所需 | INT-04 真实应用、可信委托、P1-06 与授权客户端 |
| 交接方向 | 交G4双应用三端回执，OPS-02 取接入状态 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/open_api_delegation.py) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/api/v1/open_api.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/api/v1/open_api.py)
- main · [backend/app/services/external_tool_governance.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/external_tool_governance.py)
- main · [backend/app/services/mcp_external_guard.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/mcp_external_guard.py)
- main · [backend/app/services/mcp_server.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/mcp_server.py)
- main · [backend/app/services/open_api_adapter.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/open_api_adapter.py)
- main · [backend/app/services/open_api_registry.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/open_api_registry.py)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'open_api|open_api_adapter|open_api_registry|mcp_external_guard|mcp_server|external_tool_governance|int_05|INT-05' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　沿用 #267 的 REST 路由、MCP 挂载、错误映射和只读守卫。先做测试客户端与拒绝验证，成功路径等 INT-04 的已发布应用、P0-01 身份、P1-06 上下文和真实授权测试环境。

**建设顺序**　① 复用 #273 委托解析，给获准客户端绑定受控的只读业务执行端口，未配置时保留默认拒绝。② 对客户端、委托范围、用户当前权限及应用清单取交集。发现、执行、恢复及证据交付均重验。③ 核实 app_query、app_evidence 的实际工具注册及授权路由，缺失才补。④ 每个应用分别走内部、REST、MCP，使用相同快照对照独立业务真值。⑤ 拆分入站客户端与出站连接器，出站只允许批准目标并隔离凭据；无目标时保持关闭。

**验收与交付**　两应用三端的行键、指标、单位、引用版本和拒绝语义一致。客户端撤销后的下一次请求含存量 MCP 会话均拒绝，写工具不可见且直接调用失败。停一个客户端不影响其他客户端和内部入口。交付可执行 SDK 样例、脱敏回执、审计索引、跨应用拒绝及恢复对账。缺真实回执不能用桩服务代签。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。已确认 C1 关闭，C2 保持限制。采购正例使用具备状态字段的隔离数据。生产缺状态应保持 422 BINDING_MISSING_STATUS 或 ONT-04 的 503 UNAVAILABLE，禁止以假状态放行。

### INT-05.Δ　首项差异验证

- [ ] 追踪 getOpenApiDomainPort 与依赖覆盖，复用委托解析，先验证拒绝再绑定获准只读服务。
- [ ] 分别用无权、已授权未绑定及已授权已绑定身份调用同一应用。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### INT-05.T01　建立差异表

- [ ] 对照 已挂载 REST/MCP、错误协议及只读守卫，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### INT-05.T02　对比注册表、实际发现结果和开放路由

- [ ] 对比注册表、实际发现结果和开放路由。先固定“未配委托或领域端口”的输入与断言，再补缺口。
- [ ] 完成条件为默认拒绝，不能把403或503记为联调成功。记录实际测试节点、前后差异和受影响的旧入口。

### INT-05.T03　复用委托解析并接通应用执行端口

- [ ] 复用委托解析并接通应用执行端口，服务端取权限交集。先固定“应用A访问生产运行号、冒用组织”的输入与断言，再补缺口。
- [ ] 完成条件为拒绝且不泄露存在性，无管理员兜底。记录实际测试节点、前后差异和受影响的旧入口。

### INT-05.T04　复用统一业务服务接app_query与app_evidence

- [ ] 复用统一业务服务接app_query与app_evidence。先固定“采购和生产分别跑内部、REST、MCP”的输入与断言，再补缺口。
- [ ] 完成条件为六组结果独立核对业务真值和版本，拒绝语义一致。记录实际测试节点、前后差异和受影响的旧入口。

### INT-05.T05　过滤外部发现并在调用和取证时重验

- [ ] 过滤外部发现并在调用和取证时重验。先固定“点名Wiki写工具、存量会话中撤销客户端”的输入与断言，再补缺口。
- [ ] 完成条件为工具不可见不可调，下一次访问被拒绝。记录实际测试节点、前后差异和受影响的旧入口。

### INT-05.T06　锁定连接器审批目标、版本与凭据引用

- [ ] 锁定连接器审批目标、版本与凭据引用。先固定“未批准目标、跨应用凭据、已禁用连接器”的输入与断言，再补缺口。
- [ ] 完成条件为外部调用为零，审计无秘密，未获准状态保持关闭。记录实际测试节点、前后差异和受影响的旧入口。

### INT-05.T07　跨模块联验

- [ ] 执行SDK示例后停用客户端甲。验证客户端乙和内网正常，已撤凭据不复活，真实回执可查。提供可复查的输入、原始结果与证据路径。交G4双应用三端回执，OPS-02 取接入状态。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### INT-05.T08　恢复和交付

- [ ] 撤单客户端及目标工具版本，终止相关会话，内网能力保持独立。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| INT-05.C01 | T02 | 未配委托或领域端口 | 默认拒绝，不能把403或503记为联调成功 | 待验证 |
| INT-05.C02 | T03 | 应用A访问生产运行号、冒用组织 | 拒绝且不泄露存在性，无管理员兜底 | 待验证 |
| INT-05.C03 | T04 | 采购和生产分别跑内部、REST、MCP | 六组结果独立核对业务真值和版本，拒绝语义一致 | 待验证 |
| INT-05.C04 | T05 | 点名Wiki写工具、存量会话中撤销客户端 | 工具不可见不可调，下一次访问被拒绝 | 待验证 |
| INT-05.C05 | T06 | 未批准目标、跨应用凭据、已禁用连接器 | 外部调用为零，审计无秘密，未获准状态保持关闭 | 待验证 |
| INT-05.C06 | T07 | 执行SDK示例后停用客户端甲 | 客户端乙和内网正常，已撤凭据不复活，真实回执可查 | 待验证 |
| INT-05.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| INT-05.C08 | T08 | 撤单客户端及目标工具版本，终止相关会话，内网能力保持独立 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| INT-05.C09 | Δ | 分别用无权、已授权未绑定及已授权已绑定身份调用同一应用 | 先鉴权，未绑定返回 503，已绑定结果与内部真值一致，撤权后不可取证 | 待验证 |

**关口对照**　仅交付本包责任范围内的证据，总控统一判定。

| 关口 | 牵头与必须提交的证据 | 通过条件 |
|---|---|---|
| G4 双应用与开放接口 | A、D 共同交付，采购、生产分别确认 | 应用独立发布与恢复、权限交集、两应用三端真值、凭据撤销、版本回退均通过，采购保持零业务写入和零外发 |

### 复现用例数据

**采购**　固定工厂当地日期 2026-12-14，单位为件。按来源、组织、订单号和行号先汇总净收货，冲销扣减；未交量为订单量减净收货，最低为 0。承诺日早于当天、未关闭且未交大于 0 才算逾期。缺日期单列，不同单位不直接相加。

| 样本 | 组织与订单行 | 供应商 | 承诺日 | 订购与收货 | 正确处理 |
|---|---|---|---|---|---|
| D1 | A / PO01-10 | 甲 | 12-13 | 100，收40和30 | 逾期30 |
| D2 | A / PO01-20 | 甲 | 12-14 | 50，收10 | 今天到期，不逾期 |
| D3 | A / PO02-10 | 乙 | 12-12 | 60，收60 | 已结清 |
| D4 | A / PO03-10 | 乙 | 无 | 20，收0 | 缺日期异常 |
| D5 | B / PO01-10 | 甲 | 12-12 | 100，收20 | 逾期80，A 不可见 |
| D6 | A / PO04-10 | 乙 | 12-11 | 80，收60，冲销10 | 逾期30 |
| D7 | A / PO05-10 | 乙 | 12-10 | 20，收0 | 已关闭，排除 |

验收顺序为 A 共 2 行 60 件，追问甲为 1 行 30 件，重置筛选并扩大至授权 A+B 为 3 行 140 件。同日 D1 再收 30 后，A 只剩 D6 的 30 件。单独恢复夹具后撤 B，重新交付不得泄露旧 140 件。另测等量调整但行级结果改变，防止仅凭总量判定缓存有效。

**生产**　同期间、同工厂、同单位两行计划分别为 100、50，完成 80、30。演练按合计完成量除以合计计划量，110/150 = 73.33%，不能简单平均行比例。零总计划显示无数据，跨期记录排除。该口径为演练假设，正式采用前由生产负责人核定超产、零计划、返工、单位和时区规则。

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。缺失节点必须列出，不得静默通过。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/integration/test_mcp_auth.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_mcp_auth.py)
- main · [backend/app/tests/integration/test_v14_p110_external_tools.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_p110_external_tools.py)
- main · [backend/app/tests/integration/test_v14_p110_open_api_mcp.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_p110_open_api_mcp.py)
- main · [backend/app/tests/unit/test_v14_p110_external_tools.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_p110_external_tools.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_mcp_auth.py app/tests/integration/test_v14_p110_external_tools.py app/tests/integration/test_v14_p110_open_api_mcp.py app/tests/unit/test_v14_p110_external_tools.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_int_05*.py; do suites+=("$f"); done
  test "${#suites[@]}" -gt 0
  for f in "${suites[@]}"; do test -f "$f"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-int-05/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　撤单客户端及目标工具版本，终止相关会话，内网能力保持独立。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　交G4双应用三端回执，OPS-02 取接入状态。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
