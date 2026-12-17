# B04 · FIX-02 验证记录（含变更前后判定表 → D07）

- 代码 commit：`bfaf5bf2`（基线 `712dc73a`）；环境：专用 PG `qa_metadata_test_v14b04`（localhost:5433，PostgreSQL 16.15）+ Neo4j 7688 + Milvus `qa_v14b04`
- 复跑命令：`bash Harness/changes/2026-12-17-v14-b04/reproduction/run_v14b04.sh`（需先导出 `DATABASE_URL`/`TEST_DATABASE_URL` 指向专用库）
- 环境注记（诚实记录）：RED 阶段的集成用例最早两轮跑在默认本地测试库 `qa_metadata_test`@5433 —— 根因是 zsh 单行 `export A=x B=$A` 展开空值导致 `TEST_DATABASE_URL` 未生效、`_pg_support` 库名改写把引擎指向 `qa_metadata_test`。发现后修正导出方式，**GREEN 全部与双进程证据在专用库 `qa_metadata_test_v14b04` 上取得**；`qa_metadata_test` 是本机通用可销毁测试库（白名单内），未触碰 `qa_metadata` 或其他线的 `qa_metadata_test_v14*`。RED 结论（缓存语义缺陷）与库无关，且 L1 单元用例不依赖 DB。

## 1. 复现矩阵（任务书 §1 已知基础的三层）

| 层次 | 复现载体 | 修复前（RED） | 修复后（GREEN @bfaf5bf2） |
|---|---|---|---|
| L1 隔离函数（先前实验已复现） | `app/tests/unit/test_v14_b04_registry_invalidation.py`（7 用例） | 7 failed / 2 passed（c01 清全索引、c02 禁用清全索引、c02b 旧桶残影、c03a/b/c 降级缺失、isReady 缺失） | 9/9 passed |
| L2 全 API | `app/tests/integration/test_v14_b04_feature_rule_cache.py`（完整 HTTP 链路 + 真实 PG） | c01（HIGH→low）、c02（禁用→low）、c04a（无通知）、monitor、v16（整页 422）、v17、NOTIFY_CHANNEL 均失败 → **7 failed / 2 passed** | 10/10 passed |
| L3 跨进程（真实双 OS 进程） | `scripts/feature_rule_cross_process_replay.py --role scenario`（writer/reader 两个子进程） | 机制缺失：无 pg_notify、无监听（writerExit=1 属脚本枚举名笔误，修正后按场景判定） | C04a 收敛 PASS + C04b 回滚不广播 PASS |

RED 原始输出摘录（pytest 计数行）：
- unit RED：`7 failed, 2 passed in 5.95s`
- integration RED：`7 failed, 2 passed in 14.81s`；v16 失败形态：`单条脏数据破坏整页: 422 {"... Invalid business object code: 'B04NEWTYPE'"}`；c01/c02 失败形态：`删除无关规则后甲组判定漂移: level=low`

## 2. 验收矩阵逐行（任务书 §4）

| 用例 | 条件与动作 | 判定依据 | 结果 | 证据 |
|---|---|---|---|---|
| B04-C01 | DELETE 无关组乙规则 | 甲组仍命中 HIGH，其他桶完整 | **PASS** | `test_c01_delete_unrelated_rule_keeps_high`；单元 `test_c01_invalidate_by_id_only_removes_target_rule` |
| B04-C02 | 禁用→重新启用→（PUT 携带 target_level）改分组 | 只影响目标 ID，旧桶无残影 | **PASS** | `test_c02_*` 三用例；改分组经 API 被静默忽略（分组键不可变，现状记录），跨桶合并由单元层防御覆盖 |
| B04-C03 | 冷启动 / 重载失败 / 真实无命中 / 全缺值 | 区分不可评估、正常结果、UNKNOWN | **PASS** | `test_c03a/b/c`（isReady + 降级）+ `registry_not_ready` vs `unknown` vs `no_match` 三态 levelSource |
| B04-C04 | 双进程与失败事务 | 生效版本一致，回滚前后快照一致 | **PASS** | 双进程 scenario：`C04a_commit_broadcast_converge pass=true`（reader converged=true rule_id=6）、`C04b_rollback_no_broadcast pass=true`；进程内双连接 c04a/c04b/monitor |
| B04-C05 | 异常 entity_type + 引用依赖 | 列表可诊断，不能静默丢规则 | **PASS**（V17 部分受限） | v16：200 + 脏行跳过 + `event=FEATURE_DEFINITION_ROW_UNREADABLE`（含 id/feature_name/entity_type）+ 写入校验仍 422；v17：影响清单可查，删除行为保持现状（业务待决） |

起始回归（任务书 §5 全量，19 个套件）：**148 passed, 0 failed**（117s，`-p no:randomly`，串行锁）。`git diff --check` 干净。

## 3. 变更前后判定表（→ D07）

