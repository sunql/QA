# R16 应用运行时规则实际执行核验 · 总结（summary.md）

**V1.5.2 · 第三批增补 · A 线 · P0 · 2026-12-27**
分支 `feat/v152-r16`（基线 `origin/main` = `fe2fe77e`）· 迁移 head `0233` · **零迁移** · 无新增开关

---

## 1. 一句话结论

**应用运行时现在会按锁定清单的 `rules.items[{code, version}]` 精确载入规则版本，
调用 B2 既有求值器一次，让确定性结论参与行筛选与汇总**，并在结果/运行契约/运行记录中
留下可追到具体规则版本的追踪（`ruleCode/ruleVersion/ruleDigest/factsDigest/命中分支/行键/结论`）；
**无新 DSL / 并行引擎，模型不替代裁决**；规则无法执行（退役/过期/未生效/定义摘要不一致/定义非法/
映射未批准/多规则组合）一律 **409 fail closed**，不输出假正常数；无规则应用行为不变。

| 判断 | 结论 |
|---|---|
| **可合并** | ✅ 是（新增 1 个后端模块 + 2 处生产改动 + 测试落既有文件；**零迁移 / 零新增路由 / 零新增测试文件 / 零前端改动**） |
| **可联调** | ✅ 是（隔离 PG + 真实 API/REST/MCP 链路；证据见 `deliverables/`） |
| **可验收** | ⚠️ **部分**：C01–C09 隔离验收全部通过；**真实浏览器 UI / 真实 MCP 部署 / R13 最终规则与 R15 语义版 / 真实模型**待验（责任人与复跑条件见 `verification.md` §4） |
| **可启用** | ❌ **否** —— 本包未改默认开关、未部署生产、未代签 G1–G5 |

---

## 2. 已复用（不重写）

| 复用项 | 来源 |
|---|---|
| 规则引用判定闸（PUBLISHED + UTC 当日左闭右开） | `ai_application_rule_guard.py`（#329） |
| 清单 `rules` 分区与发布/设计器校验 | `ai_application_manifest.py` / `ai_application_designer_build.py` |
| B2 决策表求值器 / 解析 / 摘要 / 采购事实装配 | `business_rule/rule_evaluator.py`、`rule_model.py`、`procurement_rules.py`、`rule_catalog_service.py` |
| 运行编排（解析/会话/统一与直查/缓存/答案/证据/契约） | `ai_application_runtime.py`、`ai_application_query.py`、`ai_application_unified_adapter.py`、`ai_application_result_adapter.py` |
| 会话/运行/证据/恢复/权限 | `ai_application_runtime.py`、`test_v152_app02_entry.py` |
| 开放面 REST/MCP 同一只读适配器 | `open_api_adapter.py`、`open_api_domain_port.py`、`mcp_app_tools.py` |

## 3. 最小差异

| # | 变更 | 为什么 |
|---|---|---|
| 1 | 新增 `backend/app/services/ai_application_rule_execution.py` | 运行时规则执行唯一入口：锁定版本精确载入 + 摘要校验 + 授权事实装配 + 调用既有求值器一次 + 确定性筛选汇总 + trace；失败 409 |
| 2 | `ai_application_runtime.py::runQuery` 在基础结果后调用 `applyApplicationRules(..., filters=filters)` | 补齐 A4-L1 执行断点；缓存命中同样复验/求值（不绕过 fail closed） |
| 3 | `ai_application_result_adapter.py` 契约补 `ruleCode/ruleVersion/ruleDigest/ruleFactsDigest` | 契约可追到具体规则版本与输入摘要；历史运行显式 `null` |
| 4 | 既有测试文件补用例（不改其它断言，特征测试按 R16 目标改写） | 覆盖 C03–C08 正反例；不新增 integration 文件避免 CI 分片轮转 |

> ⚠️ **未改**：清单模型、B2 规则语义与求值器、路由、开关、迁移、前端、A/C/D 线契约。

