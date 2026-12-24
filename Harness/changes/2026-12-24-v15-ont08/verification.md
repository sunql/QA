# ONT-08 验收记录

## 1. 测试证据（命令 / 退出码 / 通过数）

| 套件 | 退出码 | 结果 |
|---|---|---|
| `pytest -q -p no:randomly app/tests/unit/test_v15_ont08_modeling.py` | 0 | **14 passed** |
| `pytest -q -p no:randomly app/tests/integration/test_v15_ont08_modeling.py` | 0 | **16 passed** |
| `pytest -q -p no:randomly app/tests/unit/test_v15_ont08_modeling.py app/tests/unit/test_feature_flags_two_state.py app/tests/unit/test_orm_check_constraints.py` | 0 | **49 passed** |
| `pytest -q -p no:randomly app/tests/integration/ -k "ont08 or ont_08"` | 0 | 16 passed（修键前 15 passed / 1 failed ⇒ 见 §2） |
| `tools/migration_drill.sh`（隔离库 `qa_metadata_test_v153d_drill`） | 0 | **7 步全绿** |

环境：`qa_metadata_test_v153d`（PG 5434）、Neo4j 7688、Milvus `qa_v153d`；pytest 经串行锁。

## 2. 主控复核修正（一处真实缺陷）

**现象**：效果基线用例 `totalCorrect` = 0（期望 2）。
**根因**：测试的候选键写的是 `class:PurOrder` / `class:PurOrderItem`，而**真值集（权威口径）**
是 `class:PurchaseOrder` / `class:PurchaseOrderItem`（`modeling_truth.py` 注释明确「类名取英文惯用写法」
且「模型不得改写本清单」）⇒ `totalCorrect = len(truthKeys & candidateKeys)` 交集为空。
**处置**：**改测试候选键对齐真值集**（不改真值 —— 真值是权威且有逐条 note）⇒ 16 passed。
**教训**：效果基线的「候选键」与「真值键」必须同源；键口径以真值集为准。

## 3. 迁移演练（7 步）

1. 单 head ⇒ `0230 (head)`；
2. 空库先升 head（RULE-01 踩过：直接 downgrade 报非法目标）；
3. `upgrade 0230 → downgrade 0229 → upgrade 0230` 往返；
4. 表数 178 → **181 = 基线 + 3 张新表** ⇒ **对称可逆 ✓**（存量零改写）；
5. 三张新表 + 4 个 CHECK + 1 个唯一约束全部在位；
6. **不静默删数据**：候选非空时 `downgrade` **退出码 1 响亮失败**（含导出与人工确认指引）；
7. 清理演练数据并恢复 head。

> ⚠️ 脚本用 `PYTHON_BIN` 覆盖解释器（worktree 无独立 venv 时须显式传主仓 venv）。

## 4. 关键不变量逐条

| 不变量 | 证据 |
|---|---|
| 无来源不得自动采纳 | 集成用例：无 `sourceRefs` 的候选不进可采纳集合 |
| 人工接受只生成草稿 | 接受后仅在草稿层可见，生效层不变 |
| 重复运行不制造同版重复候选 | `uq_modeling_candidate_scope_type_target` + 重复运行用例 |
| 保留拒绝历史 | `modeling_candidate_event` 留痕；驳回后再运行仍可查 |
| 撤权后不可查看受限依据 | 脱敏 + 授权范围双重约束用例 |
| 效果基线数字可复算 | `GET /baseline` 的推荐/正确/遗漏/误判 = 集合交与差；真值版本随响应返回 |

## 5. 真实阻塞（未代签）

| # | 阻塞 | 责任人 / 复跑条件 |
|---|---|---|
| 1 | **关系类草稿类型缺口**（INT-02 草稿类型只覆盖类 / 属性）⇒ 语义关系连线无法落草稿 | 主控裁决是否扩展 INT-02 ⇒ 扩展后重跑 ONT-07 与本包采纳链路 |
| 2 | 规则候选需 RULE-01 侧接入审阅 | B 线 RULE-01（已合并）⇒ 接线后复跑候选→审阅链路 |
| 3 | 真实模型档的效果基线（当前用替身模型，只验证口径与可复算性） | 模型管理员提供受控模型端点 ⇒ 重跑 `tools/baseline_run.py` |
| 4 | 生产环境 / 真实本体规模下的召回与耗时 | 发布批次 |
| 5 | **CI 基线需重算**（新增 1 个 integration 文件） | INT-08 / 合并负责人；本包未改 `baseline.csv` |

## CI 修复（PR #302）

### ① Backend / integration shard 0：`test_v15_ops_02_health_api.py::test_migration_probe_reports_version`
- **现象**：`AssertionError: assert '0229' in (('迁移版本 0230 与代码 head 一致'))`。
- **根因（真缺陷）**：用例**硬编码迁移版本 `"0229"`** ⇒ 本包新增 0230（及并行的 GOV-01 0231）后必红。
- **修复**：改为 `alembic.script.ScriptDirectory.from_config(...).get_heads()` **动态取代码 head**（并断言**恰好一个 head**）
  ⇒ 断言「探针报的版本 == 代码 head」，**不再随迁移增加而失效**。复跑 **19 passed**。
  （同一修复已同步到 GOV-01 分支 #303 —— 同一个断言，两处都要改。）

### ② Backend / integration shard 0：`test_class_restore.py::test_restore_nonexistent_class_returns_404`（600s 超时）
- **本地不复现**：干净库上 `test_class_restore.py` **8 passed**（86.76s）。
- ⚠️ **但本地 8 个用例就跑了 86s（≈10s/例）** ⇒ 说明这批本体写路由用例**本来就慢**：
  写类/属性会触发 **Milvus 向量后台同步**（fire-and-forget + flush 10–25s）
  ⇒ CI 上分片并行把它放大到 600s 级 ⇒ **分片超时**。
- ⚠️ 与 #286（本体写路由收 admin-only）**无关**（#286 合并时该文件 9/9 全绿）。
- **处置**：重跑该 job；⚠️ 若反复红 ⇒ **专项**处理「测试中关闭 Milvus 后台同步」，不靠重跑掩盖。
