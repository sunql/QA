# 变更：2026-12-27-v152-int-04（V1.5.2 第 1 批 · A1 INT-04 双应用真实数据与统一响应）

- **日期**：2026-12-27
- **分支 / worktree**：`feat/v152-a1` @ `.worktrees/v152-a1`（基线 `origin/main` `31f910ee`）
- **代码提交**：`886e6f13`（`feat(int04): 运行结果适配层与统一响应契约（显式降级/旧运行未知；零迁移）`）
- **归档提交**：本归档（`docs(int04): …`）
- **状态**：**DONE_WITH_CONCERNS** — 隔离范围内代码/契约/回归完成；B1 V1.5.2 统一查询回执、
  真实外部源/时区、D1 真实身份/D2 三端回执、浏览器走查、业务签署与生产部署**待验/阻塞**
- **迁移**：零迁移（head 仍 `0232` 唯一）；**开关**：未新增（`ENABLE_AI_APPLICATIONS` 默认 `False`）
- **未做**：未 push、未开 PR、未合并、未动生产、未改 `2026-12-23-v15-batch-handover/` 旧文档

## 1. 判定（四问）

| 维度 | 结论 | 依据 |
|---|---|---|
| **可合并** | 是（本包范围内） | 代码差异仅 1 新模块 + runtime 挂载 + 2 个既有测试文件扩展；零迁移/零开关/无路由变更；61 passed + 前端 15 passed + build 0 |
| **可联调** | 是（交接物齐备） | `run-contract.json`、`source-map.csv`、`responses-contract.json` 等已交；同业务样本/版本/执行号口径明确；A2/A3/D2/D3 可据此接 |
| **可验收** | 部分（仅隔离） | C01–C09 均在隔离真实 PG + 完整 API 链路通过/复用；B1 统一回执、真实源、真实身份、D2 三端、浏览器、业务签署待验；**不宣布 G4 通过** |
| **可启用** | 否 | 未部署/未放行流量；`ENABLE_AI_APPLICATIONS` 默认关；真实外部源与生产配置 unknown |

## 2. 复用 / 实际修改 / 新增 / 阻塞

### 2.1 复用（未重写）
- 刷新服务（受控 SELECT、刷新记录、`requireRefresh` 409、按 dataset 失效缓存）；
- 采购/生产只读查询引擎（共享 `procurement_caliber`，无 appKey 分支）；
- 问答生成（版本化证据检索 + 模型网关 + Token 计量 + 结构化不可用）；
- 应用清单/授权/灰度/回退/停用/审计；既有 C01–C09 测试节点（仅回归并引用）。

### 2.2 实际修改（最小）
- **新增** `backend/app/services/ai_application_result_adapter.py`：运行结果统一契约映射
  （对象码/指标键与版本/业务时点/授权范围摘要/原件版本/快照号/行键摘要/发布号）+
  显式降级原因 + 历史运行 unknown 标记；纯映射，不重算口径。
- **修改** `backend/app/services/ai_application_runtime.py`：`runQuery` 落 `result.runContract`；
  `_runToRead` 读取路径为旧运行补 unknown。
- **修改** `backend/app/tests/unit/test_v15_int_04_contract.py`（+4 单测）与
  `backend/app/tests/integration/test_v15_int_04_apps.py`（+3 集成用例，**沿用既有文件**）。
- **未改**：迁移、开关、前端、共享路由、刷新语义、查询引擎口径、`baseline.csv`/分片清单。

### 2.3 仍阻塞 / 待验（不代签）

