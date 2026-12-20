# 变更：v14-p110（V1.4 第七批 · P1-10 开放 API 与 MCP）

- **日期**：2026-12-20
- **作者**：Claude（phase3-reconciler 会话）
- **Phase**：V1.4 第七批 · P1-10（开放 API 与 MCP）
- **状态**：in-review（代码在 worktree 分支 `feat/v14-p1-10`，**未 push / 未开 PR / 未合并 / 未部署**）
- **关联变更**：D01 身份授权（`2026-12-17-v14-d01`）、A02（`2026-12-17-v14-a02`）、A03（`2026-12-17-v14-a03`）、D08 工具停用（`2026-12-17-v14-d08`）、同批 ONT-06（采购只读演示，并行）
- **迁移版本**：**无**（head 仍 `0220`；零 DDL/零新表/零新列）
- **任务书**：`docs/1211/1214/QA_Batch7_Harness_V1.4/P1-10_开放API与MCP_Harness_V1.4.md`
- **基线**：`e8a82983`（任务书写的 `e7e1eeb0` 更早 ⇒ 按实际 HEAD）

## 1. 需求与结论

**交付目标**：向获授权客户端提供只读问答和证据查询，用双应用证明内部/REST/MCP 三端同一业务事实、可独立撤销外部访问。

**三项结论**：
- **可交接 ✅**：映射表/错误表/作用域表/可执行客户端示例/审计索引/六件套齐备；T01/T02 全落地；T05 拒绝部分通过；T04/T06 可独立部分落地并通过真实 PG 集成测试；真实阻塞逐条登记并给出复跑入口。
- **可验收 ⚠️ 部分**：C01、C05 通过；C02/C03/C04/C08/C09/C10/C11/C12 的契约/隔离部分通过；C06/C07（真实三端联验）与 T03/T07/T08 真实联调 **阻塞**（P1-08 应用版本未开工、P1-06 执行上下文并行未合入、P1-09 样本/G1/G2 未签署、真实双应用环境缺失）。未用管理员令牌替代委托、未把模拟结果计入 G3。
- **可启用 ❌ 否**：T03 委托授权未交付真实客户端/应用版本；开放 REST 默认 fail-closed 403（`UnconfiguredDelegationResolver`）；领域端口未绑定（`UnboundOpenApiDomainPort` 503）；外部 MCP 只读守卫已生效但仅隔离验证；未部署、未放行流量。

## 2. 已复用 / 仅补测 / 实际修改 / 真实阻塞

### 2.1 已复用（未改或最小修补）
- `/mcp/` Mount + 合并 lifespan（`main.py`）；`McpAuthMiddleware` + `authenticateBearer`（修补逐请求 scope 身份）；`mcp_server` 10 工具与合法内部/stdio 路径；
- 既有认证协议（401 `AUTH_EXPIRED`/`AUTH_INVALID`、403 `MSG_AUTH_REQUIRED`）、`statusForError`、`redactSecrets`、`OutboxService`、`rate_limit.limiter`；
- 既有测试 `test_mcp_auth.py` / `test_mcp_server.py`（保留匿名/无效/有效 Bearer 与内部写路径；仅更新有效 Bearer 的外部清单断言为 T05 语义）。

### 2.2 仅补测
- 保留并回归既有 MCP 鉴权/工具测试（`test_mcp_auth.py` 4 例 + `test_mcp_server.py` 15 例）；
- 新增契约反例测试（缺引用/范围扩大/拒绝包装成功空集）、既有路由/鉴权守卫回归（`test_route_auth_guard.py`/`test_app_wiring.py`/`test_v14_d09_route_dedup.py` 19 passed）。

### 2.3 实际修改（本包代码，23 文件 +5808/-4）
- **T01** `app/services/open_api_registry.py`、`scripts/v14_p110_open_api_inventory.py`（+ deliverables 映射 CSV/JSON/OpenAPI）；
- **T02** `app/services/open_api_errors.py`、`app/services/open_api_normalizer.py`；
- **T04** `app/domain/open_api_schemas.py`、`app/services/open_api_adapter.py`、`app/api/v1/open_api.py`（挂载 `main.py`/`_testapp.py`）；
- **T05** `app/services/mcp_external_guard.py`、`app/api/mcp_auth.py`（逐请求 scope 身份 + `resolveCurrentMcpUser`）、`app/services/mcp_server.py`（挂载中间件/身份解析）；
- **T06** `app/services/external_tool_governance.py`（注册表/凭据隔离/缓存失效/Outbox 审计）；
- **T08 部分** `scripts/v14_p110_open_api_examples/{rest_client_example,mcp_client_example}.py`；
- **测试**：unit 4 文件（`test_v14_p110_{open_api_contract,open_api_adapter,external_tools,examples}.py`）；integration 2 文件（`test_v14_p110_open_api_mcp.py`、`test_v14_p110_external_tools.py`）+ 支撑 `_v14_p110_support.py`。

