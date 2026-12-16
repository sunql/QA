# B03 · P0-06 发布基线与真实恢复 —— 任务登记（V1.3）

包号 **B03** ｜ 线 **B（Excel 与索引发布）** ｜ 主题 **P0-06**
执行分支 `feat/v13-b03-p0-06`（基点 `origin/main` = `993e7718`）
归档目录：`Harness/changes/2026-12-16-v13-b03-p0-06/`

## 0. 本包边界

| 项 | 处置 |
|---|---|
| **B03.01** CI 与测试节点比对 / #221 守望脚本核验 | ✅ 本轮执行 |
| **B03.02** Milvus 限流定位复用 / 超时止于单用例 / `testSyncMissingEmbeddings` 拆分 | ✅ 本轮执行 |
| **B03.03** 隔离备份恢复 + 迁移头 / 计数 / 归属 / 证据 / 指针 / 向量可检索性 | ✅ 本轮执行 |
| **B03.04** 同一候选 SHA 连续三轮 | ⏸ **本轮不做**（必须在 D04/D06/A03 全部合入后**冻结的最终候选 SHA** 上跑；提前跑作废）→ 只交付命令与判定口径（见 `verification.md` §5） |
| **B03.05** 独立检查与裁决 | ⏸ **本轮不做**（同 B03.04 的冻结前提）→ 只交付命令与判定口径（见 `verification.md` §5） |
| PR / push | ⛔ 本包**不开 PR、不 push**（由负责人统一推） |
| 门禁（`.github/ci-core-test-set.json` / `ci.yml`） | ⛔ 本包**零改动** ⇒ 无「门禁变更需独立提审」事项 |

## 1. 逐项登记（已有证据 / 仅补测 / 需修改 / 外部待验）

### B03.01

| 子项 | 登记 | 依据 |
|---|---|---|
| 比对实际 CI 与测试节点 | **已有证据 + 本轮取证** | 实际 CI run `49828383342`（main push @ `8234970b`）9/9 作业 success；`check_core_test_set.py` 对该 run 退出码 **0（OK）**；`baseline.csv` 按当前 HEAD 重生成（631 unit / 469 integration / 51 核心套件 / 586 核心节点） |
| 核 #221 守望脚本：空状态不作失败 | **仅补测**（原脚本行为已正确） | 新增 `backend/app/tests/unit/test_three_round_regression_script.py`（假 `gh` + 空 `sleep`）⇒ 空状态重试、不判失败 |
| 核 #221 守望脚本：轮次须有实际 attempt 递增 | **仅补测 + 需修改** | 守卫断言「`gh run rerun` 退出码不算触发成功」；**实测发现原脚本一次调用只触发一次复跑 ⇒ 凑不出三轮** ⇒ 已修（`ROUNDS=3` 三轮循环 + 按 attempt 命名记录） |
| 输出增删与重命名 | **已有证据 + 本轮重生成** | `gate-diff.md` §2：相对 `2026-12-14-p0-06-batch1/baseline.csv` 与相对 `#602` 的 run head `d4dfb459` 两个口径；**0 删除、0 重命名** |
| 门禁变更独立提审 | **不适用**（本包零门禁改动） | `git diff d4dfb459..HEAD -- .github/ci-core-test-set.json` 的变化来自 2026-12-15 的他线更新（41→51 核心套件），**非本包** |

### B03.02

| 子项 | 登记 | 依据 |
|---|---|---|
| 复用 Milvus 限流定位 | **已有证据（复用）** | `Harness/changes/2026-11-17-fix-milvus-flush-quota/{summary.md,deploy-prod-milvus-config.md}`；CI 步骤 `.github/workflows/ci.yml:334-378`「Verify Milvus flush quota」；`docker/milvus-user.yaml` `flushRate.collection.max: 5`（**本机实测** `docker exec qa-milvus cat /milvus/configs/user.yaml` ⇒ `max: 5`） |
| 验证超时止于单用例且其他用例继续 | **仅补测**（行为已正确，缺可执行证据） | 仓库此前**无任何**用例断言该性质（`grep -rn timeout_method backend/app/` 只命中 `pyproject.toml` 自身）⇒ 新增 `backend/app/tests/unit/test_pytest_timeout_behaviour.py`（真跑子进程 pytest） |
| 拆分 `testSyncMissingEmbeddings` 的类和属性同号场景 | **需修改**（缺陷已复现） | RED 实测：`assert 7 == 6`（`{1,2,3,4,5,6,7}`）⇒ 根因 ① 建类后台向量同步未排空；② 断言用裸 `ontology_id` ⇒ 类/属性混同。已修 + 拆出 `testSyncMissingEmbeddingsWithClassAndPropertySameId` |
| 核实预期后才改断言 | **已完成核实** | 服务实现 `backend/app/services/ontology_service.py:2067-2300`：`missingCount`/`failedCount` **只算类**（:2286/:2288）、`syncedCount` = **类+属性+指标**（:2287）；锁内重判用 **(type, ontology_id)** 复合键（:2225-2227）⇒ 产品实现正确，**缺陷在断言** |

