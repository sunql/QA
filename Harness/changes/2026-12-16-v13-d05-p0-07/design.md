# D05 · P0-07 跨进程撤权与缓存恢复 —— 设计（design）

> 本包**只扩展缓存与屏障测试**；生产侧唯一改动是补一条拒绝日志（G03）。
> 判定逻辑（谁能读什么）**一行未改**。

---

## 1. 改动清单

| 文件 | 改动 | 对应 |
|---|---|---|
| `backend/app/tests/integration/p007_worker.py` | 协议加 `requestId` 回显（每个响应都带；不传即 `null`，向后兼容） | D05.01 / D05.04 |
| `backend/app/tests/integration/test_p0_07_acceptance.py` | `_runLatencyGroup` 加 `scenario` / `requestIdPrefix` 两个可选参数；证据行加 `requestId` / `bHealthy` / `anomaly`；新增 `P007_TIMELINE_OUT` 落盘开关（CSV）；**预热步加 3 次重试**（实测偶发 1/90 样本作废；时延口径与超时判定未改） | D05.04 |
| `backend/app/tests/integration/test_p0_07_v13_d05.py`（新，D05.01–D05.03e）
| `backend/app/tests/integration/test_p0_07_v13_d05_timeline.py`（新，D05.04–D05.05）
| `backend/app/tests/integration/p007_d05_support.py`（新，共享屏障 / 撤权夹具） | D05 专项 9 条用例（D05.01/02/03a–e/04/05） | D05.01–D05.05 |
| `backend/app/services/sensitive_access_gate.py` | 敏感交付被拒时补 `event=SENSITIVE_ACCESS_DENIED` 结构化日志（legacy / asset 两个口径） | G03 / D05.03 |

**无迁移、无数据写入、无接口契约变化、无前端改动。**

## 2. 请求编号（requestId）绑定

worker 协议新增一个**可选**字段：父进程在命令里带 `requestId`，worker 在响应里原样回显。
本包用它把「A 的动作」与「B 的观测」绑到同一个请求号上：

```
请求号 d05-01-revoke
  ├─ A(write)  : revoke  → {requestId, version, mono}      ← 提交回执的单调时钟 = 计时起点
  └─ B(listen) : awaitChange → {requestId, firstSeenMono, stableMono, listening, healthy}
时延 = (stableMono - A.mono) × 1000
```

D05.04 的时间线 CSV 每行一个样本：`scenario / sample / requestId / aPid / bPid /
grantVersion / revokeVersion / latencyMs / bListening / bHealthy / anomaly`。

## 3. 屏障（`_Gate`）模型

D05.03 的核心工具：**把流程停在「交付前的最后一道复核」入口**，窗口内提交撤权，再放行。

```python
gate = _Gate()
gate.arm()                      # 布防：布防后第一次命中才拦
monkeypatch.setattr(target, "_loadEffective", gate.wrap(realLoad))
task = asyncio.create_task(...)     # 流程跑到复核点 ⇒ 停住
await gate.wait_reached()           # 命中（有超时，不挂死）
await _revokeRole(...)              # 窗口内撤权（独立连接提交）
gate.release()                      # 放行 ⇒ 复核在撤权之后执行
```

要点：

- **一次只拦一次**（`_hit` 标记）⇒ 放行后同一进程后续调用不再被拦；
- **未布防时不拦** ⇒ 可以先做「撤权前应当成功」的**阳性对照**（防假绿）；
- **命中超时显式失败**（30s）⇒ 不用 pytest-timeout 兜底拿不到可读信息；
- 撤权**必须走独立连接**（`getSessionFactory()` 新会话）：被屏障停住的读仍占着
  原会话的事务，同连接会自锁。

## 4. 四个交付屏障各自的复核点

| 屏障 | 复核点（真实代码路径） | 撤权后应发生什么 |
|---|---|---|
| D05.03a 查询 | `data_access_guard.assertTablesAllowed` → `resolveEffective(authoritative=True)` → `_loadEffective` | `TableAccessDenied`（403）+ 日志 `event=TABLE_ACCESS_DENIED`；SQL **未**落到业务库 |
| D05.03b 流式分段 | 流式入口的 `assertSensitiveAccessCurrent`（`chat_stream_query` 与多步每一步共用）→ `readAuthoritativePolicyVersion` | 第二段 `TableAccessDenied` + 日志 `event=SENSITIVE_ACCESS_DENIED` |
| D05.03c 证据下载 | `SensitiveArtifactRegistry.claim` → `assertSensitiveAccessCurrent` | 领取失败，且**不**标记已领取（不能被后续请求捡走） |
| D05.03d 导出交付 | `export_delivery_recheck.recheckExportDelivery`（PDF **生成之后**、返回字节之前） | HTTP 403，响应体**不含** `%PDF`（旧字节不交付） |
| D05.03e Agent 每步 | `_dispatchSingleTool(execute_sql)` → 业务 adapter → 执行层守卫 | 步骤 `status=error` + `TableAccessDenied` |

D05.03d 的屏障点选在 `recheckExportDelivery`（**生成后**）而不是 PDF 构建函数：
构建函数是**同步**调用，异步屏障无法在其中挂起；而交付前复核是 `await` 的，
既可挂起，又正好是「生成后、交付前撤权」这个真正的窗口。
（同时用同步包装记录「PDF 字节已生成」，断言屏障确实落在生成之后。）

## 5. D05.02 的「旧值不得重新成为有效决定」证明链

```
t0  版本读 = V0（撤权前）        ← resolveEffective 先读版本、再读数据
t1  慢读启动（被屏障挂起）
t2  撤权提交 ⇒ 版本推进到 V1
t3  慢读返回**撤权前**的旧许可（旧响应晚到）
t4  缓存条目落盘 = (旧许可, policyVersion=V0)     ← 版本先于数据 ⇒ 不会挂到 V1
t5  下一次读取：版本 = V1 ≠ V0 ⇒ cache miss ⇒ 重读权威 ⇒ 拒绝
```

关键不变量（用例直接断言）：**版本永远先于数据读取** ⇒ 旧数据**不可能**被登记到
新版本下 ⇒ 旧值永远不可能被当成有效决定。第 ④ 步还直接检查
`DataPermissionService._cache` 的物理条目，证明「回填确实发生过」。

另外三条兜底：

- **乱序（旧序号）通知**：经真实 PG `NOTIFY` 通道注入旧版本 ⇒ 监听端
  `applyVersion` 只接受更大版本 ⇒ 不回退、不覆盖新值；
- **无缓存恢复**：监听器不存在 ⇒ 每次读权威版本 ⇒ 撤权立即生效（无 5s/60s 宽限）；
- **权威源不可用** ⇒ 敏感复核抛 `TableAclUnavailable`（503）⇒ 不用过期允许值。

## 6. 边界与不做的事

- **不做**权限规则改动（D01 负责）、**不做**PDF 联验（D07 负责）、**不做**会话归属（D06 负责）。
- **不**把生产数字写成 0：生产传播时延与监听健康率 = **unknown**（未部署生产）。
- **不**依赖未合并的 D06 / A03 分支代码（只读参考，未移植）。
- 业务结果缓存的**身份隔离**沿用 V1.2 已合入的实现（X02），本包只复验其性质。
