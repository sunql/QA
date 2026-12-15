# P0-07 V1.2 任务清单（T01–T08）

| T | 状态 | 本批动作 / 复用 | 证据 |
|---|---|---|---|
| T01 复现跨进程旧值（R1） | 完成（复用 + 复跑） | 复用 phase-a `p007_worker.py` 双进程（不同 PID、同一权威 PG）：B 预热命中，A 撤权后旧值可复现，pollOnce 后拒绝 | `test_t01_cross_process_stale_value_is_reproduced` PASS |
| T02 确定版本粒度（R1） | 完成（清单 + 补清失效注册） | 输出 `cache-scope.md`：决策缓存/结果缓存/历史引用/交付台账各自 key、失效条件、退出清理；明确单调版本 ≠ 策略指纹；结果缓存纳入默认失效回调 | `cache-scope.md`；`permission_cache_monitor.py`、`pending_delivery_query.py` |
| T03 事务更新与通知（R2） | 完成（复用） | 事务内 bump + 提交/回滚（C01）、旧序号不回退（C04）、重复/旧通知忽略；写入口矩阵全部推进版本 | `test_c01_rollback_does_not_advance_version`、`test_c04_stale_notification_never_regresses`、`test_t02_write_entry_points_advance_version` PASS |
| T04 断线与缓存竞争（R2） | 完成（复用 + X01/X02 补测） | 掉线立即不健康+清缓存、重连先订阅再同步；1s 周期核对；新增 X01 慢读中途撤权旧响应不可命中、X02 身份维度隔离 | `test_t03`/`t06_reconnect`/`c03`、`test_x01...`、`test_x02...` PASS |
| T05 敏感操作复核（R2） | 完成（复用） | 执行前/生成后/交付前/历史回放四个权威复核屏障；失权拒绝、权威库不可用 503；PDF 会话导出接入交 P0-09（已提供夹具） | `test_t05_t07_long_task_barriers_stop_after_revocation`、`test_c05_authority_unavailable_denies_sensitive` PASS；`p007_barrier_fixture.py` |
| T06 量化传播延迟（R3） | 完成（复测并落 CSV） | 正常/丢通知/重连各 30 样本，≤5000ms 全过；逐样本输出 `propagation.csv` 与汇总 JSON | `propagation.csv`、`evidence/propagation-summary.json`、§verification |
| T07 联合长任务（R3） | 完成（复用 + 时间线） | 长查询/流式后续帧/调度/导出/历史引用撤权后阻断；恢复后按当前策略重算；输出 `delivery-timeline.md` | `test_t05_t07...`、`delivery-timeline.md` |
| T08 验证无缓存回退（R4） | 完成（复用 + 故障样本） | 停监听 ⇒ 每次权威读；TTL=2s；权威不可用 503；交付时间线与故障样本归档 | `test_t08_no_cache_fallback_reads_authoritative_each_time`、`delivery-timeline.md` |
| C01–C06 / X01 / X02 | 全部通过 | 见 verification.md | 13 条验收（含新增 X01/X02） |
