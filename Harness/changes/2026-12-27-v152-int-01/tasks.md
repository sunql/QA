# B1 · INT-01 统一查询与关联有效时点 · Tasks（T01 → Δ → T02～T08 / C01–C09）

代码提交：`8fcb18b1`（基线 `31f910ee`）。无迁移。证据详见 `verification.md`。

## 1. 分步实施清单

| 任务 | 状态 | 内容与证据 |
|---|---|---|
| INT-01.T01 建立差异表 | 完成 | `baseline.md` §3：逐项标记已满足 / 缺能力 / 缺证据 / 阻塞及责任方；实际 HEAD `31f910ee`、开关、隔离环境、迁移 head `0232`、角色与真值 |
| INT-01.Δ 时点与行集一致 | 完成（隔离环境） | 新增 `validity_time.py` 唯一服务；`validityAt` 经检索传到 `resolveEffectiveRelations`，同时过滤 `entityKeys` 与 `related_entities`；统一语义查询/legacy/两阶段检索缓存纳入发布号、时点、组织（identity/orgCodes）、数据戳；逐入口调用核实见 `deliverables/consumer-inventory.md` |
| INT-01.T02 定位断点并先交样例 | 完成 | 断点定位：`resolveEffectiveRelations` 已支持 `validityAt` 但**无生产调用方传入**；`document_search` 未传、面板读墙钟 `_now()`、检索链路无字段、统一缓存无时点/解析后发布号。四组边界证据：`deliverables/boundary-diff.csv` + `test_relation_validity_four_boundary_knowledge_and_retrieval`；协议版本 `v152-int01-query-time-v1`；拒绝样例见 `query-contract.json.rejectionSamples`；当前可用范围见 `query-contract.json.currentUsableRange` |
| INT-01.T03 增量接入 | 完成（默认关，显式参数可用） | 固定一次请求业务时点（`ExecutionContext.shared`）、时区 `Asia/Shanghai`、发布号进统一查询缓存；向检索传 `validityAt`；同步过滤 `related_entities` 与 `entityKeys`；按版本/时点/授权范围/数据戳隔离缓存；保留旧开关兼容（未启用时旧调用形态逐字不变）。新增断言覆盖已确认差异（边界 5 点 + 缓存键隔离 + 旧路径兼容） |
| INT-01.T04 异常与恢复 | 部分完成 / 待验 | 跨行等量调整、版本切换、入口回退、旧缓存失效（统一路径）有既有与新增证据；**完整 manifest 解释计划四列对照待验**（夹具为最小发布行，交 C1/下游）；实发 SQL 构建函数同源；生产缺状态继续拒绝（C01） |
| INT-01.T05 完整走查 | 部分完成 | 无界面任务：命令、原始摘要与退出码见 `verification.md`；检索/对象知识/工作台已实测；chat 数字查询、AI 应用、外部 REST/MCP 与真实浏览器走查待联调（依赖 A1/D2/C1 与业务身份） |
| INT-01.T06 执行场景回归 | 完成（隔离环境；缺实例/联调项单列） | C01–C09 逐行见文末与 `verification.md`；复用 #288 九条集成用例并重跑，新增边界与缓存隔离用例 |
| INT-01.T07 跨包联验 | 独立验证完成 / 回执待收 | 已交付 `query-contract.json`、`boundary-diff.csv`、`consumer-inventory.md` 给 A1 / B2 / B3 / D2；各包回执待回填 |
| INT-01.T08 回退与移交 | 完成 | `rollback.md`：逐入口关闭 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` / `UNIFIED_SEMANTIC_QUERY_ENTRIES` / 检索开关；清缓存步骤；回退后复验清单；过期关系不参与回答（启用时）、跨组织缓存不命中、状态缺失继续拒绝 |

## 2. 验收矩阵（C01–C09）

| 编号 | 处置 | 输入与操作 | 必须断言 | 本包动作与结论 | 证据节点 |
|---|---|---|---|---|---|
| INT-01.C01 | 验 | THBI 缺组织或状态映射 | 返回不可用及可诊断原因，不能给零值 | **通过（隔离环境）**：复用 #288 `test_c01_*`（缺组织/缺状态两参数）重跑；生产 THBI 映射仍 `unknown`（待验） | `test_v15_int_01_unified_semantic_query.py::test_c01_missing_binding_keys_unavailable_never_zero` |
| INT-01.C02 | 复 | D1 多次收货、D6 冲销、D5 跨组织同号 | A 共 60，D4 异常单列，关闭行排除 | **通过（引用复用，已重跑）**：预算/重跑逐项一致 | `test_v15_int_01_unified_semantic_query.py::test_c02_truth_d1_d7_and_excluded_rows_both_entries` |
| INT-01.C03 | 联 | A 甲和 A+B 分别查询 | 1 行 30、3 行 140，行键和单位相同 | **部分通过**：工作台汇总/下钻两入口行键与单位一致（已重跑）；chat/app/rest 真实跨入口联调待 A1/D2 | `test_v15_int_01_unified_semantic_query.py::test_c03_supplier_and_scope_expansion_same_rows_and_unit` |
| INT-01.C04 | 改 | D1 补收 30，再做跨行等量调整 | 先剩 D6，后者即使总量不变也不能返回错误行 | **通过（统一路径）**：既有行级 dataStamp 用例重跑 + 新增 `validityAt`/`semanticReleaseId` 缓存键隔离断言 | `test_c04_c09_row_level_digest_survives_equal_total_adjustment`；`unit::test_validity_at_and_release_id_isolate_cache_and_hash` |
| INT-01.C05 | 改 | 切版中恢复旧会话，夹入未发布定义 | 版本可追溯，草稿不参与，拒绝不降权 | **通过（隔离夹具）**：既有用例重跑；真实 INT-02 切版联调待 C1；`validityAt` 不绕过钉住草稿拒绝（拒绝发生在执行前） | `test_v15_int_01_unified_semantic_query.py::test_c05_draft_never_participates_pinned_rejected_active_traceable` |
| INT-01.C06 | 联 | 构造异常数量、不同单位和失效规则 | 异常按批准口径单列，异单位不合计，错误不吞没 | **通过（隔离 PG）**：复用既有用例重跑；Oracle/MySQL 待 B3 | `test_v15_int_01_unified_semantic_query.py::test_c06_mixed_units_not_summed_and_errors_not_swallowed` |
| INT-01.C07 | 复 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | **通过（引用复用，已重跑）** | `test_v15_int_01_unified_semantic_query.py::test_c07_permission_and_unavailable_dependency` |
| INT-01.C08 | 改 | 逐入口关闭新查询，只有经同权验证的旧路径可用，否则明确不可用 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | **通过（隔离环境，范围限制）**：既有逐入口回退重跑；新增旧路径 `validityAt` 兼容断言与逐入口 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 开关断言（未列入口保持旧调用形态）；六入口真实回退待联调 | `test_c08_per_entry_rollback_restores_old_path`；`unit::TestValidityTimeContract`；`unit::test_request_validity_at_switch_is_per_entry_and_fixed_once` |
| INT-01.C09 | 改 | 两行等量反向调整，保持总量不变，重查下钻 | 新行集与源一致，不能用总量相同掩盖旧缓存或将解释成功当成执行成功 | **通过（统一路径）**：行级 dataStamp 用例重跑；新增时点进入 `queryHash`/缓存键断言；旧路径无行级戳仍为已登记差异 | `test_c04_c09_row_level_digest_survives_equal_total_adjustment`；`unit::test_validity_at_and_release_id_isolate_cache_and_hash` |

## 3. 新增/修改测试节点汇总（交 B5）

**未新增 integration 测试文件**（不触发新文件重算）；修改既有文件：

| 文件 | 新增节点 |
|---|---|
| `backend/app/tests/integration/test_v14_ont04_knowledge_evidence.py` | `test_relation_validity_four_boundary_knowledge_and_retrieval`（+1 节点） |
| `backend/app/tests/integration/test_v15_int_01_unified_semantic_query.py` | `test_validity_at_query_param_derives_business_day_and_isolates_hash`（+1 节点） |
| `backend/app/tests/unit/test_v14_ont04_relation_validity.py` | `test_protocol_version_is_frozen`、`test_parse_validity_at_preserves_instant_and_business_zone`、`test_parse_validity_at_rejects_invalid_input`(×4 参数)、`test_resolve_query_time_request_vs_now`、`test_request_validity_at_explicit_always_wins_over_switch`、`test_request_validity_at_switch_is_per_entry_and_fixed_once`、`test_workbench_entry_switch_fixes_validity_at_in_normalize_params` |
| `backend/app/tests/unit/test_v15_int_01_unified_semantic_query.py` | `test_validity_at_and_release_id_isolate_cache_and_hash` |
| `backend/app/tests/unit/test_v14_a02_retrieval_port_binding.py` | `TestValidityTimeContract::test_port_path_forwards_validity_at_and_cache_is_timed_isolated`、`::test_legacy_path_forwards_validity_at_only_when_present`、`::test_switch_default_fixes_validity_at_per_entry` |

> 既有 integration 文件节点数变化会使后端 job 汇总计数变化，交 B5 在冻结候选时按实际重算；本包不自行调分片或改覆盖率。
