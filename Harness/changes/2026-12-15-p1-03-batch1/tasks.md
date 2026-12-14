# P1-03 V1.2 任务清单（T01–T08）

| T | 状态 | 本批动作 / 复用 | 证据 |
|---|---|---|---|
| T01 冻结最小契约（增量） | 完成 | `dependency-v1.json` v1.2：四样例（单步/两步/旧记录/无数据）+ 字段字典（executionId/stepId/datasourceId/assets/fingerprint/policyVersion/integrity/可选 documentVersions/semanticReleaseId）；区分有数据缺依赖(unknown) vs 纯闲聊(status=null) | `dependency-v1.json`、`step-map.csv`、`j03-handoff.md` |
| T02 复现旧链路 | 完成（RED 锁定 + 修复回归） | 两步 A/B 不同资产/列策略：新增 `test_two_steps_record_distinct_dependencies_into_snapshot`；X01 历史隔离 RED（改动前旧聚合值直出）→ GREEN | `test_two_steps_record_distinct_dependencies_into_snapshot`、`test_x01_*` |
| T03 设计存储（增量） | 完成（无新迁移） | 复用 `steps_snapshot[].dependency` JSONB；stepId 取 `multi_step_step.id`（唯一 `(run_id, step_index)`）；同 stepId 重试覆盖只留一份；旧三列兼容；未改 0209 | `policy_decision_recorder.py`、`chat_helpers.py`；`step-map.csv` |
| T04 记录事实（增量） | 完成 | 多步执行按步包 `stepDependencyScope`；同步/流式两路收集并随汇总落库；`recordExecution` 清旧快照（新执行/续跑）；异步任务不串（X02 单测）；多源资产不丢（每步独立 assets） | `chat_multistep.py`、`chat_stream_multistep.py`、`execution_recorder.py`；`test_x02_*`、`test_two_steps_*` |
| T05 定位原文（后续登记） | 后置登记 | `dependency.documentVersions` 预留（当前空数组）；P1-02/PDF/Excel 就绪后补七类证据/页框/锚点；不伪造占位证据 | `j03-handoff.md §3` |
| T06 适配交付（联合验证） | 完成（交接） | 逐步快照读取约定交 P0-09（`j03-handoff.md`）；仅撤销 A / B 仍有权 ⇒ 复合回答按完整依赖隔离；消费方可区分未授权/缺失/可复核/有权；未在本包重写会话交付过滤 | `j03-handoff.md`；`history_visibility.py`；X01 用例 |
| T07 联合验证（本批验收） | 完成（本批范围） | 真实 PG：两步落库、缩权（指纹变化）、旧数据缺指纹 unknown、回放隔离/恢复；C05 复跑通过（J03 单步+多步） | `verification.md §2`；62 passed |
| T08 交付交接（交付） | 完成 | 字段字典 + 稳定样例 + 兼容读取 + 回退说明；标明 claim/evidence 后续接入点；报告最小快照可交接，T05 与完整 T04～08 余项仍开放 | `j03-handoff.md`、`summary.md` |
| C05 / X01 / X02 / X03 | 通过 | C05 既有 J03 + X01 多步；X01 第一步收窄隔离整条；X02 新执行/并发不残留；X03 混读缺依赖 unknown、步骤不重复 | `test_p103_dependency_contract.py`、`test_policy_decision_recorder.py` |
