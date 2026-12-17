# D05 · P0-07 跨进程撤权与缓存恢复 —— 回退方案与回退演练（rollback）

## 1. 回退演练（任务书 §6 原文：停用决策缓存，走权威复核，无法确认则拒绝敏感交付）

演练已作为**自动化节点**落地，可随时重放：

```bash
cd backend
source /tmp/qa_d05_env.sh
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_07_v13_d05.py -k "d05_05"
→ 1 passed in 2.99s     # exit 0
```

演练步骤与实测结果：

| 步 | 动作 | 实测 |
|---|---|---|
| ① | 授权 ⇒ 放行 | `_TABLE` 在授权集内 |
| ② | **停用决策缓存**：监听器 `stop()` + 丢弃单例（进程内无「已知版本」可用） | 仍按权威放行 ⇒ 决策缓存**不是**放行的必要条件 |
| ③ | 撤权提交 | **立即拒绝**（`fullAccess=False`、表不在授权集）⇒ 无 5s / 60s 宽限 |
| ④ | 权威源不可用（`readVersion` 抛错） | 敏感复核抛 `TableAclUnavailable`（**503 受控拒绝**）⇒ 不回落到过期允许值 |

演练结论：**停用决策缓存不改变判定正确性**（全部改走权威复核）；
**权威不可确认时一律拒绝敏感交付**（fail-closed），不会出现「拿旧值当允许」。

相关证据：`test_d05_02` 第 ⑩⑪ 步（同样的两条路径）、`test_c05_authority_unavailable_denies_sensitive`（既有）。

## 2. 触发条件

| # | 触发 | 处置 |
|---|---|---|
| R1 | 监听健康率异常下降 / 传播时延超阈值 | 按 §3 的**运行期回退**（停用决策缓存，走权威复核） |
| R2 | 敏感交付拒绝日志 `event=SENSITIVE_ACCESS_DENIED` 异常增多 | 按 §4 的**代码回退**（本包只加日志，判定未变 ⇒ 回退不影响安全性） |
| R3 | `test_d05_05` 回退演练用例本身变红 | 说明权威读路径或版本机制被破坏 ⇒ **停相关入口**，按 §3 处置并交回 D05 |
| R4 | 时间线采样出现 > 5000ms 的异常样本 | 先按 `cache-recovery.md` §3 定位（通知丢失 / 监听掉线 / 权威库慢），**不得**放宽阈值 |

## 3. 运行期回退（不改代码）

```text
停用决策缓存（进程内） → 每次授权判定直接读权威授权行
                        → 无法确认（权威库不可用）⇒ 敏感交付拒绝（503）
```

- 本包**没有**新增可开关的运行时开关；决策缓存的停用点是既有的
  `PermissionCacheMonitor.stop()` / `resetPermissionCacheMonitor()`
  （`app/services/permission_cache_monitor.py`）。
- 停用后的代价：每次判定多一次权威库读（性能下降，**安全性不下降**）。
- 明确**不做**的事：恢复任何「60 秒宽限」或「版本未知时按允许处理」的旧行为 ——
  两者都是 fail-open，本仓库已删除且不得回滚。

## 4. 代码回退

本包改动清单与回退代价：

| 文件 | 回退动作 | 代价 |
|---|---|---|
| `backend/app/services/sensitive_access_gate.py` | 删掉 `_logDenied()` 及两处调用 | 只失去拒绝留痕（`event=SENSITIVE_ACCESS_DENIED`），**判定逻辑不变**；D05.03 的日志断言随之失效 |
| `backend/app/tests/integration/p007_worker.py` | 回退 `requestId` 回显 | worker 协议回到无请求编号（D05.01/D05.04 的对账能力消失） |
| `backend/app/tests/integration/test_p0_07_acceptance.py` | 回退 `scenario`/`requestIdPrefix`/`P007_TIMELINE_OUT` | 失去 `timeline.csv` 落盘能力（D05.04 交付物需手工整理） |
| `backend/app/tests/integration/test_p0_07_v13_d05.py`（新，D05.01–D05.03e）
| `backend/app/tests/integration/test_p0_07_v13_d05_timeline.py`（新，D05.04–D05.05）
| `backend/app/tests/integration/p007_d05_support.py`（新，共享屏障 / 撤权夹具） | 整文件删除 | 失去 D05 专项取证（窗口内撤权、跨进程请求编号绑定、旧值回填物理证据） |

⚠️ 本包**无迁移、无数据写入、无接口契约变化** ⇒ 代码回退不涉及数据回滚。
回退后 `permission_policy_version` 表保留（单调不回退，属正常状态）。

## 5. 回退后复验

```bash
cd backend
source /tmp/qa_d05_env.sh
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_07_acceptance.py \
  app/tests/integration/test_table_acl_end_to_end.py \
  app/tests/integration/test_p0_08_c05.py
```

期望：全绿（本轮实测 13 + 9 = 22 条 + 16 条，均 exit 0）。

若只回退了日志（G03）而保留测试，`test_d05_03b` / `test_d05_03c` 会**预期变红**
（日志断言）——这是有意的「守卫失效可见」，不是新缺陷；此时应恢复日志而不是改测试。

## 6. 与生产放行的关系

本包**不切换生产流量**、不部署生产、未代签验收。
生产放行按总控 §5：G1（D07 汇总）+ G2（A05）通过并获授权后，才分别启用
Chat / Agent / API 入口。出现越权、错版本、错数或重复写入即停止相关入口，
先复核旧路径权限再回退。
