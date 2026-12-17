# 变更：v14-b04（B04 · 特征规则缓存与依赖保护 · FIX-02）

- **日期**：2026-12-17
- **作者**：Claude / B04 线
- **Phase**：Harness V1.4 W1 · FIX-02（V3、V16、V17）
- **状态**：done（本地分支 `feat/v14-b04`；未 push、未开 PR、未部署）
- **关联变更**：任务书 `docs/1211/1214/QA_Harness_V1.4_W1-W4/B_数据与发布/B04_特征规则缓存与依赖保护_Harness_V1.4.md`；总控 `docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`
- **迁移版本**：无（alembic head 保持 0218）
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-b04-rule-cache-fix.md`
- **代码 commit**：`bfaf5bf2`（基线 `712dc73a`，分支 `feat/v14-b04`）

## 1. 需求

FIX-02（V3/V16/V17）：特征规则注册表的缓存失效会把「删除/禁用一条无关规则」放大成「全量规则清空」，供应商风险判定从 HIGH 漂移为 LOW（真实高风险供应商被判低风险）；跨副本无失效通知；单条脏 entity_type 破坏特征列表整页；删除被有效规则引用的特征无影响提示。验收标准（任务书 §4）：C01–C05 逐行 PASS，全 API 与跨进程复验。

## 2. 设计评审

两个候选（任务书 B04.02/V3 明示）：(A) 按规则 ID 跨桶精确移除；(B) 每次写后整快照原子替换。**决定：本进程写路径用 A（最小放大、无读放大），跨进程通知触发 B**（副本本来就要重建，warmUp 读-后-锁内替换天然原子）。降级语义（`isReady` + `registry_not_ready`）补齐「过期/重载失败不得当作正常空命中」。通知复用 `permission_cache_monitor` 的「事务性 pg_notify + 独立 asyncpg LISTEN」既有模式，不自建通知栈。细节与取舍表见 [design.md](./design.md)。

## 3. 数据模型变更

无表/列/索引/约束变更；无迁移（0218 head）。`pg_notify` 不需要 DDL。交付物 `deliverables/registry-versions.json` 记录专用库规则版本快照（fixture 数据）。

## 4. 接口契约变更

- 无请求/响应形状变更。新增可观测值：`GET /api/v1/supplier-risk/*` 的 `levelSource` 新增枚举值 `registry_not_ready`（与 `unknown`/`no_match` 可区分）。
- 新增只读能力（非 HTTP）：`FeatureDefinitionService.listRuleReferences`（V17 影响清单）。
- `GET /api/v1/features` 行为变化：单条不可反序列化的脏行**跳过**（响应行数可少于总数），服务端日志 `event=FEATURE_DEFINITION_ROW_UNREADABLE` 供对账。

## 5. 实现要点

- `app/services/feature_rule_registry.py`：`_removeRuleById`（跨桶精确移除）、`isReady()`/`_degraded`、`warmUp` 整快照原子替换 + 失败降级、`notifyRegistryChanged`（事务性 pg_notify）。
- `app/services/feature_rule_cache_monitor.py`（新增）：LISTEN → 整快照重载；start 先订阅再初始同步；stop 幂等；单例 `getFeatureRuleCacheMonitor`。
- `app/services/supplier_risk_service.py`：`_decideLevel_via_rules` 前置 `isReady()` 守卫。
- `app/api/v1/feature_rules.py`：4 个写 handler 在 commit 前广播 notify（回滚不广播）。
- `app/api/v1/features.py`：`_safeReadRow` 逐行安全反序列化（V16）。
- `app/main.py`：monitor lifespan 启停接线（失败不阻塞启动）。
- `backend/scripts/feature_rule_impact.py` / `feature_rule_cross_process_replay.py`：交付工具。

## 6. 测试

- 新增 `app/tests/unit/test_v14_b04_registry_invalidation.py`（9 用例）与 `app/tests/integration/test_v14_b04_feature_rule_cache.py`（10 用例：L2 全 API + L3 进程内双连接 + monitor）。
- 修改既有用例 1 个（`test_reload_one_rule_not_found_clears_index` → `..._removes_only_target`：旧用例把 v1 缺陷语义钉为契约，随修复改写，理由见 [verification.md](./verification.md) §6）。
- 起始套件全量回归（19 个套件）：**148 passed, 0 failed**（专用库，串行锁）。
- 真实双 OS 进程：`feature_rule_cross_process_replay.py --role scenario` 两场景 PASS。
- 复现矩阵：L1 7 RED / L2 7 RED / L3 机制缺失 → 全部 GREEN（详见 [verification.md](./verification.md) §1）。

## 7. 安全审查

- 未触发 security-reviewer 强制条件（无认证/密钥/SQL Guard/加密改动）；通知载荷仅 `{reason, rule_id}`（无业务数据/主体名，沿用权限版本通知的脱敏口径）。
- 权限面不变：feature-rules 写端点 ACL（admin only）未动；V16 脏行不进响应（不泄露无权数据）；V16/V17 均只读或保持现状。
- 结论：LOW（无新增攻击面）。

## 8. 部署验证

- **未部署**（任务书边界：不部署生产、不代签）。生产数字 unknown。
- 本地/CI 复跑：`bash Harness/changes/2026-12-17-v14-b04/reproduction/run_v14b04.sh`（专用库断言 + alembic head + 复现夹具 + 双进程 scenario + 影响清单）。
- 上生产前需冒烟：后端启动日志应含 `event=FEATURE_RULE_REGISTRY_LISTEN` 与 `FeatureRuleRegistry warmed up: N rules`；无该行 ⇒ monitor 未启动（不阻塞启动但副本不一致）。

## 9. 关联

- 设计：`Harness/changes/2026-12-17-v14-b04/design.md`；验证：`verification.md`（含变更前后判定表 → D07）；回退：`rollback.md`；任务：`task.md`；交付物：`deliverables/`（rule-replay.csv / registry-versions.json / feature-impact.csv → D05/D07）；复现夹具：`reproduction/`（→ D05）。
- Wiki：`Harness/wiki/feature-catalog-rules.md` §4/§5 已更新（失效语义修复后契约 + V17 影响清单）。
- Rules：`Harness/rules/测试规范.md`（真实 PG + 全链路，本包遵守）；`Harness/rules/变更记录强制规范.md`。
- Memory：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-b04-rule-cache-fix.md`（MEMORY.md 已加索引行）。
- 关联变更：无 predecessor/successor（V16/V17 与 FIX-02 同包交付）。
- 业务待决：V17 引用删除策略（verification.md §5）。

## SSOT 校验清单

- [x] frontmatter 元数据齐全
- [x] 9 段非空，无 TBD/TODO 占位
- [x] 第 2 段 ≥2 候选方案对比
- [x] 第 3 段：无迁移
- [x] 第 7 段结论（LOW）
- [x] 第 8 段：复跑命令 + 启动冒烟口径（生产未部署，unknown 显式标注）
- [x] 第 9 段 ≥3 跨文件链接（Wiki / Rules / Memory / 交付物）
- [x] 相关 wiki 已更新
- [x] MEMORY 索引已加
- [x] 真实数据验证：`reproduction/run_v14b04.sh`（专用库实测，148 绿 + 双进程 scenario PASS）
