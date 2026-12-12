# P0-07 任务清单（T01–T08）

复核前先读本文件；每项状态以实际运行结果为准。

| 编号 | 状态 | 实际改动 | 证据 | 下一步 |
|---|---|---|---|---|
| T01 复现跨进程旧值 | **DONE** | 两个独立进程 worker（`app/tests/integration/p007_worker.py`）：B 预热缓存，A 独立事务撤权。B 关监听 + 60s 轮询 ⇒ 撤权后仍返回旧允许值；`pollOnce` 后拒绝。记录不同 PID。禁用同进程协程替代。 | `test_t01_cross_process_stale_value_is_reproduced` PASSED；`evidence/p007_acceptance_run.txt` | 无 |
| T02 版本粒度 | **DONE** | 新增统一单调版本表（0207）；逐入口接入 `bumpPolicyVersion`（见 `design.md` §3 表）。共同负责人：平台后端；分域优化另行评审。 | `test_t02_write_entry_points_advance_version` PASSED；迁移/回填脚本改动 | 分域失效（可选）另行评审 |
| T03 事务更新与通知 | **DONE** | 事务内原子 `INSERT..ON CONFLICT DO UPDATE..RETURNING`；事务性 `pg_notify`；独立 asyncpg LISTEN；启动先订阅再同步。回滚不推进（C01）；旧序号不回退（C04）。 | C01/C04 PASSED | 无 |
| T04 断线与缓存竞争 | **DONE** | 掉线立即 `healthy=False` + 清缓存；重连先订阅再读权威；1s 周期权威核对；缓存 key 绑定版本；业务结果 key 绑定版本。 | C03/reconnect 组、C04、T08 PASSED | 无 |
| T05 敏感操作复核 | **DONE（边界见未闭环）** | 执行边界（每次 `execute_read_only`）改权威读；导出前逐会话数据源复核；调度启动 health 闸；流式查询发送前复核；已生成交付物领取闸；历史回放复核 API（供 P0-08）。 | `test_c06_...`、`test_t05_t07_...` PASSED | 文档下载（文档 ACL）不属表权限，未接表版本闸 |
| T06 传播延迟量化 | **DONE** | 同机父进程记录 A 提交回执单调时钟，B 每 100ms 核验、连续 3 次稳定拒绝；每组 30 样本。 | 见 `verification.md` §T06 | 无 |
| T07 联合长任务 | **DONE** | 四个同步屏障：查询交付前 / Agent 两步间 / 导出生成后 / 历史引用打开前；撤权后交付数=1（撤权前唯一一次），第二工具调用=0；全新服务实例不恢复旧授权；重新授权后通过。 | `test_t05_t07_...` PASSED | 无 |
| T08 无缓存回退 | **DONE** | 监听不健康 ⇒ `resolveEffective` 每次读权威；执行边界始终权威读；默认 TTL 2s；禁止恢复 60s 窗口。 | `test_t08_...` PASSED；`DEFAULT_CACHE_TTL_SECONDS=2.0` | 生产观测：监听健康率与延迟 |
| C01–C06 | **DONE**（C06 为单请求导出的二次交付语义，见 verification） | 详见 `verification.md` | 11 passed / exit 0 | 测试负责人复核 |

## 新增 / 修改文件

**新增**
- `backend/alembic/versions/0207_permission_policy_version.py`
- `backend/app/services/policy_version_service.py`
- `backend/app/services/permission_cache_monitor.py`
- `backend/app/services/sensitive_access_gate.py`
- `backend/app/tests/integration/p007_worker.py`
- `backend/app/tests/integration/test_p0_07_acceptance.py`

**修改**
- `backend/app/domain/models.py`（`PermissionPolicyVersion`）
- `backend/app/main.py`（lifespan 启停监听器）
- `backend/app/services/data_permission_service.py`
- `backend/app/services/data_access_guard.py`
- `backend/app/services/data_permission_grant_service.py`
- `backend/app/services/identity_service.py`
- `backend/app/services/datasource_service.py`
- `backend/app/services/pending_delivery_query.py`
- `backend/app/api/v1/session.py`
- `backend/app/services/agent_scheduler_service.py`
- `backend/app/services/chat_stream_query.py`
- `backend/scripts/p0_01_asset_key_backfill.py`
- `backend/app/tests/integration/test_table_acl_end_to_end.py`（仅 TTL 断言）
- `backend/app/tests/unit/test_data_permission_service.py`（TTL 注入值）
