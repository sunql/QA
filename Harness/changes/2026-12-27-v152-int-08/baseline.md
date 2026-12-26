# B5 · INT-08 性能、门禁及候选恢复 · baseline（V1.5.2 第 1 批）

- **包号**：V1.5.2 · INT-08（B 线 · 数据与语义 · 第 1 批 · P0）
- **工作区 / 分支**：`.worktrees/v152-b5` / `feat/v152-b5`（基线 `origin/main` = `31f910ee`）
- **日期**：2026-12-27（UTC）
- **零迁移**：未新增/未修改 alembic 迁移；`alembic heads` = `0232 (head)`（单头）
- **未触碰**：生产环境、`baseline.csv`、CI 分片算法/超时/门槛、`.github/ci-core-test-set.json`、其它分支文件
- **同主题旧归档**：`Harness/changes/2026-12-22-v15-int08/`（V1.5 · INT-08，复用其守护脚本/手册/小样；本轮新建增量目录）

## 1. 本轮实际环境（T01 登记）

| 项 | 实测值 | 来源 |
|---|---|---|
| HEAD | `31f910ee31f3b4b8bee16a38ecb1cb3edaddb023` | `git rev-parse HEAD`（`evidence/head.txt`） |
| 基线 | 同 HEAD（`origin/main` 未变动） | `git rev-parse origin/main` |
| Python / 依赖 | Python 3.12.16；pymilvus 2.4.15；SQLAlchemy 2.0.51；asyncpg 0.31.0 | `evidence/environment.txt` |
| 迁移头 | `0232 (head)`（单头） | `backend/.venv/bin/python -m alembic heads` |
| 隔离 PostgreSQL | `qa-pg-a1` → `127.0.0.1:5434`，库 `qa_metadata_test_v152_b5`（本包专用，`alembic upgrade head` 完成） | `docker exec qa-pg-a1 psql` |
| 隔离 Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`；禁 `7687`） | 既有测试实例 |
| 隔离 Milvus | `http://127.0.0.1:19530`（`qa-milvus`，`milvusdb/milvus:v2.4.6`），逻辑库 `qa_v152_b5`（非 `default`） | `docker ps`；表 `qa_v152_b5` 独立创建 |
| 角色 | 测试进程 DB 角色 `qa_user`；无业务用户/UI 流程（本包无界面任务，角色面由 D1 负责）；未使用真实业务身份 | 实测 |
| 开关（默认） | `QA_TEST_PG_RESET=full`、`WIKI_BATCH_VECTOR_DELETE_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=true` | `backend/app/config.py` / `_pg_reset.py`；`restore-check` exit 0 |
| 共享 Milvus 端口说明 | 本地 `test_b03_wiki_vector_delete.py` 闸只允许 19531（CI 才允许 19530）；本机 `qa-milvus-b03`（19531）为 Exited 且本包**不擅自起停容器** ⇒ 该测试用 `CI=true` + 19530 + 独立逻辑库 `qa_v152_b5`（仅影响该测试的端口白名单，无其它语义） | 代码 `test_b03_wiki_vector_delete.py:48`；`evidence/environment.txt` |

## 2. 开关与优先级（以代码为准，未改）

| 开关 | 默认 | 解析位置 | 说明 |
|---|---|---|---|
| `QA_TEST_PG_RESET` | `full` | `backend/app/tests/_pg_reset.py` | `full`/`shadow`/`selective`；未知值运行时告警回退 `full`；实验守卫严格拒绝未知值 |
| `WIKI_BATCH_VECTOR_DELETE_ENABLED` | `false` | `backend/app/config.py` / `wiki_page_service` | 仅删除提交成功后、命中 >1 页时走合并删除+单次 flush |
| `WIKI_VECTOR_SYNC_ENABLED` | `true` | `backend/app/config.py` | 总开关优先；四组实验必须保持 `true` |

## 3. 已有实现与可复用证据（同版/历史，仅登记）

