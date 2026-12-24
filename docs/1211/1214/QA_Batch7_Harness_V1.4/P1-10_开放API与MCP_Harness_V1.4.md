# P1-10 · 开放API与MCP｜第七批 Harness 增量任务书 V1.4

QA-System · 2026-12-19 · 开放平台牵头 · 待执行

**交付目标**　在现有服务上向获授权客户端提供只读问答和证据查询。用两个应用证明内部、REST、MCP 三条路径返回同一业务事实，并可独立撤销外部访问。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中独立执行 P1-10。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、测试规范及同主题变更。核对实际 HEAD 与 [本次基线 e7e1eeb0](https://github.com/sunql/QA/commit/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67)，保留用户改动。先建任务对照表，再按 T01～08 完成可执行部分。已有等价实现及有效证据直接复用，证据不足先复验，覆盖不足仅补测试。只有已复现的功能缺口才最小修改。逐项留存失败、修复、回归与恢复结果。

**开工顺序**　两包可以并行做源码核对、旧行为录制、契约、隔离测试及开关后的最小实现。正式联调采用已核验的 G1/G2 候选及前六批相关交付，尤其是 P1-08 的实际发布版本和角色策略，另核对 G3 相关回归证据。若候选与开发分支不同，先对齐差异，重跑受影响场景。未取得签署时继续独立项，标明真实阻塞。不得替代 G1/G2 签署或将模拟结果计入 G3。采购只做脱敏只读演示，禁止实际催交、发送、ERP 写回、生产变更、擅自推送及合并。

## 2. 代码定位与边界

**已具备，优先复验**　main.py 已挂载 /mcp/ 和合并 lifespan。McpAuthMiddleware 解析 Bearer 并管理当前用户上下文。mcp_server 已有 wiki_search、wiki_read 等工具，也注册了 wiki_update_dimension、wiki_update_community_topic。test_mcp_auth 与 test_mcp_server 已覆盖部分握手、身份及 Wiki 行为。保留现有挂载、会话、工具注册和合法内部能力。

**待核实**　用户鉴权不能单独证明客户端委托、应用清单限制和跨协议一致。查清哪些工具实际暴露给哪类主体，逐个记录发现、调用、撤权和审计证据。现有写工具的存在不代表已发现越权。不要另起 MCP 服务或将内部路由整组开放。

- [backend/app/main.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/main.py)
- [backend/app/api/mcp_auth.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/api/mcp_auth.py)
- [backend/app/services/mcp_server.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/services/mcp_server.py)
- [backend/app/services/agent_orchestration_run_service.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/services/agent_orchestration_run_service.py)
- [backend/app/services/agent_tool_config_registry.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/services/agent_tool_config_registry.py)
- [backend/app/api/v1/procurement_copilot.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/api/v1/procurement_copilot.py)
- [backend/app/api/v1/procurement_analytics.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/api/v1/procurement_analytics.py)
- [backend/app/tests/integration/test_mcp_auth.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/tests/integration/test_mcp_auth.py)
- [backend/app/tests/integration/test_mcp_server.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/tests/integration/test_mcp_server.py)

```bash
git status --short --branch
git rev-parse HEAD
git grep -nE 'McpAuthMiddleware|mcpCurrentUser|_resolveCurrentUserId|wiki_update_|tools/list|tools/call|client_id|delegation|appVersion|executionId' -- backend/app backend/scripts frontend/src Harness/changes | head -100
git ls-files backend/app/tests frontend/src | grep -Ei 'McpAuthMiddleware|mcpCurrentUser|_resolveCurrentUserId|wiki_update_|tools/list|tools/call|client_id|delegation|appVersion|executionId|p110'
```

**前置与顺序**　T01～02 先做。T03 接 P0-01 身份授权、P1-08 应用版本、P1-06 上下文，T04 与 T05 可并行，T06 接工具配置与审计，T07～08 需要 P1-09 已确认样本和真实双应用环境。无测试客户端时先做拒绝测试，不能用管理员令牌替代委托联调。

**建议映射，已有等价契约则沿用**　POST /api/v1/open/apps/{appId}/query ↔ app_query，GET /api/v1/open/apps/{appId}/runs/{runId}/evidence ↔ app_evidence。前者输入 question、受限 filters 和可选会话句柄，后者只查获准运行。响应复用 answer、结构化事实、引用定位、appVersion、executionId、runId、requestId。服务端绑定客户端与用户，禁止调用者指定任意用户、角色、工具地址、SQL 或未发布版本。失败统一归类为身份无效、范围不足、资源不可见、参数错误、限流、超时、依赖不可用，保留原 HTTP 状态与 MCP 协议错误的区别。

**两包交接**　ONT-06 维护采购真值、内部问答和证据样本，P1-10 复用同一份数据做 REST/MCP 对照，并从 P1-08 取得生产应用真值。内部演示无需等待外部接口。P1-10 维护客户端授权和协议适配，ONT-06 维护采购入口，不复制查询、检索、评分或权限引擎。共享缺陷归原模块修一次，两包关联同一变更和复测记录。共用文件先约定责任人，分支和数据库隔离。样本记录组织、用户别名、快照、时间、版本、问题、预期明细、聚合及引用，禁止保存凭据和真实敏感正文。

## 3. 执行清单

### P1-10.T01　R1 建立真实映射表

导出路由、OpenAPI、工具注册与实际 tools/list。按操作登记版本、输入输出、作用域、副作用、审计事件和内部服务。区分挂载 HTTP、stdio 与内部调用。

- [ ] **完成判据**　所有外部可见项有归属，写入、未知副作用及未批准项默认不开放。

### P1-10.T02　R1 统一错误与对照样本

先写契约测试和三端结果规范化器。以组织、业务行键、指标值、单位、证据版本和定位比较，忽略文案、顺序和随机标识。区分握手失败和工具业务拒绝。

- [ ] **完成判据**　缺一条引用、范围扩大或拒绝被包装为成功空集时测试必须失败。

### P1-10.T03　R2 实施委托授权

从可信凭据解析客户端、最终用户、受托应用与期限，计算客户端授权、受托范围、当前用户及应用资源交集。校验会话归属、停用、撤销和版本。调用、恢复、证据交付均重验。

- [ ] **完成判据**　篡改组织、跨应用运行号、已撤销的长连接均无法取数。审计可区分用户与客户端。

### P1-10.T04　R2 接入只读 REST

沿用已有依赖注入和领域服务。限制问题长度、筛选字段、分页与超时，按客户端和用户执行现有限流。响应只返回授权字段，证据下载重新鉴权。

- [ ] **完成判据**　两应用共用适配器，错误无内部堆栈与敏感信息。拒绝时无业务执行。

### P1-10.T05　R2 接入只读 MCP

复用 /mcp/ 的 streamable-http 和生命周期，按当前身份过滤发现结果，并在实际调用前独立校验。外部请求不得回退 stdio 环境身份。复用 REST 同一执行入口。

- [ ] **完成判据**　外部清单无两个 Wiki 写工具，直接点名也拒绝。保留原授权内部路径及原鉴权测试。

### P1-10.T06　R2 外部工具治理与追踪

区分入站客户端与出站连接器。对已批准只读连接器锁定工具、目标和版本，凭据按应用隔离，仅服务端按引用解析。禁用时失效缓存。记录授权决定、耗时、版本和关联标识。无批准目标时保持拒绝，使用隔离测试连接器。

- [ ] **完成判据**　未登记目标零调用，跨应用凭据不可用。请求、拒绝、超时与撤销均可查，报告无明文令牌。

### P1-10.T07　R3 三端联验

固定时间和数据快照。采购用下方 D1～D7；生产用同厂同期计划100、50与完成80、30的演练数据，合计110/150为73.33%，正式口径以业务签署为准。内部、真实 HTTP、真实 MCP 客户端各跑同题，重复撤权与跨应用用例。

- [ ] **完成判据**　逐题导出三端差异、独立真值与审计链。三端同错也判失败。模拟或进程内直调不能替代真实回执。

### P1-10.T08　R4 发布示例与回退演练

按仓库锁定依赖提供可运行的 REST 和 MCP 客户端示例，从环境读取测试凭据，演示初始化、查询、取证和错误处理。先停单个客户端，再停目标工具版本，分别复测内部和其他客户端。

- [ ] **完成判据**　提供启动命令、脱敏回执、审计检索步骤及恢复前后对照。恢复配置不复活已撤销凭据。

## 4. 验收矩阵

| 编号 | 输入与操作 | 预期与断言 | 状态 |
|---|---|---|---|
| P1-10.C01 | 无凭据和过期凭据分别访问 REST 与 /mcp/ | 按既有协议拒绝，未启动领域执行 | 待验证 |
| P1-10.C02 | 有效客户端缺最终用户或委托已过期 | 拒绝，不回退服务账号 | 待验证 |
| P1-10.C03 | A 用户请求 B 或伪造角色 | 无 B 行、汇总和证据 | 待验证 |
| P1-10.C04 | 采购身份访问生产应用或交换 runId | 拒绝且不泄露资源存在性 | 待验证 |
| P1-10.C05 | 外部 tools/list 再直接调用两个 Wiki 写工具 | 不可见且不可执行，写入数为零 | 待验证 |
| P1-10.C06 | 同题三端询问 A 逾期和供应商甲 | 2行60件及1行30件，明细与有效条款一致 | 待验证 |
| P1-10.C07 | 生产双行及零总计划 | 演练值73.33%，零分母按确认规则返回无数据 | 待验证 |
| P1-10.C08 | 证据失权后按旧句柄查询 | 无原文、链接和缓存片段 | 待验证 |
| P1-10.C09 | 保持 MCP 会话并撤销客户端，再发 REST | 下一次两端调用均被拒，审计可查 | 待验证 |
| P1-10.C10 | 未批准连接器、错用凭据、禁用工具 | 无越界调用，缓存不绕过禁用 | 待验证 |
| P1-10.C11 | 非法参数、超限和依赖超时 | 分类可区分，不返回伪造事实或重复业务执行 | 待验证 |
| P1-10.C12 | 停客户端甲并回退工具版本 | 乙的无关能力及内部问答正常，旧令牌不恢复 | 待验证 |

### 采购联验夹具

以下为演示验收数据，正式测试由采购负责人确认。固定工厂当地日期 2026-12-14，按日比较。有效未关闭行的未交数量取订单数量减净收货数量，最低为 0。净收货扣减冲销，先按来源、组织、订单号、行号汇总，再关联订单行。承诺日期早于当天且未交大于 0 才算逾期。无日期单列异常，关闭行排除。不同单位不直接加总。

| 样本 | 组织 / 订单行 | 供应商 | 承诺日 | 订单量（件） | 收货（件） | 预期 |
|---|---|---|---|---:|---|---|
| D1 | A / PO01-10 | 甲 | 12-13 | 100 | 40、30 | 逾期 1 行，未交 30 |
| D2 | A / PO01-20 | 甲 | 12-14 | 50 | 10 | 未交 40，今天不逾期 |
| D3 | A / PO02-10 | 乙 | 12-12 | 60 | 60 | 已交齐 |
| D4 | A / PO03-10 | 乙 | 空 | 20 | 0 | 日期异常，不计逾期 |
| D5 | B / PO01-10 | 甲 | 12-12 | 100 | 20 | 逾期 1 行，未交 80；A 账号不可见 |
| D6 | A / PO04-10 | 乙 | 12-11 | 80 | 60、冲销 10 | 逾期 1 行，未交 30 |
| D7 | A / PO05-10 | 乙 | 12-10 | 20 | 0 | 已关闭，排除 |

**核对结果。** A 组织逾期 2 行共 60 件，仅供应商甲时为 1 行 30 件。A、B 均获授权时为 3 行 140 件。比较逾期未交数，不能将未到期或缺交期的数量混入。

D1～D7 仅用于可销毁测试环境。映射 2026-12 的本地日期并固定时钟，禁止修改生产时钟。若现有绑定无法表示跨组织键、关闭或冲销，登记差异、保持歧义数据不可操作，不得改预期迁就实现。

## 5. 起始回归与补测

从仓库根目录运行。先核对测试、应用和 Alembic 的实际目标为独立可销毁的 PostgreSQL，使用脱敏夹具，同库串行。不能用 SQLite 或模拟服务替代真实集成。若环境未就绪，继续静态分析和隔离单测，并提供缺失依赖与复跑入口。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_mcp_auth.py app/tests/integration/test_mcp_server.py app/tests/unit/test_v13_a02_execution_context.py app/tests/unit/test_agent_runtime_service.py)
  shopt -s nullglob
  for x in app/tests/{unit,integration}/test_v14_p110*.py; do
    suites+=("$x")
  done
  for x in "${suites[@]}"; do test -f "$x"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