### 2.4 真实阻塞与后续负责包
| 阻塞项 | 上游负责包 | 后续动作 |
|---|---|---|
| T03 委托授权（可信凭据解析客户端/最终用户/受托应用/期限；调用/恢复/证据重验） | **P1-08 应用版本（未开工）** + **P1-06 执行上下文（并行未合入）** + P0-01 接入方 | 接入后替换 `UnconfiguredDelegationResolver` ↔ 真实实现；用两真实应用复跑 C02/C03/C04/C09 与 T07 |
| T04 真实领域端口绑定（复用现有问答/证据引擎，不复制引擎） | P1-06 + A01/A02/A03 入口 | 替换 `UnboundOpenApiDomainPort`；补真实双应用响应与限流联调 |
| T06 真实外部连接器（已批准只读目标/版本/凭据） | 业务批准清单 + 外部系统负责人 | 注册经批准的只读连接器（当前默认空注册表 fail-closed）；补 C10 真实目标用例 |
| T07 三端联验（采购 D1–D7 / 生产 73.33% / 零计划无数据） | P1-09 确认样本 + G1/G2 签署 + ONT-06 采购真值 + 真实双应用 | 固定时钟/快照，用 `open_api_normalizer.assertParity` 对三端逐题导出差异与审计链；模板 `deliverables/three-end-result.json` 已备（unknown/未执行） |
| T08 真实服务启动与恢复演练 | 部署环境 + P1-08 双应用 | 用 `deliverables/client-examples.md` 示例执行启动/回退演练并留存脱敏回执 |
| Wiki 写工具审计缺口（`wiki_update_*` 无 `audit_log`） | Wiki 治理线 / V37 类审批 | 本包仅登记（T01 映射表如实标 `none`/`learning_feedback_conditional`），未越界改 |
| 真实双应用/客户端撤销联验 | P1-08 + P1-06 | 接委托后补 C09/C12 真实客户端部分 |

## 3. 测试摘要

- 起始基线（改动前）：4 套件 **80 passed**（43.22s）。
- 最终回归（§5 清单 10 文件）：`--collect-only` **130 tests collected**；执行 **130 passed in 59.30s (rc=0)**（0 failed / 0 skipped）。
- 受影响旧守卫：`test_route_auth_guard.py` + `test_app_wiring.py` + `test_v14_d09_route_dedup.py` **19 passed**（12.08s）。
- 静态：新增/修改 python 文件 `ruff check` 全通过；`git diff --check` 干净。
- 真实 PG + 完整 API 链路（`test_v14_p110_open_api_mcp.py`）+ 真实 PG Outbox 审计（`test_v14_p110_external_tools.py`）；无 sqlite；Milvus 未使用（死端口 `19531`，已在基线/验证写明）。

## 4. 专项交付物（§6）

目录 `Harness/changes/2026-12-20-v14-p110/`：
- 六件套：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`
- 专项：`deliverables/open-api-map.csv`、`deliverables/open-api-map.json`、`deliverables/openapi.json`、
  `deliverables/error-and-scope-table.md`、`deliverables/audit-index.md`、`deliverables/three-end-result.json`、
  `deliverables/client-examples.md`、`deliverables/environment.md`
- 可执行示例：`backend/scripts/v14_p110_open_api_examples/{rest_client_example,mcp_client_example}.py`

## 5. CI 基线（⚠️ 需重算）

本包新增 **2 个 integration 测试文件** ⇒ **需重算 CI 基线**（integration 分片按排序后下标 mod 4 轮转）：
1. `backend/app/tests/integration/test_v14_p110_open_api_mcp.py`
2. `backend/app/tests/integration/test_v14_p110_external_tools.py`

`backend/app/tests/integration/_v14_p110_support.py` 非 `test_*.py` 不参与分片；4 个 `unit/` 新文件按路径 sha256 分片不需重算。按测试规范由 B03 在本批全部合入后统一重算一次；本包不改分片清单。

## 6. 提交与安全审查

- 提交：`e60f36c9` T01/T02 → `c97d2024` T05 → `76d4d6d2` T04 → `7303468c` T06 → `7cddec27` T01 导出 + T08 示例 → `5f78a44e` 补 C02/C12 测试（均在本分支，未 push）。
- 安全要点：外部 MCP 写工具不可见且零写入；逐请求身份修复 + 外部不回退 stdio 身份/环境；开放 REST 不接受 stub 头/调用方身份字段/管理令牌替代；跨应用/runId 交换统一 404 不泄露存在性；错误无堆栈/密钥；连接器凭据按应用隔离、仅服务端引用解析、审计/报告无明文令牌、禁用清缓存；无全站鉴权关闭。未部署、未对外发送、未催交/ERP 写回、未代签。