| 能力 | 位置 / 提交 | 既有证据 | 本轮处置 |
|---|---|---|---|
| 四组环境守卫（A/B/C/D 开关、共享库/集合拒绝、独立脱敏标识、冻结三轮同版校验、restore-check） | `scripts/ci/b03_experiment_guard.py`（V1.5 · INT-08 交付，已在 main） | 单测 `backend/app/tests/unit/test_v15_int08_experiment_guard.py`（12 节点）；旧归档 `2026-12-22-v15-int08/verification.md` | **复用**；本轮在 31f910ee 重跑单测 + CLI 实测（`evidence/guard/`、`evidence/group-snapshots*/`） |
| B03-PG 公共夹具按状态清理 | `_pg_reset.py` / `_pg_support._truncateAll`；`test_b03_pg_reset.py` | `2026-12-18-v14-b03-pg/`（49 passed；371→119ms@151表） | **复用**；本轮在 0232 库复跑（见 verification） |
| B03-MV Wiki 批量删除 | `milvus_wiki_batch.py` / `WikiVectorService`；`test_b03_wiki_vector_delete.py` | `2026-12-18-v14-b03-mv/`；`2026-12-22-v15-int08/evidence/pytest-targeted.log` | **复用**；本轮隔离集合复跑 200 页/空命中/跨域同名/10 页 |
| P0-02 真实 Milvus 发布归属负例 | `backend/app/tests/integration/test_p0_02_v13_real_milvus.py`（`test_b0102_legacy_row_without_version_is_not_published`） | CI：#934 失败（run 51478835728）、#963/#964 通过（run 51889771764/51890508331） | **复现/回放**；核对证据与本地单跑（详见 verification） |
| B05 三轮分析器 | `scripts/ci/analyze_three_rounds.py` 等 | `evidence/pytest/unit-guard-b05.log`（17 单测） | **复用** |
| CI 基线 | 第 11 次重算 `958d3513`（`baseline.csv`） | `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` | **只比对、不修改**（`baseline-diff.csv`） |

## 4. T01 差异表（C01–C09 盘点结论）

| 编号 | 处置 | 初始状态（盘点） | 依据 / 缺口 | 责任人 |
|---|---|---|---|---|
| C01 | 复 | 已满足（可引用，本轮复核） | 守卫在 main；需在本轮 SHA 重跑 CLI 证明共享拒绝 + 独立标识 | B5（D1/D4 联调） |
| C02 | 验 | 缺全分片证据 | PG 定向/小样可本地复跑；**全分片累计降幅与最慢片**需四组隔离环境 | B5 + CI/发布 |
| C03 | 联 | 已满足（隔离集合小样可复跑） | 200 页/空命中/跨域同名既有用例；需在隔离库 `qa_v152_b5` 重跑 | B5（联 C03） |
| C04 | 验 | 缺证据/阻塞 | 12 份分组记录（ABCD/DCBA/BADC）需四组独立 PG/Milvus/Neo4j；本机仅单实例，守卫拒共享 | B5 + D 线（资源） |
| C05 | 验 | 缺证据/阻塞 | 冻结候选同 SHA 连续三轮完整 CI：需推送候选并触发远程 CI；本包不 push/不触发 | 发布负责人 + CI |
| C06 | 验 | 缺 0232 授权/撤权恢复对账 | 旧证据仅 0225 小样；本轮在独立恢复库复跑 0232 + 授权/撤权样本 | B5 + D1/D 线 |
| C07 | 复 | 已满足（守卫拒绝 + 待验登记） | 权限不足/依赖不可用：拒绝或登记待验，不扩权、不写 0 | B5 |
| C08 | 验 | 部分（默认恢复可本地验） | restore-check 默认/selective；本地默认恢复后关键正反例需复跑；全规模待 C04/C05 | B5 |
| C09 | 验 | 守卫协议通过/真实四组阻塞 | 四组指纹一致性 + 冻结三轮缺轮/混版拒绝可由守卫验证；真实四组与三轮需资源/权限 | B5 + CI |

## 5. #305 以来基线差异（T02 输入）

- `958d3513`（第十一次重算）之后到 `31f910ee`：**无新增/删除测试文件** ⇒ integration 分片文件清单（550）与 unit 文件清单（708）不变，排序取模 **0 轮转**；核心集合定义（51 套件）不变，`pytest --collect-only` 实收核心节点 **660** 与 `baseline.csv` 差集 **0/0**。
- 仅 3 个既有非核心测试文件追加节点（#306/#307）：`test_v15_app_01_designer.py` 6→13（shard 1）、`test_v15_ont_07_canvas.py` 6→7（shard 0）、`test_v15_app_01_designer_unit.py` 10→13（unit）。**不需重算 `baseline.csv`**；详见 `baseline-diff.csv`。
- 并行包已知新增 integration 文件（回合快照 2026-12-27T01:10Z）：`v152-d1` 有 1 个未提交 `test_v15_int_07_permission_matrix.py`（合并前统一重算；模拟插入索引 517，非核心文件 33 个轮转、core 行 0 轮转）；其余包与在途 PR #308/#309 仅改既有文件/无 backend 测试文件。B5 统一汇总见 `baseline-diff.csv`。
