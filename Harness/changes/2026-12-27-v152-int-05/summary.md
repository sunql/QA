# D2 · INT-05 开放调用三端联验 —— 结论（summary）

- **包号**：D2 · INT-05（V1.5.2 第 2 批 · 首轮 · P0；含 APP-02 增补 **R5 / R10**）
- **分支 / worktree**：`feat/v152-d2` / `.worktrees/v152-d2`
- **基线**：`a625768c`（`origin/main`，已含 A1/B1/D1/A2/B5；增补版总控 main `fac5c55f`
  仅多 D4 #316 监控，本包未 rebase/merge）｜**迁移 head**：`0233`（唯一，**零迁移**）
- **状态**：代码/证据/联验完成（隔离环境）；**正式生产/外部授权环境待验**；
  **未 push、未开 PR、未合并、未动生产**；**未代签 G4/G1–G5**；**J04 等未决策略保持待签**

## 1. 四问判定

| 维度 | 结论 | 依据 |
|---|---|---|
| **可合并** | 是（本包范围内） | 唯一生产代码改动 = `open_api_errors.py::toMcpToolError` 加性携带 reason code（`code != category` 时）；既有形状兼容；新增测试 + 定向回归；零迁移/零开关新增 |
| **可联调** | 是 | 协议 `v152-int05-three-ends-v1`；`two-apps-three-ends.csv` 六份回执与 A1 `run-contract.json`/`source-map.csv` 同快照；`identity-samples.csv` 供 APP-02/A3/D3；`permission-replay.csv`、`revocation.md` 可供 A1/D1/发布负责人 |
| **可验收** | 部分（隔离环境通过；正式环境待验） | C01–C09 与 R5/R10 在隔离真实 PG + 完整 API 链路 / 隔离 uvicorn + 真实 SDK 子进程有证据；正式生产授权客户端、真实运维撤权、业务口径签署未就绪 ⇒ 待验 |
| **可启用（生产）** | 否 | 未部署、未放行流量；开关默认关；生产未知项保留 unknown |

## 2. 已复用 / 实际修改 / 仍阻塞

### 2.1 已复用（不重写）
- INT-05（#294）只读端口、MCP 开放面工具、适配器/委托解析/注册表/外部只读守卫/连接器治理；
- A1（#310）源表夹具（`v15_int04_src` src-1/plan-1）与 `runContract`；
- B1（#312）`query-contract.json`（消费端契约断言 `UNIFIED_QUERY_NOT_BOUND` / `validityAt` 422）；
- D1（#315）真实 Bearer 身份口径、`permission-matrix.csv`、`J04-decision.md`、`G1.md` 与 R5 既有测试节点；
- `backend/scripts/v15_int_05_open_api_client_example.py`（真实子进程执行）。

### 2.2 实际修改（最小）
- **新增** `backend/app/tests/integration/test_v152_int_05_three_ends.py`（5 条：T02 拒绝样例、C01/C07 503 区分、C02 跨应用/组织/无 admin 兜底、C03 采购与生产三端同快照）
- **新增** `backend/app/tests/integration/test_v152_int_05_revocation.py`（4 条：C04/C06/C08 撤销恢复演练、C08 版本回退 + 工具停用、R10 灰度/撤灰、R5 跨用户会话/运行/证据）
- **新增** `backend/app/tests/integration/_v152_int_05_support.py`（共享支撑，`_` 前缀不参与分片）
- **修改** `backend/app/services/open_api_errors.py`：`toMcpToolError` 在 `code != category` 时输出 `[CATEGORY] CODE: message`
- **修改** `backend/app/tests/unit/test_v14_p110_open_api_contract.py`：+1 条 reason code 契约单测
- **未改**：迁移、开关、前端、共享路由、`baseline.csv`/分片清单、任何上游模块实现、用户应用目录/问答入口

### 2.3 仍阻塞 / 待验（不代签）

| 项 | 责任方 | 复跑 / 关闭条件 |
|---|---|---|
| 正式生产/外部授权客户端与凭据、真实运维撤权动作 | 发布负责人 / 平台管理员 | 就绪后按 `rollback.md` §5 重跑并留生产回执；**禁止生产试删/试写** |
| B1 `ai_application` 统一查询入口未接线（`UNIFIED_QUERY_NOT_BOUND` 恒在） | A1 / B1 | 接线后复跑三端契约用例，断言该降级原因消失 |
| 真实 Oracle THBI / MES 业务源与时区/超产/零计划口径 | 采购/生产负责人 + DBA | 提供获准源与映射后复跑；当前为合成样本 |
| J04 策略裁决（整条隔离 vs 保留授权事实+重算）/ J07 治理角色 / J08 存量口径 | 业务+安全 / 签署人 | 裁决后复跑并回填 `permission-replay.csv` 对应行；**不签 G1，不代签** |
| APP-02 前端/浏览器走查（界面端） | APP-02（A6） | 本包不建用户目录/不改问答入口；`end=internal` 为应用内入口契约回执，浏览器证据由 APP-02 交 |
| 接收方回执（A1 / A3 / D3 / D1 / 发布负责人） | 各接收方 | 按 §5 表回填 |
| CI 基线重算（2 个新 integration 文件 / 9 节点 + 1 个 unit 节点） | B5（INT-08） | 合并后统一重算；本包未改基线 |

## 3. 交付物

- 归档六件套：`baseline.md` / `design.md` / `tasks.md` / `verification.md` /
  `rollback.md` / `summary.md`