| # | 判定点 | 变更前（712dc73a） | 变更后（bfaf5bf2） | D07 判定输入 |
|---|---|---|---|---|
| D1 | 删除无关规则后甲组风险判定 | HIGH→low/no_match（判定漂移） | HIGH 保持（levelSource=supplier_risk_score_main） | G1 规则异常误降级项：已修复，回归 148 绿 |
| D2 | 禁用/重新启用单条规则 | 整索引清空 → 其他规则判定漂移 | 只影响目标 ID | 同上 |
| D3 | registry 未就绪/重载失败 | RuntimeError→500 或不可区分 | `(UNKNOWN, registry_not_ready)` + error 日志；不自动 LOW | 「不可评估」语义新增，A05/Chat 消费方如需展示需感知 `levelSource=registry_not_ready` |
| D4 | 跨副本规则一致性 | 无通知机制，副本快照永久陈旧 | 事务性 pg_notify + LISTEN 整快照重载；回滚不广播 | 多副本部署前提；通知延迟恢复=monitor start 初始同步（实测双进程收敛） |
| D5 | 特征列表单条脏数据 | 整页 422 | 200 + 脏行跳过 + 服务端日志可定位 | 前端可见行数可能 < 总数（脏行缺席）；诊断走服务端日志 |
| D6 | 删除被引用特征（V17） | 无影响提示，删除成功 → 规则悬空 feature_name（无报错、永不命中） | 行为不变 + 只读影响清单（service 方法 + feature-impact.csv） | **业务待决**：是否阻止删除/改名待业务批准后启用（策略候选：409 阻止，参照 feature_rule 删除的 Agent 引用检查模式） |
| D7 | 改分组（V3 场景） | PUT target_level 被静默忽略（版本仍 +1） | 未改（现状保持），记录为现状 | 静默忽略 + 版本推进是否符合产品预期属 D07 可选复核项 |

## 4. 逐项执行清单结论（B04.01–B04.05）

- B04.01 **DONE**：专用库夹具 + 全 API 复现（见 §1 L2）。
- B04.02 **DONE**：失效分支按 ID 精确移除 + 旧分组清理；事务提交后通知（pg_notify 在 commit 前），回滚不广播（c04b + 双进程 C04b）。
- B04.03 **DONE**：复用 permission_cache_monitor/policy_version_service 的 LISTEN 模式；第二进程收敛与通知延迟恢复（start 先订阅再初始同步）已验证；不可评估 + 告警（`event=FEATURE_RULE_REGISTRY_NOT_READY`）。
- B04.04 **DONE**：写入校验保留；脏行可定位且不进响应（不泄露）。
- B04.05 **DONE（受限）**：影响清单可查；级联/阻止未实现（未获批不擅自改业务规则）。

## 5. 业务待决登记（V17 引用删除策略）

- 问题：FeatureRule.feature_name 对 FeatureDefinition 是字符串引用（无外键）；删除/改名特征 → 规则悬空（静默永不命中）。
- 候选策略（供业务/发布负责人选择，未获批不动代码）：(a) 删除/改名前 409 阻止（参照 feature_rule 删除的 AgentDefinition 引用检查）；(b) 删除时同时禁用引用规则（显式级联）；(c) 仅告警放行（现状）。
- 责任方：业务签核（采购域 owner）+ D07 汇总。当前状态：**受限行为（c）+ 影响清单可查**。

## 6. 测试资产

- 新增：`backend/app/tests/unit/test_v14_b04_registry_invalidation.py`（9 用例）、`backend/app/tests/integration/test_v14_b04_feature_rule_cache.py`（10 用例，含跨进程双连接与 monitor）。
- 修改既有用例：`test_feature_rule_registry.py::test_reload_one_rule_not_found_clears_index` → 更名 `test_reload_one_rule_not_found_removes_only_target`。**理由：该用例把 v1 缺陷语义（清空整个索引）钉为契约，与本次修复目标直接冲突**；已按新契约改写并保留「其余桶不受影响」断言。
- 后续观察项（不在本包范围）：`feature_rule_evaluator.py` / `supplier_360_service.py` 同样消费 `getEnabledRules`，在 registry 降级时同样会把空命中当正常（评估器返回 no_rules/no_match）；V3 判据路径只覆盖风险判定，两处如需同语义应另开任务。
- 覆盖率门槛：本包未降低既有覆盖（起始套件 148 绿 + 新增 19 用例）；80% 总体门槛沿用仓库现状口径。

## 7. 实测命令与退出码（专用库）

```bash
export DATABASE_URL='postgresql+asyncpg://qa_user:<密码>@localhost:5433/qa_metadata_test_v14b04'
export TEST_DATABASE_URL="$DATABASE_URL"
export TEST_NEO4J_URI='bolt://localhost:7688'
export MILVUS_TEST_DB_NAME='qa_v14b04'
cd backend
uv run alembic upgrade head                       # exit 0（0218 head，无新迁移）
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_b04_registry_invalidation.py \
  app/tests/integration/test_v14_b04_feature_rule_cache.py   # 24 passed（exit 0）
.venv/bin/python -m scripts.feature_rule_cross_process_replay --role scenario
#   C04b_rollback_no_broadcast pass=true / C04a_commit_broadcast_converge pass=true → exit 0
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly <起始套件 19 个>  # 148 passed（exit 0）
.venv/bin/ruff check <本包改动文件>                # 新文件 All checks passed（B008 为仓库既有基线）
git diff --check                                   # 干净
```

数字口径：`feature_rule` 行数/版本等实测值见 `deliverables/registry-versions.json`；未实测的生产数字一律 unknown（本包未部署生产）。