## 4. 行为变更登记（发布负责人须知）

| 变更 | 影响面 | 处置 |
|---|---|---|
| 清单含 `rules.items` 的应用在运行时**执行**规则 | 采购规则应用结果由规则结论筛选/汇总；V1 正式模板结论与既有口径一致（A=60 不变）；无规则应用不变 | **R16 目标**；隔离验证 V1=60 / V2(演练)=100 / 无规则=60 |
| `runContract` 新增 4 个加性字段 | 响应体略增；旧消费方忽略未知键；历史运行 `null` | 前端 `AiApplicationRunContract` 有索引签名，无需改动 |
| 规则失败（定义损坏/摘要不一致/映射未批准/多规则）新增 409 原因码 | 仅引用规则的应用；默认关开关下生产无此类应用（`rules` 分区新增于 #329） | fail closed；契约决策待办见 `deliverables/contract-decision-todo.md` |
| 缓存命中仍执行规则求值 | 每请求多一次规则行读取 + 事实装配/求值（数据集规模小） | 换取 fail closed 与定义摘要复验；后续可加编译缓存（登记） |

## 5. 测试结论

| 项 | 结果 |
|---|---|
| 后端定向（`test_v152_app_01_l1_joint.py` 15 例 + `test_v15_int_04_contract.py` 12 例） | **27 passed / 0 failed**，退出码 **0**（33.11s；独立测试库 + 完整 API 链路 + 锁） |
| 后端全量回归（8 个文件，含上列 2 文件） | **104 passed / 0 failed**，退出码 **0**（126.93s；含 designer_publish / app02_entry / int04_apps / int05 three_ends / int05 open_api_mcp / designer_unit） |
| 改前基线 | 26 passed / 0 failed，退出码 0 |
| `ruff check`（5 个改动文件） | **All checks passed!**，退出码 **0** |
| 前端目标 specs（3 文件，未改前端） | **44 passed**，退出码 **0**（含迟到回包作废/撤权清理/规则不可选） |
| 前端 `npm run build` | 退出码 **0**（tsc -b && vite build；仅既有 chunk 大小提示） |
| 新增测试文件 | **0**（节点变更：1 改名 + 11 新增 ⇒ 交 B5，见 `verification.md` §6） |
| 迁移 / 路由 / 开关 / 前端改动 | **0** |

> 中间一次同命令运行有 1 failed：仅 C07 证据捕获在 `expire_all()` 后读 ORM 属性触发 `MissingGreenlet`（功能断言此前全部通过）；修复后定向 27 passed、全量 104 passed，退出码均 0。

## 6. 评审处置

| 来源 | 级别 | 发现 | 处置 |
|---|---|---|---|
| 代码评审 | HIGH | 直查缓存命中跳过规则复验/求值（定义损坏可返回旧 200） | ✅ 已修：缓存只存规则前基础结果，规则每次请求执行；损坏用例在缓存命中下 409 `RULE_DIGEST_MISMATCH` |
| 代码评审 | MEDIUM | 多单位汇总无真实数据覆盖 | ✅ 已补 `test_c04_ruleSummaryMultiUnit_doesNotSumDifferentUnits` |
| 代码评审 | LOW | `organizationCodes` 空值回落；私有助手复用；测试文件 >800 行 | ✅ 组织求交无回落；私有助手与既有 `unified_adapter` 同模式（登记）；测试文件大小因不新增 integration 文件（登记交 B5） |
| 安全评审 | MEDIUM | M1 缓存命中跳过定义复验（同上已修）；M2 `_RESULT_CACHE` 无 TTL（既有机制） | ✅ M1 已修；M2 风险登记（后续包加 TTL/上限，本包不改全局缓存） |
| 安全评审 | LOW | 组织/筛选 fail-open、摘要不一致、poNo/poLine 事实缺失、payload 键冲突、错误详情过大、多规则无用例 | ✅ 组织∩授权、filters 以请求为准且缺失 409、`digestOf` 校验、事实提升 poNo/poLine、复合键 `(org,rowKey)`、错误详情仅回原因码/码列表、补多规则 409 用例 + 409 无 traceback 断言 |
| 安全评审 | LOW | 规则可覆盖权威口径（V2 演练依赖）；规则规模无上限（B2 既有） | 登记风险与四眼前提；B2 治理项入契约决策待办 |
| 安全评审 | CRITICAL/HIGH | — | **无** |

