# 变更：ONT-05 规则函数与动作绑定（V1.4 第六批）

- **日期**：2026-12-20
- **作者**：Claude（ONT-05 执行）
- **Phase**：V1.4 第六批 · ONT-05（规则函数与动作绑定）
- **状态**：in-review（隔离沙箱可执行部分完成；T03/T04–T05 真实上游联调、T08 真实双入口标阻塞）
- **迁移版本**：`0221_ont05_sandbox`（down_revision `0220`，单 head）
- **工作区 / 分支**：`.worktrees/v14-ont05` / `feat/v14-ont-05`，基线 `e8a82983`
- **本包提交**：`3eda7f2b`（后端沙箱）/ `16f6c0c5`（C01–C12 测试+探针）/ `82eaca38`（前端配置页签）/ 归档提交（本提交）

---

## 1. 需求与交付目标

在本体工作台配置已注册的**规则、只读函数和受控动作**（版本/参数来源/角色/状态/禁用原因），
用**隔离沙箱**证明试算、授权、撤销、幂等与恢复；采购演示只读。

**版本裁决落地**：通用动作只在隔离测试沙箱验证；不创建采购草稿 / 真实工作流 / 催交单 / 消息 /
履约任务 / ERP-SRM 请求；不放宽通用只读执行器；模拟处理器只写隔离测试账本与审计，默认关闭，
非沙箱即使误开也拒绝；每例探针断言真实业务增量与外发尝试为零。

## 2. 交付结论（三项分别报告）

| 结论 | 判定 | 依据 |
|---|---|---|
| **可交接** | **是** | 六件套 + 专项交付齐全：`deliverables/entry-inventory.csv`、`c6-request-response.md`、`binding-samples.json`、`state-transitions.md`、`run_concurrency_fault_injection.sh`、`authorization-revocation-records.csv`、`probe-report.md`、`zero-outbound-evidence.md`、`procurement-refusal-proof.md`、`disabled-sample-for-p1-08.json`；C6 样例与禁用样例为隔离库实跑输出 |
| **可验收** | **部分（沙箱范围可验收；真实联调阻塞）** | C01–C12 全部有真实 PG + 完整 HTTP 链路测试节点且通过（26 个 integration 节点 / 43 项本包测试）；但 T03 语义版本/执行上下文（P1-04、P1-06）、T04–T05 ONT-04 授权实例、T08 真实双入口与 G3 均未联调，**不得写成全量通过** |
| **可启用** | **否** | 仅隔离沙箱验证；默认关闭；未部署生产、未接真实授权实例/语义版本/执行上下文、未取得 G1/G2/G3 签署；不得据此开放写工具或生产流量 |

## 3. 分列：已复用 / 仅补测 / 实际修改 / 真实阻塞

### 已复用（直接引用，未重造）

- ONT-02 工作台读模型与 `EXTRA_WORKBENCH_SECTIONS` 公共页签注册机制；
- D08 的 `reload_one + populate_existing` 新鲜读口径（本包无缓存，执行/恢复点强制直读）；
- D09 main/testapp 同构挂载与路由去重、D10 只读白名单守卫（**未改** `READ_ONLY_HANDLER_REFS`）；
- 真实 PG + 完整 API 链路 + TRUNCATE 夹具（`integration/conftest.py` / `_pg_support.py`）；
- 采购催货 `computeChasePayloadHash` / `chaseIdempotencyKey` / 工作流 `requestApproval` **仅对照口径**，未调用其写链。

### 仅补测

- 探针自检（本地替身可检测违规外发与业务增量）；
- T04 旧预览作废、T03 禁用能力不在可用列表且不可绑定/试算；
- 前端页签探测 404/200、保存绑定冲突/无权/超时/脚本拒绝/中英文/焦点。

### 实际修改（新文件为主 + 最小接线）

