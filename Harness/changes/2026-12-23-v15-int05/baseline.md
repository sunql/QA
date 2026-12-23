# INT-05 基线（baseline）与 T01 盘点

- **任务包**：V1.5.1 · D 线 · INT-05 开放 REST/MCP 真实授权与调用（第 1 批）
- **任务书**：`docs/1220/QA_Harness_V1.5.1/D_平台与运营/INT-05_开放REST与MCP真实授权与调用.md`
- **总控**：`docs/1220/QA_Harness_V1.5.1/00_总控与派单顺序.md`（§1 D 线、§2 表 D INT-05 行）
- **worktree**：`.worktrees/v152-d`（分支 `feat/v15-int05`）
- **基线 HEAD**：`8d4cd0bd`（`origin/main`）
- **迁移头**：`0226`（唯一 head；本包**零迁移**，未占 0227）
- **开关默认**：`ENABLE_AI_APPLICATIONS=False`（既有）；`ENABLE_OPEN_API_DOMAIN_PORT=False`
  （**本包新增，默认关** ⇒ 开放面执行端口未装配 ⇒ 默认拒绝）

## 1. Δ（首项差异验证）核实结论 ★

任务书 Δ：「追踪 `getOpenApiDomainPort` 与依赖覆盖，复用委托解析，先验证拒绝再绑定获准只读服务。」

**核实方法**（静态 + 运行期双证）：

1. 静态：`grep -rn "getOpenApiDomainPort" backend/` ⇒ **生产代码中零处覆盖**；
   全部命中都在 `backend/app/tests/**`（`dependency_overrides` 测试替身）。
2. 运行期：`backend/app/api/v1/open_api.py::getOpenApiDomainPort` 的实现体
   在基线上**恒** `return UnboundOpenApiDomainPort()`。

**结论**：**成功路径从未被真正接线**。#273 接的是**委托解析**
（`AiApplicationDelegationResolver`），不是**业务执行端口**；授权通过后开放面
只能拿到 503 `DOMAIN_PORT_UNBOUND`（既有集成测试
`test_v14_p110_delegation.py::test_c03_authorizedButDomainPortUnbound_503_notFakeSuccess`
已把该行为钉住）。⇒ INT-05 的实质工作是**补受控的只读业务执行端口**，
并让「内部 / REST / MCP」三端走同一份业务实现。

## 2. T01 路径盘点与复用结论

| 路径 | 文件 / 符号 | 既有证据 | 本包结论 |
|---|---|---|---|
| 开放 REST 路由 / 错误信封 / 限流 | `backend/app/api/v1/open_api.py`（`OpenApiRoute`、`_resolvePrincipal`） | `test_v14_p110_open_api_mcp.py`（C01–C04/T04/T05） | **复用**；仅替换 `getOpenApiDomainPort` 装配口径 |
| 委托解析（四要素交集） | `app/services/open_api_delegation.py`（#273） | `test_v14_p110_delegation.py`（C02/C03/C08/C09/C12） | **复用**（零改动语义）；仅补 `db_user_id`（加性字段） |
| 主体校验 / 适配器 | `app/services/open_api_adapter.py` | `unit/test_v14_p110_open_api_adapter.py`（12 例） | **复用**；加性扩展 `OpenApiPrincipal.db_user_id` |
| 统一错误分类（七类） | `app/services/open_api_errors.py` | `unit/test_v14_p110_open_api_contract.py` | **复用**，REST 与 MCP 共用 |
| 开放面操作映射表 | `app/services/open_api_registry.py` | `unit/test_v14_p110_open_api_contract.py`（10 工具 + 2 REST 操作） | **增补**：新增 `OPEN_APP_MCP_TOOL_SPECS`（另表登记，不动 Wiki 10 工具契约） |
| 外部 MCP 只读守卫 | `app/services/mcp_external_guard.py` | `test_v14_p110_open_api_mcp.py::test_c05_*` | **增补**：开关型放行（默认关 ⇒ 外部不可见不可调） |
| MCP 工具注册（10 个 Wiki 工具） | `app/services/mcp_server.py` | `test_mcp_auth.py` | **复用**；新增 `app_query` / `app_evidence` 两个只读工具（另模块注册） |
| 统一业务服务（内部端） | `app/services/ai_application_runtime.py`（INT-04 #291） | `test_v14_p108_runtime.py`、`test_v15_int_04_apps.py` | **复用**（开放面端口直接调用它 ⇒ 三端同源） |
| 只读查询引擎 | `app/services/ai_application_query.py` | `test_v14_p108_runtime.py` | **复用**，零改动 |
| 出站连接器治理 | `app/services/external_tool_governance.py` | `test_v14_p110_external_tools.py`（12 例） | **复用**（T06 只补验收级断言，不重写） |
| 审计 | `audit_outbox`（既有表） | P1-10 委托审计 | **复用**（决策审计 `open_api_delegation_created`） |
| 清单 / 工具对账脚本 | `backend/scripts/v14_p110_open_api_inventory.py` | `test_v14_p110_open_api_mcp.py::test_t01_*` | **增补**：对账集合纳入开放面 AI 应用工具 |

