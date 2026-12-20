# D10 · 执行清单（tasks）

> 对照任务书 §3。状态：☑ 完成 / ◐ 部分 / ☐ 未做（附理由）。
> 每项的证据见 `verification.md`；逐条裁决见 `verdict-table.md`；交作者的差异见 `diff-list.md`。

## D10.01 · 建立编号、原文、实际符号和回归节点的对照

- ☑ **完成**
- 产出：`verdict-table.md`（9 项逐条：编号 / 原文 / 实际符号 / 回归节点 / 状态 / 依据）
  + `wiki-verdict.csv`（同内容机器可读版）。
- 文件缺失的处理：**未发现文件缺失**。逐项查过路径迁移与已有 PR：
  - V27 的 `seed_menu_config.py` → 在 `backend/scripts/`（未迁移）；
  - V28/V29 的 Agent 文件 → 在 `backend/app/services/`；
  - V30 的 `model-router.md` → 在 `Harness/wiki/`；
  - V31 的 `data-model.md` → 在 `Harness/wiki/`；
  - V32 的 `chat-service-assessment.md` → 在 `Harness/wiki/`；
  - V33 的 `agent-tool-maintenance.md` → 在 `Harness/wiki/`；
  - V34 的 `DocumentQaCitationList.tsx` → 在 `frontend/src/components/documents/`；
  - V35 的两个文件 → `backend/app/services/`。
- **缺源登记**：wiki 批次提交 `88435c05` 本机**未取到** ⇒ 按任务书「按当前目录查找，
  不重建不存在的条目」处理：**只校正现存条目的陈述，不新建任何条目**。
  另：D03 原定应交的 V27/V35 同步件缺失（`Harness/changes/` 下无 `v14-d03`）⇒
  登记为「未核验」并由本包按 T1/T2 自证补齐（`diff-list.md` D-03）。

## D10.02 · 逐条核对菜单叶数、循环与返回结构、缓存与状态顺序、降级计量

- ☑ **完成**（逐条含「引用程序定义替代硬编码统计」的落点）

| 核对面 | 口径（**引用程序定义**） | 结论 |
|---|---|---|
| 菜单叶数 | `len(SECTIONS)`=13 / `len(ITEMS)`=68（`scripts/seed_menu_config.py` 模块级常量）+ 编排脚本 2 行 ⇒ 基线 83 行 | 文档写 9/60/69 ⇒ V27 已修 |
| 循环与返回结构 | `inspect.signature(run_agent_loop)`（默认 10）+ `dataclasses.fields(AgentLoopResult)`（9 字段） | 文档写 5 + 旧字段 ⇒ V28 已修 |
| 缓存与状态顺序 | 绑定缓存（`agent_binding_cache`）→ status（`_runInContext:277-293`），用「先命中哪个 409」做顺序证据 | 文档写反 ⇒ V29 已修 + 顺序钉住 |
| 降级计量 | `_callWithFallback` 的调用点枚举（purpose 三族）+ `_consumedTokens` 口径 | 文档写「zero-token / 两步」⇒ V30 已修 |

## D10.03 · 核对数据模型、路由分级、工具白名单、预览版本、Schema 指纹、指标桶

- ☑ **完成**（V35 的「指标桶」子项为 ◐，已交作者）

| 核对面 | 口径 | 结论 |
|---|---|---|
| 数据模型 | Neo4j `unified_id` + 实际属性集；Milvus 6 个集合常量 + v2 四集合 | V31 已修 |
| 路由分级 | 生产写路径的 `routing_layer` 取值集合（AST 扫描）= {L1, L1C, L1B, L2, L4} | L3 恒空 ⇒ 桶残留交 A 线（D-01） |
| 工具白名单 | `len(BUILTIN_HANDLERS)`=17 / `len(NL2SQL_HANDLERS)`=1 / `len(ARG_EXTRACTORS)`=15 / `len(READ_ONLY_HANDLER_REFS)`=17 | V33 已修（原声明「19」也不准） |
| 预览版本 | `documents.py:325-330` + 既有集成测试 | V34 已修（前端测试注释残留 ⇒ D-02） |
| Schema 指纹 | `hashlib.sha256`（64 位） | V35 哈希侧已修 |

- **旧断言处理原则**：本包**没有删任何断言、没有把行为改回旧样子**。
  发现过时的既有断言（`test_routing_metrics_service.py` 钉住恒空 L3 桶）
  ⇒ **登记进差异清单交作者**，由作者裁决「删桶 or 保留兼容」。

## D10.04 · 纯说明与执行测试分开提交；检查链接、代码片段与真实节点

- ☑ **完成**
- **提交分离**（本包 3 个提交，测试与说明物理分开）：
  1. `e536d733` `test(d10)` —— 5 个新增 unit 守卫（**执行测试**）；
  2. `5c2540d9` `docs(d10)` —— wiki 条目 + 代码 docstring（**纯说明**，无行为改动）；
  3. `docs(d10)` —— 本归档（六件套 + 编号对照表 + 差异清单 + CSV）。
- **链接 / 代码片段 / 真实节点检查**：
  - wiki 里引用的 `file:line` 全部按**当前 worktree HEAD** 重新核对过
    （`run_agent_loop:960` / `AgentLoopResult:426` / `_runInContext:259` / `_enforcePolicies:369` /
    `chat_l4.py:42,84,39` / `documents.py:325-330` / `milvus_collections.py` 常量行 /
    `agent_tools.py:249,269,272,310` / `schema_introspection_service.py:777` /
    `routing_metrics_service.py:15` / `chat_constants.py:24`）；
  - 归档内引用的**上游交接件**均已实际存在并读过：`2026-12-17-v14-d08/d10-sync.md`、
    `2026-12-17-v14-b01/d10-sync.md`、`2026-12-17-v14-a01/d10-sync.md`、
    `2026-12-17-v14-c01/v34-d10-sync.md`；
  - 本包**未引用** `2026-12-17-v14-d09` 的 `d10-sync.md`（该目录**不存在**——
    D09 交接的是 `route-diff.csv` / `startup-matrix.csv`，与 V27–V35 无关；
    V29/V33 的权威交接件在 **D08** 的 `d10-sync.md`）。
- **测试改动与模块作者同步**：本包**未改任何他人模块的既有测试**；
  新增测试全部带 `test_v14_d10_` 前缀；发现的三处过时断言登记在 `diff-list.md`。