| 项 | 责任方 | 复跑 / 关闭条件 |
|---|---|---|
| B1 V1.5.2 统一查询（`ai_application` 入口 + `query-contract.json`）联调 | B（INT-01） | B1 接通入口并交付契约后，用同快照/同运行号对照统一回执；当前应用层显式标 `UNIFIED_QUERY_NOT_BOUND`，未另写第二套口径 |
| 真实 Oracle THBI / MES 业务源映射、连接、时区 | 采购/生产负责人 + DBA | 提供获准只读源与映射后复跑 Δ/C09；当前隔离源 `v15_int04_src.*` 仅验证链路（标 fixture/not production） |
| D1 真实受限身份 / D2 内部·REST·MCP 三端回执与凭据撤销 | D（INT-05 / INT-07） | 用本包 `run-contract.json` + `source-map.csv` 接三端并回执拒绝样例 |
| A2 / A3 / D3 消费回执（卡片、下钻、显式降级统计） | A2 / A3 / D3 | 接 `result.runContract` + `degradation`（D3 替换 `semantic_release_id IS NULL` 代理口径） |
| 真实浏览器走查（T05） | 前端/发布验收 | 应用管理页既有前端无改动；有真实登录环境时按任务书走查并留证 |
| 采购/生产业务口径签署（D1–D7、73.33%/零总计划） | 采购/生产负责人 | 正式核定超产/零计划/返工/单位/时区规则后签署 |
| 生产部署 / 灰度 / G1–G5 | 发布负责人 / D | 满足关口条件后另批；本包不触碰生产、不代签 |

## 3. 测试摘要

- 后端（真实 PG + 完整 API）：**61 passed in 51.13s，退出码 0**（含本包 9 单测 + 11 集成）。
- 前端任务书套件：`p1_08.test.tsx` **15 passed，退出码 0**；`npm run build` **退出码 0**。
- 证据探针（真实 PG + 完整 API + 本地真实模型 `Inkling-2-Mini-oQ4e-mtp`）：**退出码 0**；
  两应用成功 200（采购 60 件 / 生产 73.33%）、无权 403、无数据 200；`answerStatus=OK`；
  采购 60→30、等量调整行集变但总量不变、生产跨刷新不变、撤权不恢复、降级原因区分。
- 静态：`ruff check` 全通过；`git diff --check` 退出码 0。
- 详见 `verification.md`（含重试记录）。

## 4. 交付物

- 归档：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`
- 下游核心：`deliverables/run-contract.json`（给 A2/A3/D2/D3）、`deliverables/source-map.csv`
  （采购 src-1/2/3 + 生产 plan-1）
- 证据：`deliverables/responses-contract.json`（两应用各成功/无权/无数据脱敏响应）、
  `source-trace.json`、`failure-samples.json`、`isolated-source-change.json`、
  `recovery-reconciliation.json`、`degradation-samples.json`、`probe-summary.json`
- 探针脚本：`tools/probe_v152.py`

## 5. CI 基线 / 文件清单

- **未新增 integration 测试文件**（新用例并入既有 `test_v15_int_04_apps.py`）⇒ integration 分片
  无需重算；新增单测在 `unit/test_v15_int_04_contract.py`（unit 按路径 sha256 分片）。
- 未修改 `baseline.csv` / 分片清单 / `.github` 工作流。
- 提醒：`test_v15_int_04_apps.py` 因并入 3 条新用例继续超过 800 行（任务书要求优先并入既有
  文件以避免 CI 基线变化；既有文件本就 949 行）；后续如需拆文件请交 B5 一并重算基线。

## 6. 安全与边界

- 新增字段只做映射与脱敏摘录；不新增凭据、不落连接串/密钥（探针脚本只从 `~/.omlx/settings.json`
  运行时读取，证据文件无 key/endpoint 凭据）。
- 授权范围仍由服务端解析（`authorizationScope` 仅回显服务端结果）；跨应用/跨用户句柄继续
  403/404；写工具继续 403，查询 `toolCalls=[]`/`writeToolCalls=0`。
- 降级不冒充成功：历史运行缺值 `unknown=true`/`known=false`；统一查询未接线显式标
  `UNIFIED_QUERY_NOT_BOUND`；静态数据集标 `STATIC_DATASET_NO_REFRESH`。
