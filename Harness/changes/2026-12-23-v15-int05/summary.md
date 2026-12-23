# INT-05 结论（summary）

- **任务包**：V1.5.1 · D 线 · INT-05 开放 REST/MCP 真实授权与调用（第 1 批）
- **分支 / worktree**：`feat/v15-int05` / `.worktrees/v152-d`
- **基线**：`8d4cd0bd`（`origin/main`）｜**迁移头**：`0226`（唯一，本包**零迁移**）
- **状态**：**部分完成**——拒绝路径、端口契约核对、三端一致性、工具可见性/可执行性、
  交集重验**已交付并实测**；**真实授权环境下的成功路径与恢复演练待验**（阻塞已登记）。

## 1. Δ 的实质结论 ★

任务书 Δ 追踪 `getOpenApiDomainPort` 得到的关键事实：

> **生产装配下开放面的业务执行端口从未被接线。**
> `getOpenApiDomainPort()` 恒返回 `UnboundOpenApiDomainPort`（503
> `DOMAIN_PORT_UNBOUND`）；`dependency_overrides` 只在测试里出现过。
> #273 接的是**委托解析**，不是**执行端口**。

⇒ INT-05 的实质工作 = **补受控的只读业务执行端口**，并让它与内部入口
**同源**（同一 `AiApplicationRuntimeService`）⇒ 三端口径天然一致。

## 2. 做了什么

1. **只读业务执行端口**（`backend/app/services/open_api_domain_port.py`）：
   复用 INT-04 / P1-08 的统一业务服务，不另写口径；执行期与取证期**重验**授权交集。
2. **开关型装配**：`ENABLE_OPEN_API_DOMAIN_PORT`（**默认关**）+ `ENABLE_AI_APPLICATIONS`
   ⇒ 未配置时**保持默认拒绝**（503），不伪造事实、不回落管理员。
3. **MCP 面补齐**：新增只读工具 `app_query` / `app_evidence`（与 REST 面共用
   适配器 / 委托解析 / 业务端口 ⇒ **拒绝语义一致**）；外部可见性按开关放行
   （默认关 ⇒ 外部既不可见也不可调）；Wiki 写工具任何时候都不可见不可调。
4. **筛选契约增补**（加性、全可选）：`period` / `site_code` / `unit` / `as_of_date`
   ⇒ 比率型应用此前**无法通过开放面查询**（内部面本就有这三个维度）。
5. **登记与对账**：开放面工具**另表登记**（`OPEN_APP_MCP_TOOL_SPECS`），
   不动 Wiki 10 工具既有契约；清单对账脚本纳入新工具（`violations == []`）。
6. **SDK 样例**：`backend/scripts/v15_int_05_open_api_client_example.py`
   （REST + MCP 双端一致性 + 脱敏回执）。

## 3. 验收结果（C01–C09）

| 编号 | 结果 | 一句话证据 |
|---|---|---|
| C01 | **通过** | 端口未配置 ⇒ 503 `DOMAIN_PORT_UNBOUND` + 运行表零行（**默认拒绝**，非联调成功） |
| C02 | **通过** | 跨应用 / 冒用组织 ⇒ 403；不存在的应用与无权同形状（不泄露存在性） |
| C03 | **通过（隔离环境）** | 两应用 × 内部/REST/MCP 六组对照：行键、指标、数值、单位、引用版本、应用版本一致 |
| C04 | **通过** | 写工具外部不可见 + 点名调用失败；**存量 MCP 会话**内撤销后下一次调用即拒 |
| C05 | **通过** | 未批准目标 / 跨应用凭据 / 已禁用连接器 ⇒ 零外部调用、审计无明文秘密 |
| C06 | **待验** | 停客户端甲后的真实回执（缺真实授权环境 + 运维操作权） |
| C07 | **部分通过** | 权限不足重复场景已覆盖（不扩权）；真实依赖故障演练待验 |
| C08 | **部分通过 / 待验** | 撤权 ⇒ 取证被拒已覆盖；完整「撤单 + 终止会话 + 版本回退」演练待验 |
| C09 | **通过（隔离环境）** | 无权 403 / 未绑定 503 / 已绑定与内部真值一致；撤权后不可取证 |

