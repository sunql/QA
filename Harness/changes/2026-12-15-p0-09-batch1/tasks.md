# P0-09 V1.2 任务清单（T01–T08）

| T | 状态 | 本批动作 / 复用 | 证据 |
|---|---|---|---|
| T01 资产标识与策略收窄（增量） | 完成（消费 P1-03 V1.2） | 接 P1-03 逐步依赖：多步回答按**逐步**指纹判定（任一 step narrowed ⇒ 整条隔离）；旧聚合/图表/附件不再展示受限值 | `test_p103_dependency_contract.py::test_x01_two_step_narrowed_first_step_isolated_whole_answer`（P1-03 分支）；`J01-J08.csv` |
| T02 统一可见内容（优先修复） | 完成（**含新修复**） | ① **复制前逐条可见性过滤**（不可见回答 ⇒ 中性占位 + 清空图表/引用/计划/步骤/trace；**保留 SQL + 执行时指纹**作为可复核的依赖证据 —— 与 P1-03.T02 契约对齐，见 `design.md §5`）；② **PDF 交付前复核确切依赖**（此前只在生成前复核 ⇒ 窗口内撤权仍交付旧字节） | `test_p0_09_batch1_recheck.py::test_t02_fork_copies_only_visible_answers`、`::test_t02_fork_of_all_hidden_session_returns_empty_result`、`::test_x02_export_revoked_between_build_and_delivery_delivers_no_bytes`；`fork-atomicity.md`、`pdf-recheck.md` |
| T03 复制与管理员边界（优先修复） | 完成（**含新修复**） | 副本写入与归属登记**同一事务**（此前分属两事务 ⇒ 登记失败留孤立副本）；复制口径比读更严（仅公共副本 / 本人独占）保持不变 | `test_p0_09_batch1_recheck.py::test_x01_fork_registration_failure_leaves_no_orphan`、`::test_t03_concurrent_forks_are_isolated_from_source`；`fork-atomicity.md` |
| T04 核心测试集合（交接） | 完成（交接给 P0-06） | 本批新增套件 `test_p0_09_batch1_recheck.py` 等已登记在 `J01-J08.csv`；**门禁文件仅 P0-06 维护**，本包不并行修改 `.github/ci-core-test-set.json` | `J01-J08.csv`；`G1-checklist.md` §4.4 |
| T05 测试豁免（复用） | 完成（复用） | 引用 P0-06 零豁免核对结果（`ci-known-flaky-tests.json` entries=[]）与独立差异裁决；本包未新增豁免 | `Harness/changes/2026-12-14-p0-06-batch1/` |
| T06 连续迁移（联合验证） | 完成（本批无需新迁移） | 本批**无迁移**（复用既有表与列）；0205→实际头的连续升级与恢复演练由 P0-06/P0-09 联合批次负责，本包只提供 P1-03「无新迁移」的说明 | `design.md §1`（无迁移）；P0-06 基线记录 |
| T07 同版联合回归（联合验证） | 后置（待最终候选冻结） | 本包分支未合入 main ⇒ 同 SHA 三轮须在**最终候选**冻结后由 P0-06 跑；本包不自行拼接旧 SHA | `G1-checklist.md` §5 |
| T08 存量核查准备（交付） | 完成（交接物） | 汇总 P0-01 调度身份（**生产数未知，单列**）、P0-08 归属隔离、P0-07 延迟与权威故障、P1-03 逐步依赖 ⇒ G1 清单 | `G1-checklist.md` §2/§3；P0-01 `scheduler-check.md`；P0-07 `propagation.csv`/`delivery-timeline.md` |
