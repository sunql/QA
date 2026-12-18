# B04 · FIX-02 设计记录

## 1. 根因

`backend/app/services/feature_rule_registry.py`（v1）存在两个同族的缓存失效缺陷：

| # | 位置 | v1 行为 | 后果（实测） |
|---|---|---|---|
| R1 | `invalidate(rule_id)` | 无条件 `self._rules.clear()`（忽略 rule_id） | DELETE 任意一条规则（含无关组乙）⇒ 整个索引清空 ⇒ 甲组 HIGH→low/no_match |
| R2 | `reloadOne()` 禁用/查无分支 | `self._rules.clear()` | toggle 禁用乙 ⇒ 全清；重新启用只恢复乙 ⇒ 甲组永久缺失 |
| R3 | `reloadOne()` 合并分支 | 只在**新分组 key** 桶里按 id 替换 | 改分组时旧桶残影（API 层因分组键不可变而不可达，属防御性语义） |
| R4 | 重载失败 | 无降级概念 | 快照陈旧/异常与「正常空命中」不可区分，存在被计为 LOW 的风险 |

API 写路径无跨进程通知：第二副本的快照永不更新（V3 第二项）。

## 2. 方案对比（任务书 B04.02 / V3 给出的两个方向）

| 方案 | 内容 | 取舍 |
|---|---|---|
| A. 按 ID 精确移除（旧桶 + 旧分组） | `invalidate(rule_id)` / `reloadOne` 都只移除目标规则，跨所有桶 | 最小改动；写路径 O(n) 扫桶（n=规则数，实测 4，可忽略）；与既有 `agent_binding_cache.invalidate(key)` 同模式 |
| B. 构建完整新快照原子替换 | 每次写后整快照 warmUp | 语义最简单，但每次写都是全表读放大；且重载失败窗口内快照不可用 |

**决定：写路径用 A（本进程一致性），跨进程通知触发 B（整快照 warmUp，原子替换）。**
A 保证「无关变更不影响其他规则」（V3 主判据）；B 用于副本收敛（通知本来就要重建，
warmUp 的读-后-锁内替换天然原子）。两者组合覆盖 V3 两种允许策略。

## 3. 修复设计

### 3.1 失效语义（`feature_rule_registry.py`）
- `invalidate(rule_id)`：`rule_id=None` 才全清；否则 `_removeRuleById`（扫所有桶按 id 移除，空桶删除）。
- `reloadOne`：查无/禁用分支 → `_removeRuleById(rule_id)`；命中分支 → 先按 id 从**所有**桶移除旧版本，再入新分组桶（覆盖 R3）。
- 快照保留：所有 DB 读先于锁内替换完成，异常时旧快照原样保留（不清空、不半写）。

### 3.2 降级语义（B04.03）
- 新增 `_degraded` + `isReady()`（`_loaded and not _degraded`）。
- `warmUp` / `reloadOne` 异常 → 标记降级 + `logger.exception`（告警）+ 上抛；成功 → 解除降级。
- 消费方 `supplier_risk_service._decideLevel_via_rules`：`not isReady()` →
  `(UNKNOWN, "registry_not_ready")` + `logger.error` —— 区分于全缺值（`"unknown"`）
  与真实无命中（`LOW, "no_match"`），满足 B04-C03「三种结果可区分」。

### 3.3 跨进程通知（复用既有通知基础）
- 事务性 `pg_notify`（`notifyRegistryChanged`，载荷仅 `reason`/`rule_id`，不含业务数据）：
  在 API 写 handler 的 **commit 之前**执行 —— 提交才广播，回滚不广播（B04.02/C04b）。
- `feature_rule_cache_monitor.py`：独立 asyncpg 连接 LISTEN（复用
  `permission_cache_monitor` 的连接/回调模式）→ 通知触发整快照重载；
  `start()` 先订阅再初始同步（订阅前变更由初始重载补齐 = 通知延迟恢复）；
  重载失败由 warmUp 标记降级 + 告警。
- lifespan 接线：`main.py` 在 feature_rule warmUp 后 start，shutdown 时 stop
  （失败不阻塞启动，与权限监听同一容错口径）。

### 3.4 V16：单条脏数据不破坏整页（`api/v1/features.py`）
- `listFeatures` 逐行 `_safeReadRow`：`FeatureDefinitionRead.model_validate` 失败的行
  跳过 + `logger.warning`（含 id / feature_name / 原始 entity_type，`event=FEATURE_DEFINITION_ROW_UNREADABLE` 可 grep 对账）。
- 写入校验**保留**（create/update 仍 422）；DB 侧 `fk_feature_definition_entity_type` 外键不动。
- 不改 `FeatureDefinitionRead` 契约（响应形状不变，只有脏行缺席）。

### 3.5 V17：影响清单，不改变删除行为
- `FeatureDefinitionService.listRuleReferences(session, id)`：只读返回引用该特征的全部规则
  （FeatureRule.feature_name 是字符串引用，无外键）。
- `scripts/feature_rule_impact.py` → `feature-impact.csv`（D07）。
- 删除/改名行为**保持现状**（不阻止、不级联）—— V17 引用删除策略属业务确认事项
  （00_总控 §4「未知时保持受限行为」），登记待决。

## 4. 影响面

| 文件 | 改动 |
|---|---|
| `app/services/feature_rule_registry.py` | 失效/降级/通知（核心修复） |
| `app/services/feature_rule_cache_monitor.py` | 新增（LISTEN → 整快照重载） |
| `app/services/supplier_risk_service.py` | 不可评估守卫（约 +10 行） |
| `app/api/v1/feature_rules.py` | 4 个写 handler 加事务内 notify |
| `app/api/v1/features.py` | 列表逐行安全反序列化 |
| `app/services/feature_definition_service.py` | 只读 listRuleReferences |
| `app/main.py` | monitor 启停接线 |
| `scripts/feature_rule_impact.py`、`scripts/feature_rule_cross_process_replay.py` | 新增工具 |
| 测试 | 新增 2 个套件 + 更新 1 个旧用例契约（见 verification.md §6） |

未改动：`feature_rule_evaluator.py`、`supplier_360_service.py`（同消费 getEnabledRules，
同样存在「空命中」风险，但不在 FIX-02 V3 判据路径上 —— 登记为后续观察项）。
无迁移（0218 保持 head）；无新表；`pg_notify` 不需要 DDL。