## 4. 真实阻塞（责任人 / 复跑条件）

| 阻塞 | 责任人 | 复跑条件 |
|---|---|---|
| 真实受限测试身份 + 可信委托 + 真实授权测试环境 | 平台管理员（D 线）/ DBA / A 线（INT-04 发布真实应用） | 具备后重跑 C03/C06/C08 并留存**真实回执** |
| 客户端停用 / 撤单 / 终止会话 / 版本回退演练 | 平台管理员 | 按 `rollback.md` §3 执行并留存审计 |
| CI 基线重算 | INT-08 / P0-06 | 见 §5 文件清单 |

**未代签 G1–G5**；**未用桩服务冒充实测回执**；生产侧数字一律 **unknown**。

## 5. 交付物清单

### 5.1 代码

新增：
- `backend/app/services/open_api_domain_port.py`
- `backend/app/services/mcp_app_tools.py`
- `backend/scripts/v15_int_05_open_api_client_example.py`
- `backend/app/tests/integration/test_v15_int_05_open_api_mcp.py`（13 例）
- `backend/app/tests/unit/test_v15_int_05_open_api_domain_port.py`（11 例）

修改：
- `backend/app/api/v1/open_api.py`
- `backend/app/services/open_api_adapter.py`
- `backend/app/services/open_api_delegation.py`
- `backend/app/services/open_api_registry.py`
- `backend/app/services/mcp_external_guard.py`
- `backend/app/services/mcp_server.py`
- `backend/app/domain/open_api_schemas.py`
- `backend/app/config.py`
- `backend/scripts/v14_p110_open_api_inventory.py`
- `backend/app/tests/integration/test_v14_p110_open_api_mcp.py`（断言 10 → 12）

### 5.2 归档

- `Harness/changes/2026-12-23-v15-int05/`：`baseline.md` / `design.md` / `tasks.md` /
  `verification.md` / `rollback.md` / `summary.md`
- `Harness/changes/2026-12-23-v15-int05/deliverables/int05-two-apps-two-ends-receipt.json`
  （隔离夹具实测脱敏回执）

### 5.3 ★ CI 基线需重算（本包不自行改 `baseline.csv`）

新增测试文件 **2 个**：

| 文件 | 类型 |
|---|---|
| `backend/app/tests/integration/test_v15_int_05_open_api_mcp.py` | integration（13 节点） |
| `backend/app/tests/unit/test_v15_int_05_open_api_domain_port.py` | unit（11 节点） |

另：`backend/app/tests/integration/test_v14_p110_open_api_mcp.py` 的
`mcpToolsRegistered` 断言由 `10` 改为 `12`（工具面**有意**扩容）⇒
分片基线与该文件的核心节点清单需一并复核。

## 6. 给下游的交接

- **给 G4（A + D）**：D 侧已交——两应用三端一致性证据（隔离环境）、拒绝语义矩阵、
  端口契约（端口名 / 开关 / 503 语义）、脱敏回执、SDK 样例。
  **G4 未签**：缺真实授权环境与业务确认。
- **给 OPS-02**：接入状态口径 = `ENABLE_OPEN_API_DOMAIN_PORT` **且**
  `ENABLE_AI_APPLICATIONS`（**默认关**）；关闭时开放面 503（默认拒绝），
  Wiki MCP 只读 5 工具不受影响。
- **给 INT-08 / P0-06**：按 §5.3 重算基线。
- **给 INT-04（A 线）**：成功路径需要**已发布双应用 + 可信委托**；本包已备好
  「应用就绪后一行命令复跑」的 SDK 样例与断言集。
