# D05 · P0-07 跨进程撤权与缓存恢复 —— 执行清单（tasks）

> 任务书：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/D05_P0-07_跨进程撤权与缓存恢复_Harness_V1.3.md`
> 状态口径：**已有证据 / 仅补测 / 需修改 / 外部待验**

## 1. 任务书 §3 执行清单

| 编号 | 任务书要求 | 状态 | 本轮动作 | 证据 |
|---|---|---|---|---|
| **D05.01** | 同一测试库启动不同 PID，B 预热，A 分别撤权**提交**与**回滚**，绑定时钟和请求编号 | **需修改 + 仅补测** | ① worker 协议加 `requestId` 回显（G01）；② 新增 `test_d05_01_cross_process_revoke_commit_and_rollback_bound_by_request_id`：A/B 不同 PID、B 预热、A 撤权提交（版本推进 + B 稳定拒绝 + 时延绑定单调时钟）、A 恢复授权后再**回滚**（版本不变、B 仍按原有效权限服务） | `test_p0_07_v13_d05.py::test_d05_01_…` PASS；`timeline.csv` 每行带 `requestId`/`aPid`/`bPid` |
| **D05.02** | 断开监听，注入乱序通知与旧值慢读回填；模拟无缓存恢复及权威源不可用。验证撤权后旧值不能重新成为有效决定 | **仅补测** | 新增 `test_d05_02_disconnected_listener_stale_notify_and_slow_read_backfill`：断开监听（立即不健康）→ 慢读挂起 → 窗口内撤权 → 旧值晚到回填（**物理检查缓存条目挂在旧版本下**）→ 后续读取不得命中 → 重连（先订阅再同步）→ 真实 PG `NOTIFY` 注入旧序号（不回退）→ 无缓存恢复 → 权威源不可用（503） | `test_d05_02_…` PASS；`cache-recovery.md` §2 |
| **D05.03** | 在查询、流式分段、证据下载和导出前用屏障停住，提交撤权再恢复，检查后续交付及日志 | **仅补测 + 需修改** | ① 新增 `_Gate` 屏障（arm/release/超时），把流程**真正停住**（G05）；② 四条屏障用例：`…03a` 查询、`…03b` 流式分段、`…03c` 证据下载、`…03d` 导出交付（另加 `…03e` Agent 每步）；③ **需修改**：`sensitive_access_gate` 补 `event=SENSITIVE_ACCESS_DENIED`（G03，RED→GREEN） | `…03a`–`…03e` PASS；拒绝日志已在 `caplog` 中断言 |
| **D05.04** | 统计提交到首次拒绝的时延、样本数、最大值与异常，复用原阈值。生产观测未知单列 | **仅补测 + 需修改（采样器鲁棒性）** | `_runLatencyGroup` 加 `scenario`/`requestIdPrefix` 与 `P007_TIMELINE_OUT` 落盘（G02）；`test_d05_04_propagation_timeline_under_threshold` 跑三场景 × 30 样本，断言样本数 30、超时 0、异常 0、max ≤ 5000ms、请求号唯一、A/B 不同 PID | `timeline.csv`（90 行）+ `evidence/propagation-summary.json`；另修：预热步加 3 次重试（实测偶发 1/90 样本作废，见 `verification.md` §4.1） |

## 2. 任务书 §4 验收矩阵

| 编号 | 验收要求 | 状态 | 绑定节点（自动化 / 可重放场景） | 本轮实测 |
|---|---|---|---|---|
| P0-07.C01 | A 事务回滚 ⇒ 版本不变，B 仍按原有效权限服务 | **已有证据 + 复验** | 既有 `test_c01_rollback_does_not_advance_version` ＋ 新 `test_d05_01_…` 的第 ⑤ 段（回滚后版本不变、B 仍放行） | PASS |
| P0-07.C02 | A 提交、B 正常监听 ⇒ 普通缓存 5s 内失效 | **已有证据 + 复验** | `test_c02_t06_normal_propagation_under_5s` ＋ `test_d05_04`（v13_normal 30 样本） | PASS，max **341.08 ms** |
| P0-07.C03 | B 丢通知 ⇒ 权威核对仍满足时限 | **已有证据 + 复验** | `test_c03_t06_lost_notification_under_5s` ＋ `test_d05_04`（v13_lost_notification 30 样本） | PASS，max **1028.25 ms** |
| P0-07.C04 | B 收到旧序号 ⇒ 不回退且不覆盖新值 | **已有证据 + 补测** | 既有 `test_c04_stale_notification_never_regresses` ＋ 新 `test_d05_02` 第 ⑧ 步（真实 PG NOTIFY 注入旧序号） | PASS |
| P0-07.C05 | 权威库不可用 ⇒ 敏感请求拒绝 | **已有证据 + 补测** | 既有 `test_c05_authority_unavailable_denies_sensitive` ＋ `test_d05_02` 第 ⑪ 步 ＋ `test_d05_05` 第 ④ 步 | PASS（`TableAclUnavailable`） |
| P0-07.C06 | 已生成未领取的导出 ⇒ 撤权后下载失败 | **已有证据 + 补测** | 既有 `test_c06_export_download_fails_after_revocation` ＋ 新 `test_d05_03c`（领取失败且未标记已领取） | PASS |
| P0-07.X01 | 授权读取中途撤权后旧响应晚到 ⇒ 不能写回可用的旧许可 | **已有证据 + 补测** | 既有 `test_x01_stale_read_result_never_becomes_usable_after_revocation` ＋ 新 `test_d05_02`（**物理断言**缓存条目挂在旧版本下且不被命中） | PASS |
| P0-07.X02 | 同日采购筛选不变但身份改变 ⇒ 无跨用户缓存复用 | **已有证据 + 复验** | 既有 `test_x02_same_filter_different_identity_never_reuses_cache`（V1.2 已在 main，未改动） | PASS（回归集内） |
| **P0-07.V13-01** | 事务回滚不产生无效撤权，已提交撤权后的**敏感交付为 0** | **本轮取证** | `test_d05_01`（提交/回滚两段）＋ `test_d05_03a/03b/03c/03d/03e`（五个交付点的撤权后交付计数 = 0：查询 0 次放行、流式第二段 0 次放行、证据领取 0 次、导出字节 0 字节、Agent 步骤 0 次放行） | PASS，见 `verification.md` §3 |
| **P0-07.V13-02** | 同问不同身份不串缓存，监听恢复不复活旧权限 | **本轮取证** | X02（既有）＋ `test_d05_02` 第 ⑨ 步（监听恢复后仍拒绝）＋ `test_d05_02` 第 ⑥ 步（缓存回填不复活） | PASS，见 `verification.md` §3 |

## 3. 任务书 §6 交付与退出条件

| 项 | 状态 | 说明 |
|---|---|---|
| 专项交付 `timeline.csv` | **已产出** | 90 行样本（3 场景 × 30），含请求编号 / 双 PID / 版本 / 时延 / 异常标记 → D07 |
| 专项交付 `cache-recovery.md` | **已产出** | 缓存清单、失效链、乱序/慢读/无缓存/权威不可用四类恢复结论 → D07 |
| 回退演练 | **已执行** | `test_d05_05_rollback_drill_cache_disabled_authoritative_only`：停用决策缓存 ⇒ 走权威复核 ⇒ 撤权立即拒绝；权威不可用 ⇒ 拒绝敏感交付 |
| 六件套归档 | **已产出** | `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md` + `timeline.csv` + `cache-recovery.md` + `evidence/propagation-summary.json` |
| 生产放行 | **不适用** | 本包未部署生产；生产传播时延 / 监听健康率 = **unknown** |

## 4. 未执行 / 外部待验

| 项 | 原因 | 复跑命令 |
|---|---|---|
| 生产传播时延、监听健康率、真实多实例扇出 | 本包只在同机双进程 + 隔离测试库测量，**未**部署生产 | 生产部署后按 `cache-recovery.md` §4 的观测口径采集 |
| 多副本 / 多节点（容器编排）下的失效传播 | 本机只有一台 PG + 一个监听实例；生产为多容器 | 需在生产预发环境按 `cache-recovery.md` §4 复跑 |
| D07 的 PDF 跨线联验 | 归 D07 | 见 `cache-recovery.md` §5 交接项 |
| D06 / A03 未合并分支的联测 | 未合并分支不作为依赖 | — |