以上仅是起始回归。若已有套件移动则改成实际路径。补测优先扩展已有测试，新增可用 test_v14_p110_*.py。每个 C 编号都要绑定真实测试节点，另跑受影响旧套件。记录退出码、收集及通过数、跳过原因、替身、依赖版本与报告。保持项目原覆盖率门槛，不用空集、重试覆盖失败或调低标准。新增 integration 测试文件须在归档声明“需重算基线”，交 B03 在当批全部合入后统一重算一次。两个包不能各自改分片清单。


## 6. 交付、回退与交接

**专项交付**　归档 REST 与 MCP 映射、作用域及错误表、可执行 SDK 示例、双应用三端结果和审计索引。另附真实服务启动参数与依赖版本、隔离环境标识和客户端退出码。交 G4 负责人，与 P1-08 双应用恢复记录合并判定。

**回退**　关闭目标外部授权与工具版本，终止相关会话并失效缓存。复核内部入口、其他应用及健康检查。若出现越权立即保持关闭，保留脱敏审计，不通过关闭全站鉴权恢复。

同主题优先续写，否则归档至 `Harness/changes/<日期>-v14-p110/`。baseline.md 记录 HEAD 与复用判断，design.md 记录契约、配置与迁移决定，tasks.md 对应 T/C 编号，verification.md 保存命令与证据路径，rollback.md 保存恢复前后对账，summary.md 分列已复用、仅补测、实际修改、真实阻塞与后续负责包。涉及迁移须核实唯一 head、旧数据兼容、升级和恢复。最终分别报告可交接、可验收、可启用三项结论。

G4 交接只提交本包证据，REST/MCP 对照和采购只读演示由第七批 P1-10、ONT-06 完成。涉及问答回放时使用 P1-09 的同一批 300 道已确认样本，记录模型、提示词、权限、数据、知识及语义版本。按适用子集计分，报告样本 ID、分母、失败和未覆盖范围。注入错误口径、过时引用、权限失败验证退化检测与阻断。任何越权或重复业务副作用均阻断相关放行。G5 的 500 题（含 100 道融合题）、退化裁决、版本回退和恢复演练留在原评测包。