## 3. 本包新增 / 修改文件

**新增（生产）**

- `backend/app/services/open_api_domain_port.py` —— 受控的只读业务执行端口
  （复用 `AiApplicationRuntimeService`）+ 内部结果 → 开放面事实/引用映射 + 装配工厂
- `backend/app/services/mcp_app_tools.py` —— 开放面 MCP 工具 `app_query` / `app_evidence`
  （与 REST 面共用适配器 / 委托解析 / 业务端口）

**修改（生产）**

- `backend/app/api/v1/open_api.py` —— `getOpenApiDomainPort` 改为按开关装配
- `backend/app/services/open_api_adapter.py` —— `OpenApiPrincipal.db_user_id`（加性）；
  新增 `openApiDomainPortEnabled()`（开关判定唯一事实源）
- `backend/app/services/open_api_delegation.py` —— `buildPrincipal` 携带 DB 权威主键
- `backend/app/services/open_api_registry.py` —— 新增 `EXPOSURE_GATED_READONLY`、
  `OPEN_APP_MCP_TOOL_SPECS`、`OPEN_APP_MCP_TOOL_NAMES`、`openAppSpecByTool()`；
  `app_query` 的筛选契约补 4 个可选维度
- `backend/app/services/mcp_external_guard.py` —— 开关型放行 `isOpenAppToolAllowed` /
  `isAllowedForExternal`
- `backend/app/services/mcp_server.py` —— 注册开放面工具（+ 说明文案）
- `backend/app/domain/open_api_schemas.py` —— `OpenQueryFilters` 增补
  `period` / `site_code` / `unit` / `as_of_date`（**全部可选 ⇒ 加性兼容**）
- `backend/app/config.py` —— 新增 `enableOpenApiDomainPort`（`ENABLE_OPEN_API_DOMAIN_PORT`，默认关）
- `backend/scripts/v14_p110_open_api_inventory.py` —— 对账纳入开放面工具
- `backend/scripts/v15_int_05_open_api_client_example.py` —— **新增**可执行 SDK 样例
  （REST + MCP 双端一致性 + 脱敏回执）

**新增（测试）**

- `backend/app/tests/integration/test_v15_int_05_open_api_mcp.py`（13 例）
- `backend/app/tests/unit/test_v15_int_05_open_api_domain_port.py`（11 例）
- 修改 `backend/app/tests/integration/test_v14_p110_open_api_mcp.py`：
  `mcpToolsRegistered` 断言 `10 → 12`（工具面**有意**扩容，附归档说明）

## 4. 迁移 / 基线

- **迁移**：本包**零迁移**（只读端口不新增表/列）；迁移头仍为 `0226`（唯一）。
- **CI 基线**：新增 **1 个 integration + 1 个 unit** 测试文件
  ⇒ **需重算 CI 基线**（交 INT-08 / P0-06 统一处理，本包**不自行改**
  `baseline.csv`）。文件清单见 `summary.md` §5。
