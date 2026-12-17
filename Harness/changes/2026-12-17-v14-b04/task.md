# B04 · FIX-02 任务执行记录（V3 / V16 / V17）

- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/B_数据与发布/B04_特征规则缓存与依赖保护_Harness_V1.4.md`
- 总控：`docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`（FIX-02 归 B04；V17 引用删除策略属业务确认事项）
- 基线：`712dc73a`（origin/main，任务书基点 29e189eb 的后继同线 HEAD）
- 工作区：`.worktrees/v14-b04`，分支 `feat/v14-b04`
- 专用 PG：`qa_metadata_test_v14b04`（localhost:5433）；Neo4j 7688；Milvus 库 `qa_v14b04`
- 环境变量：`DATABASE_URL` + `TEST_DATABASE_URL` 指向专用库；`TEST_NEO4J_URI=bolt://localhost:7688`；`MILVUS_TEST_DB_NAME=qa_v14b04`（注意：root conftest 会把 `MILVUS_DB_NAME` 覆写为 `qa_test`，必须用 `MILVUS_TEST_DB_NAME`）
- pytest 串行锁：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...`

## 执行清单逐项

### B04.01 专用 PG 准备 + 全 API 复现 — DONE
- 组甲：内置 4 规则（`supplier_risk_score_main` 等，桶 = `("SUPPLIER","FEATURE","RISK")`），`SUPPLIER_RISK_SCORE=0.50` 命中 HIGH（`levelSource=supplier_risk_score_main`）。
- 组乙：经 API 新建 `b04_group_b`（QUALITY_SCORE 桶）与 `b04_group_b_risk`（RISK 桶）。
- 复现动作（全 HTTP 链路，`app/tests/integration/test_v14_b04_feature_rule_cache.py`）：
  - 删除无关规则（DELETE `/api/v1/feature-rules/b04_group_b`）
  - 禁用 / 重新启用（POST `/toggle`）
  - 修改分组（PUT 携带 `target_level` → 更新模型无此字段，静默忽略，分组键不变）
- RED 记录：修复前 c01/c02 全 API 复现失败 —— 删除/禁用无关规则后甲组判定 HIGH→low/no_match（详见 verification.md 判定表）。

### B04.02 失效分支核查与修复 — DONE
- 缺陷定位：`feature_rule_registry.py` v1 的 `invalidate()` 任何失效清空**整个**索引；`reloadOne()` 禁用/查无分支同样 `self._rules.clear()`。
- 修复：按规则 ID 精确移除（跨所有桶，含改分组旧桶残影）；`rule_id=None` 保留显式全清；重载失败保留旧快照 + 降级 + 告警；warmUp 整快照原子替换。
- 通知：写事务内 `pg_notify`（提交才广播，回滚不广播）—— 见 B04.03。

### B04.03 跨进程通知 + 不可评估语义 — DONE（副本级；真实双进程脚本交 D05 复用）
- 通知基础：复用 `permission_cache_monitor` / `policy_version_service` 的「事务性 pg_notify + 独立 asyncpg LISTEN」既有模式，新增 `feature_rule_cache_monitor.py`（收到通知 → 整快照原子重载 warmUp），lifespan 启停接线（main.py）。
- 不可评估语义：`registry.isReady()`（`_loaded and not _degraded`）；`supplier_risk_service._decideLevel_via_rules` 未就绪/降级 → `(UNKNOWN, "registry_not_ready")` + `logger.error`，不自动计为 LOW。
- 第二进程验证：进程内双连接集成测试（c04a/c04b/monitor）+ 真实双 OS 进程脚本 `backend/scripts/feature_rule_cross_process_replay.py`（scenario 实测见 verification.md）。

### B04.04 历史异常 entity_type 复核 — DONE
- 写入校验保留（create/update 仍走 `BusinessObjectCodeType` 校验 422）；DB 层另有 `fk_feature_definition_entity_type` 外键。
- 脏行构形：business_object 行在 registry warmUp 之后插入（对应「BO 新增 / registry 滞后」或历史脏值），`GET /api/v1/features` 修复前整页 422，修复后 200、脏行跳过、服务端日志 `event=FEATURE_DEFINITION_ROW_UNREADABLE` 含 id/feature_name/entity_type 可定位，响应不含该行（不泄露）。

### B04.05 被有效规则引用的特征：影响清单 — DONE（V17 业务待决，保持受限行为）
- `FeatureDefinitionService.listRuleReferences(session, id)`：只读返回引用该特征的全部规则（含禁用，附 enabled/version）。
- `backend/scripts/feature_rule_impact.py`：全量特征 × 引用规则 → `feature-impact.csv`（交付物 → D07）。
- **V17 引用删除策略 = 业务确认事项（00_总控 §4）**：未确认前删除行为保持现状（不阻止、不级联、不改变业务规则），已登记待决（见 verification.md §业务待决）。

## 交付物

| 文件 | 消费方 |
|---|---|
| `deliverables/rule-replay.csv` | D05 / D07 |
| `deliverables/registry-versions.json` | D05 / D07 |
| `deliverables/feature-impact.csv` | D07 |
| `reproduction/`（复跑脚本 + 双进程夹具说明） | D05 |

## 协作边界
- B04 维护规则快照；D05 复用本包复现夹具做跨进程验证；D07 收变更前后判定表。
- 采购样例只读；未部署生产、未 push、未开 PR。
