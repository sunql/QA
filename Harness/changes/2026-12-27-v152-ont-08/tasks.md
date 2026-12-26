# V1.5.2 C4 · ONT-08 任务清单与 C01–C09 映射

> **口径以 2026-12-27 第二批 APP-02 增补版总控为准**（`docs/1220/QA_Harness_V1.5.2_Batch2_APP02/00_总控与派单顺序.md`）：
> 先复验已合并 #308 发起入口、先做审阅与驳回；已发布类关系先测；规则候选等 **B2 协议**；
> 同批新类关系等 **C3 的 R4**；时点等 **C2 的 R3**；模型端点不可用时只签契约结果（本轮本地 oMLX 可用，已跑真实基线）；
> **C4 只写候选适配**（共享服务未改，按 C2→C3→C4 复核合入）。

## 0. 分步实施（T01 → Δ → T02–T08）

| 任务 | 状态 | 证据 |
|---|---|---|
| ONT-08.T01 差异表 | ✅ | `baseline.md`（HEAD / 开关 / 隔离环境 / 迁移头 / 角色 / C01–C09 差异） |
| ONT-08.Δ 发起建模与候选采纳 | ✅ / 部分待联 | 复用 #308（`f6556af3`，未重做）；RELATION 接 C1 `SEMANTIC_RELATION`；RULE 等 B2 审阅契约（未落 main ⇒ 登记待联）；真实模型基线见 `verification.md` + `candidate-score.csv` |
| ONT-08.T02 定位断点并先交样例 | ✅ | **先复验 #308 发起入口**：`ontologyModeling.test.tsx`（发起建模 POST /runs、403 显式提示且按钮禁用、备注不串行）＋ `test_non_admin_cannot_start_list_or_void`；**先做审阅与驳回**：`test_v15_ont08_modeling.py` 的 accept/modify/merge/reject 与 `test_reject_then_reextract_then_accept_another_only_drafts`；`modeling-trace.json`（协议 `v152-int02/1.0` + 成功/拒绝样例） |
| ONT-08.T03 增量接入 | ✅ | 已发布类关系接 C1（`SEMANTIC_RELATION`）；规则保留 409 等 B2；保留来源/理由/相似对象/驳回/审阅号；拒绝历史不覆盖；提示 v3 与 C1 白名单同源 |
| ONT-08.T04 异常与恢复 | ✅ / 部分待验 | 撤权 / 超时重试 / 重复采纳 / 无自动发布用例；真实模型 `baseline_run.py` 已跑（prompt v3，本地 oMLX `Qwen4-35B-A3B-4bit`）；执行前（v2 暴露 ONE_TO_MANY 越界）/ 拒绝时 / 恢复后记录见 `verification.md` |
| ONT-08.T05 完整走查 | ✅（接口/组件） / 浏览器待验 | 发起（选表/选文档）、审阅、驳回、草稿回读在面板与集成用例验证；**真实浏览器走查（窄屏/键盘/截图）待验**（本地无隔离部署） |
| ONT-08.T06 执行场景回归 | ✅ | C01–C09 逐行见 §1；新增 15 条集成用例 + 更新 1 条既有关系用例 |
| ONT-08.T07 跨包联验 | ✅ / B2·C3·C2 待联 | `modeling-trace.json`、`candidate-score.csv`；C1 消费成功 + 拒绝样例；B2 协议未就绪（独立验证已完成）；同批新类关系等 C3 R4；业务时点等 C2 R3；A5 交付待回执 |
| ONT-08.T08 回退与移交 | ✅ | `rollback.md`；停生成保留人工决定、批量作废、C1 草稿撤销、审计保留 |

## 1. 验收矩阵 C01–C09 逐条