| 文件 | 说明 |
|---|---|
| `backend/alembic/versions/0221_ont05_sandbox.py`（新） | 10 张 `ont05_*` 隔离沙箱表（含 T06 复合唯一约束、DB 禁自批 CHECK） |
| `backend/app/domain/ont05_models.py`（新） | ORM（`models.py` 末尾 import 供 drift/alembic 可见） |
| `backend/app/services/ont05_policy.py`（新） | 沙箱硬门禁（开关 + APP_ENV=test + 测试库）+ 规范化/摘要/幂等键/参数 schema/脚本URL动态导入拒绝/脱敏/规则函数 |
| `backend/app/services/ont05_common.py`（新） | 服务端身份/唯一组织解析、能力上下文新鲜读、当前状态摘要重算、时间线/审计 |
| `backend/app/services/ont05_dry_run_service.py`（新） | 只读试算（无 grant/无模拟） |
| `backend/app/services/ont05_grant_service.py`（新） | 沙箱授权申请/独立批准/拒绝/撤销 |
| `backend/app/services/ont05_execution_service.py`（新） | 两阶段原子抢占、执行点重验、幂等/丢响应查回、测试注入缝 |
| `backend/app/services/ont05_run_service.py`（新） | 运行脱敏时间线 + 中断恢复（阻塞/冻结，不盲重试） |
| `backend/app/services/ont05_registry_service.py`（新） | 能力注册/绑定乐观并发/禁用/可用列表 |
| `backend/app/services/ont05_simulation.py`、`ont05_clock.py`（新） | 唯一模拟处理器（调用计数）/ 可控时钟 |
| `backend/app/schemas/ontology_actions.py`、`api/v1/ontology_actions.py`（新） | C6 + 配置面 + 运行面路由（全鉴权；写面 admin） |
| `backend/app/config.py` / `main.py` / `tests/_testapp.py` | 开关 `ENABLE_ONTOLOGY_ACTIONS`（默认 False）+ 条件挂载（主/测试 app 同构） |
| 前端 `types/ontologyActions.ts`、`api/ontologyActions.ts`、`ObjectActionsPanel.tsx`、`objectWorkbenchSections.tsx`、`i18n/{zh-CN,en-US}.ts` | 工作台「规则/函数/动作」配置页签 + 中英文 |
| 测试 `_ont05_probe.py`、`_ont05_support.py`、`unit/test_v14_ont05_policy.py`、`integration/test_v14_ont05_{sandbox,idempotency}.py`、`frontend/src/tests/ont05Actions.test.tsx` | 17 unit + 26 integration（19+7）+ 9 frontend 节点 |

### 真实阻塞（上游未就绪，未给真实联调通过结论）

| 阻塞项 | 上游 | 影响 |
|---|---|---|
| T03 能力版本来源 / 执行上下文 | **P1-04 语义版本、P1-06 执行上下文** | 版本快照暂用 `ONT05-SANDBOX-V1` + 能力/绑定版本；真实联调未做 |
| T04–T05 真实授权实例与最新权限 | **ONT-04 授权实例** | 当前为隔离沙箱 grant；真实实例联调未做 |
| 应用清单 / 两只读应用动作集合为空 | **P1-08 应用清单** | 本包未开放应用动作入口；已交禁用样例 |
| T07 现有运行详情内嵌 / T08 工作台×Agent 真实双入口 | P1-06、前端真实联调 | 独立 `/runs/{runId}` 脱敏时间线与 HTTP 双会话并发契约已验证 |
| 采购只读演示 / REST-MCP 对照 / G3 回归 | 第七批 P1-10、ONT-06、G3 联合 | 不在本包；**模拟结果未计入 G3** |
| G1/G2 签署对齐 | 未取得签署 | 未替代签署 |
| 生产部署/生产计数 | 任务书禁止 | 未做；生产计数 `unknown` |

## 4. 后续负责包

- **P1-04 语义版本**：提供语义版本标识并入 `ont05_policy` 摘要/版本快照；重跑 C05/C06。
- **P1-06 执行上下文**：提供真实执行号/运行上下文，接入 `/runs/{runId}` 与现有运行详情；重跑 C07/C11。
- **ONT-04 授权实例**：替换沙箱 `ont05_grant` 适配层并接入最新权限；重跑 C02–C05。
- **P1-08 应用清单**：消费本包禁用样例，核对两只读应用动作集合为空且不挂沙箱。
- **ONT-06 / P1-10**：消费采购拒绝证明，完成采购只读演示与 REST-MCP 对照；不得据此开放写工具。
- **B03**：本包新增 2 个 integration 文件 ⇒ **需重算 CI 基线**（本批全部合入后统一重算一次）。

## 5. 关联

- 任务书：`docs/1211/1214/QA_Batch6_Harness_V1.4/ONT-05_规则函数与动作绑定_Harness_V1.4.md`
- 规则：`Harness/rules/测试规范.md`（新增 integration 文件 ⇒ 需重算 CI 基线）
- 同批参考：`Harness/changes/2026-12-17-v14-ont03/`、`2026-12-17-v14-d08/`