### B03.03

| 子项 | 登记 | 依据 |
|---|---|---|
| 隔离备份恢复到另一测试库 | **本轮实测** | `qa_metadata_test_v13b03` → pg_dump → 恢复到 `qa_metadata_test_v13b03_restore`；`restore-check.csv` **57/57 PASS** |
| 对照迁移头 | **本轮实测** | 源 `0216` = 恢复 `0216`（`V-01`）；`alembic upgrade head` 落在 head `0216` |
| 关键表计数 | **本轮实测** | 42 张表中 **40 张存在并逐表一致**（另 2 张在本库不存在 ⇒ 脚本标「表不存在，跳过」） |
| 会话归属 | **本轮实测** | `session_ownership` 逐行一致（`O-01`）+ 校验和一致（`H-session_ownership`） |
| 证据 | **本轮实测** | `evidence` / `knowledge_claim` / `claim_evidence` 逐行一致（`E-01`）+ 三张表校验和一致 |
| 索引指针 | **本轮实测** | `document_catalog.published_index_run_id → document_index_run` 逐行一致（`P-01`）+ `document_index_run` / `document_version` / `document_catalog` 校验和一致 |
| 向量可检索性 | **本轮实测（新增判据）** | `V-02`：从**恢复库**读已发布文档 ⇒ 真实读路径 `searchDocumentChunks` 检索 ⇒ `writtenCount=2 / retrieved=2 / ok=true` |
| 若需新增迁移 ⇒ 补实际 head 升级 | **不适用** | 本包**零模型 / 零迁移**改动 ⇒ 无需新增迁移 |
| 记录既有漂移（禁止顺手改历史迁移） | **已记录，未修** | `alembic check` 退出码 **255**（既有 ORM↔DDL 漂移：2 remove_table / 4 remove_fk / 2 remove_constraint / 2 add_index / 14 modify_nullable / 2 modify_comment）⇒ 证据 `evidence/alembic-check-drift.log` |

## 2. 本包代码改动清单

| 文件 | 性质 | 说明 |
|---|---|---|
| `scripts/three_round_regression.sh` | **需修改** | 三轮循环（`ROUNDS`，默认 3）+ 记录按 attempt 命名（`attempt{N}.json`）并保留 `round{N}.*` 兼容名 |
| `scripts/verify_backup_restore.sh` | **需修改** | 新增会话归属 / 证据 / 发布指针 / 向量可检索性四项判据 + CSV 落盘 + `SKIP_RESTORE=1` 负例注入口 |
| `backend/app/tests/integration/test_ontology_api.py` | **需修改** | `testSyncMissingEmbeddings` 修断言 + 排空后台同步；新增 `testSyncMissingEmbeddingsWithClassAndPropertySameId` |
| `backend/app/tests/unit/test_pytest_timeout_behaviour.py` | **仅补测（新增）** | 超时止于单用例、其余用例继续的可执行证据 |
| `backend/app/tests/unit/test_three_round_regression_script.py` | **仅补测（新增）** | #221 守望脚本两条性质 + 三轮覆盖守卫 |
| `Harness/changes/2026-12-16-v13-b03-p0-06/tools/seed_restore_fixture.py` | **新增（工具）** | 恢复演练夹具播种（12 张表 + 2 个 Milvus chunk），自带「只允许 `qa_metadata_test*` 回环库」fail-fast |
| `Harness/changes/2026-12-16-v13-b03-p0-06/tools/restore_negative_controls.sh` | **新增（工具）** | 四条负例注入（NC-1..NC-4），防「对账恒绿」 |

提交：`fd6a8858`（B03.01/B03.02 代码）→ `0a313431`（B03.03 代码）→ 归档提交（本目录）。