| 编号 | 处置 | 结论 | 必须断言 / 实测 | 证据（测试节点 / 路径） |
|---|---|---|---|---|
| ONT-08.C01 | 联 | **通过** | 不发送无权内容、不泄露名称和数量 | `test_v152_ont08_modeling.py::test_scope_excludes_expired_and_restricted_documents`、`::test_run_with_mixed_restricted_documents_sends_only_authorized_ids`；表授权复用 `test_v15_ont08_modeling.py::test_scope_excludes_tables_the_actor_cannot_access` |
| ONT-08.C02 | 复 | **通过** | 缺来源 / 字段越界 / 脚本 ⇒ 标 INVALID、不执行、不采纳、保留计量 | 复用 `unit/test_v15_ont08_modeling.py::test_candidate_without_source_is_invalid` / `::test_candidate_with_out_of_range_field_is_invalid` / `::test_candidate_with_script_payload_is_invalid`、`integration/test_v15_ont08_modeling.py::test_candidate_without_source_cannot_be_accepted` / `::test_script_payload_candidate_is_invalid_and_never_executed`；补 `test_v152_ont08_modeling.py::test_unparseable_reply_records_metering_and_retry_recovers`；真实模型基线 4 条 INVALID（`modeling-trace.json.realRun.invalidCandidates`） |
| ONT-08.C03 | 复 | **通过** | 同表同文档重复运行不产生重复候选；历史拒绝可查 | 复用 `test_v15_ont08_modeling.py::test_rerun_same_scope_does_not_duplicate_candidates` / `::test_reject_keeps_history_and_reextract_does_not_revive`；补 `test_v152_ont08_modeling.py::test_rerun_same_table_and_document_does_not_duplicate_candidates` |
| ONT-08.C04 | 改 | **通过**（RULE 待 B2） | 对象/关系只入草稿；规则转审阅（当前 409 等 B2）；运行版本未变 | `test_v15_ont08_modeling.py::test_accept_creates_draft_and_leaves_effective_ontology_unchanged`、`::test_relation_candidate_creates_semantic_relation_draft`、`::test_rule_candidate_is_not_draftable`；`test_v152_ont08_modeling.py::test_relation_candidate_accepts_with_c1_contract_and_draft_readback`（含 `GET /knowledge-drafts/{draftKey}` 回读）、`::test_relation_candidate_without_live_endpoint_is_rejected`、`::test_rule_candidate_remains_blocked_pending_b2_review_contract` |
| ONT-08.C05 | 联 | **通过** | 生成后撤权不可见失权原文；超时重试不重复入库 / 不漏计调用 | `test_v152_ont08_modeling.py::test_revoked_document_candidate_becomes_invisible_through_api`、`::test_table_revocation_hides_candidate_for_non_admin_actor`、`::test_model_timeout_records_failed_run_and_retry_does_not_duplicate`、`::test_unparseable_reply_records_metering_and_retry_recovers` |
| ONT-08.C06 | 验 | **通过（首轮基线，非正式准确率）** | 与人工真值逐类比对：正确 / 漏项 / 误判 / 采纳分母 / 耗时；不以样例代替正式准确率 | 复用 `test_v15_ont08_modeling.py::test_baseline_reports_reproducible_numbers` / `::test_baseline_is_null_adoption_rate_when_nothing_decided`、`unit/test_v15_ont08_modeling.py::test_evaluation_*`；真实模型重跑见 `candidate-score.csv`、`verification.md §3` |
| ONT-08.C07 | 复 | **通过** | 权限不足 / 依赖不可用 ⇒ 拒绝或报告待验；不扩权；不把未知状态当成功 | 复用 `test_v15_ont08_modeling.py::test_non_admin_can_neither_read_nor_decide_candidates`；补 `test_v152_ont08_modeling.py::test_non_admin_cannot_start_list_or_void`、`::test_missing_model_config_is_rejected_and_creates_no_run`；前端 `ontologyModeling.test.tsx`「建模接口 403 ⇒ 显式提示需要管理员权限」 |
| ONT-08.C08 | 联 | **通过** | 停生成保留人工决定；未发布候选按批作废；恢复后重跑、保留审计及最新撤权、无新增业务副作用 | `test_v152_ont08_recovery.py::test_stop_generation_keeps_manual_decisions_and_restores`、`::test_batch_void_skips_decided_and_stays_void_on_reextract`；C1 `revoke` 撤回未发布草稿 |
| ONT-08.C09 | 联 | **通过** | 驳回历史可追踪；采纳另一条仅改草稿且不触发发布 | `test_v152_ont08_recovery.py::test_reject_then_reextract_then_accept_another_only_drafts`；复用 `test_v15_ont08_modeling.py::test_reject_keeps_history_and_reextract_does_not_revive` |

**本轮增量退出条件**：发起、审阅、草稿回读均可在界面完成（组件测试 + 构建 + 后端接口证据），未授权、未批准的结果不进入生效版本（`ontology_class` / `ontology_relation` / `semantic_release` 接受前后不变；无自动发布路径）。**真实浏览器走查待验**（见 `verification.md §6`）。

## 2. 复用 / 修改 / 阻塞 / 下游

- **复用**：候选提取与评估（0230）、C1 草稿服务、#308 发起入口与权限提示、`modeling_redaction`。
- **实际修改**：`modeling_review.py`（关系映射 + 批量作废）、`ontology_modeling.py`（actor 过滤 + void 端点 + 事件/处置闸门）、`ontology_modeling_models.py`（VOID 冻结）、`schemas/ontology_modeling.py`、`modeling_prompt.py`（v3 关系类型白名单）、前端 5 文件（RELATION 放开 / 文档选择 / 草稿回读 / i18n）、测试 4 文件 + 2 新集成文件 + 1 helper。
- **剩余阻塞 / 待联**：B2（RULE-01）审阅协议未合入 main；**同批新类关系等 C3 的 R4**（已发布类关系已测，同批新类端点 422 `UNKNOWN_CLASS`）；**业务时点等 C2 的 R3**；真实浏览器走查待验；表级撤权 HTTP 面受 admin-only 旁路限制（服务层已验证）。
- **下游**：C1（已消费 `v152-int02/1.0`，成功 + 拒绝样例见 `modeling-trace.json`）；B2（待联）；C3（同批新类端点解析样本待 R4）；C2（时点/稳定键待 R3）；A5（`candidate-score.csv` + `modeling-trace.json` 已交付，回执待收）。