## 7. 交接件与接收方（交 R18）

| 交付物 | 路径 | 接收方 | 回执 |
|---|---|---|---|
| 六件套 | `Harness/changes/2026-12-27-v152-r16/{baseline,design,tasks,verification,rollback,summary}.md` | R18 / D | ⏳ 待收 |
| 运行追踪 | `deliverables/runtime-trace.csv`、`deliverables/run-sample.json` | R18 | ⏳ 待收 |
| 对照记录 | `deliverables/rule-ab.csv` | R18 / 业务 | ⏳ 待收 |
| 两应用三端六份回执 | `deliverables/receipts.csv` + `deliverables/receipts/*.md` | R18 / D | ⏳ 待收 |
| 调用图 | `deliverables/call-graph.md` | R18 | ⏳ 待收 |
| 契约决策待办 | `deliverables/contract-decision-todo.md` | 业务 / B2 / A4 | ⏳ 待收 |
| 原始脱敏证据 | `deliverables/evidence/*.json` | R18（可复跑） | — |

**R18 可直接定位原始记录**：证据 JSON 内含 `sessionId/runId/executionId/ruleVersion/factsDigest/rowKeys`；
测试节点见 `verification.md` §3；复跑命令见 §2。

## 8. 剩余阻塞与复跑条件

| 阻塞项 | 责任人 | 复跑条件 |
|---|---|---|
| 真实浏览器 UI 走查（/home → 采购/生产应用，真实登录不拦 HTTP） | 发布负责人 / A6 | 隔离部署环境 + 真实只读数据集 + 真实账号；按 `deliverables/runtime-trace.csv` 操作并留截图/网络记录 |
| 真实 MCP 部署环境（外部客户端连 `/mcp/`） | 环境方 / A3 | 隔离部署 + 已批准 MCP 客户端 + 真实 Bearer；对照收据升级为部署态字段级回执（本包已在 ASGI 测试链路验证真实 JSON-RPC+Bearer+DB） |
| R13 最终业务批准规则版本 / R15 有效语义发布版 | C4（R13）/ C1（R15） | 交付后同输入同 SHA 复跑 C03/C05/C07 对照（替换隔离测试发布版） |
| 真实模型答案叙述 | 环境方 / A4 | 配真实模型后复跑；确定性结果与规则追踪不得变化 |
| 生产启用 / G1–G5 签认 | 发布负责人 / 业务 | 明确授权后另行发布；本包不代签 |
| 业务签认正式口径 V1 | 业务负责人 | 签认 V1 正式规则版本；V2 仅演练不进入正式口径 |

## 9. 归档索引

| 文件 | 内容 |
|---|---|
| `baseline.md` | T01 基线、复用、缺口、首处不符、边界 |
| `design.md` | 调用图、三态、规则语义、错误语义、缓存、契约决策待办、风险 |
| `tasks.md` | T01–T08 落点 + 改动清单 + 评审处置摘要 |
| `verification.md` | 命令/退出码/用例数、C01–C09 逐条、待验清单、B5 节点变更 |
| `rollback.md` | 回退触发、整包/单点回退、数据保留、恢复与必跑 |
| `summary.md` | 本文件 |
| `deliverables/` | runtime-trace.csv / rule-ab.csv / receipts.csv + 六份回执 / run-sample.json / call-graph.md / contract-decision-todo.md / evidence/*.json |