- **`two-apps-three-ends.csv`**：2 应用 × 内部（界面/应用内入口）/ REST / MCP = 6 份同快照回执
- **`revocation.md`**：撤授权/停用/不复活/恢复/会话终止/关端口与恢复 + 审计与副作用核对
- **`permission-replay.csv`**：R5 策略 × 角色 × 入口 × 回执（38 行；含未决待验行，不签 G1）
- **`identity-samples.csv`** + `deliverables/identity-samples.json`：普通/灰度/无权/撤权身份样例（9 类）
- `deliverables/revocation-receipts.json`、`deliverables/sdk-example-receipts.json`、
  `deliverables/rejection-samples.json`
- `tools/probe_v152_int05.py`：隔离探针（真实 uvicorn + 真实 SDK 子进程；库名守卫
  `qa_metadata_test_*`；令牌不落盘）

## 4. 验收结论

见 `tasks.md` §2（C01–C09）与 §5（R5/R10）。摘要：

- **C01 通过**（默认拒绝 503/403 + 发现面隐藏，不记联调成功）
- **C02 通过**（跨应用运行号 403/404 同形不泄露、冒用组织 403、admin 不兜底）
- **C03 通过（隔离环境；统一成功链待 A3 R1 / 证据回查待 A3 R2）**（六份同快照回执一致；拒绝语义逐码一致；当前 `UNIFIED_QUERY_NOT_BOUND` 降级显式登记）
- **C04 通过**（写工具不可见不可调；存量 MCP 会话撤权下一次即拒）
- **C05 通过**（未批准目标/跨应用/禁用连接器零外发、审计无秘密）
- **C06 通过（隔离环境）**（SDK 示例退出码 0；停用甲后乙/内网正常；授权不复活）
- **C07 通过**（未绑定 503 vs 依赖不可用 503 逐码区分；LLM 不可用不编造；不扩权）
- **C08 通过（隔离环境）**（撤权→停用→恢复→会话终止→关端口/恢复；审计保留；零外发/零写入）
- **C09 通过（隔离环境）**（无权 403 / 未绑定 503 / 已绑定与内部一致 / 撤权不可取证）
- **R5 通过（隔离环境；未决不签 G1）**：旧引用/摘要/缓存/链接不泄露；复制失败无残留；
  依赖补齐后按当前权限重验；`permission-replay.csv`；J04/J07/J08 维持待签
- **R10 通过（隔离环境）**：同一发布号下界面（内部入口）/开放 API/MCP 六份回执；
  撤灰、停用、跨用户会话、取件前撤权均有证据；身份样例已交

**定向回归**：运行 A（新增 9 条 + 既有开放面/委托/MCP/unit）**93 passed（exit 0，148.45s）**；
运行 B（R5 核心 + §5 指定 `run_visibility`/`wiki_audit`）**109 passed（exit 0，372.84s）**；
累计 **202 passed / 0 failed / 0 skipped**（详见 `verification.md` §3）。探针退出码 **0**。

## 5. 下游交接与接收回执

| 接收方 | 交付物 | 关联样本/版本 | 回执 |
|---|---|---|---|
| APP-02（A6） | `identity-samples.csv` / `deliverables/identity-samples.json`、`two-apps-three-ends.csv`（internal 端即应用内入口回执） | 普通/灰度/无权/撤权身份；同快照 | **待收** |
| A3（CHAT-02） | 角色及撤权样例（`identity-samples.csv`）、`two-apps-three-ends.csv`、拒绝样例 | A1 源表 src-1/plan-1；快照 `ont06-policy-v1`/`prod-plan-policy-v1`；发布 `2026.12.1`；应用版本 1 | **待收** |
| D3（OPS-01） | 角色及撤权样例、`permission-replay.csv` | 同上；运行号/版本映射见 CSV | **待收** |
| A1（INT-04） | `two-apps-three-ends.csv`、`deliverables/revocation-receipts.json` | 同快照六回执（含 runId/executionId/rowKeysDigest/sourceDigest） | **待收** |
| B1（INT-01） | C03 消费端契约断言（`UNIFIED_QUERY_NOT_BOUND`）、`validityAt` 422 拒绝样例 | `query-contract.json` / `v152-int01-query-time-v1` | **待收** |
| D1（INT-07） | `revocation.md`、拒绝样例、`permission-replay.csv`（复用 J04/G1/matrix） | `permission-matrix.csv` 开放 API 行；J04 待签 | **待收** |
| 发布负责人 | `two-apps-three-ends.csv`、`revocation.md`、`permission-replay.csv`、`identity-samples.csv`、`rollback.md`、`deliverables/*.json` | 同上 | **待收** |

## 6. 纪律遵守

- 未 push、未开 PR、未合并；未触碰生产（未连 5433、未部署、未改生产配置、未轮换密钥）；
- 未新增/修改 alembic 迁移（head 仍 0233）；未修改 CI 基线/分片；
- 不另造用户应用目录、不修改问答入口（APP-02 范围）；
- 真实环境未就绪项保留待验，未伪造外部证据、未降级验收标准、未代签 G4/G1；
- 回执/归档无明文令牌/密钥/连接串（已扫描）；测试无 sqlite、无 mock 业务服务；
- pytest 串行纪律（`/tmp/qa_pytest_lock.py`）；测试跳过/未跑单列（见 `verification.md` §6）。
