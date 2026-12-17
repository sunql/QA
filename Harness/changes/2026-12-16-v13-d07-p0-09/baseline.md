# D07 · P0-09 跨线联合验收 G1（V1.3）—— 基线

## 提交与环境

| 项 | 值 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/D07_P0-09_跨线联合验收_G1_Harness_V1.3.md` |
| 总控派单 | `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/00_总控与派单顺序.md` |
| 冻结候选 HEAD | `29e189eb`（`feat(p0-06): B03 · V1.3 CI 性能专项`） |
| 工作分支 | `feat/v13-d07-p0-09`（自 `29e189eb` 拉出，**未 push**） |
| 本包提交 | `dc6d6176`（仅新增测试文件；**零生产代码改动**） |

环境别名：

| 组件 | 别名 | 备注 |
|---|---|---|
| PostgreSQL | `localhost:5433/qa_metadata_test_v13d07` | 独立可销毁；alembic head `0218`；本包**未新增迁移** |
| Neo4j | `bolt://localhost:7688` | 不碰 `7687`（生产实例） |
| Milvus | `qa_v13d07` | 本包**未写向量**（不触发 flush 配额） |

测试执行纪律：pytest **全程串行**，统一入口
`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest …`（fcntl 排他锁）。

## 起点基线（未改动的既有实现 —— 全部复用，不重建）

| 能力 | 位置 | D07 的用法 |
|---|---|---|
| 四入口可见性统一求值器 | `app/services/history_visibility.py`（`HistoryVisibility` / `MessageVisibilityInput` / `isolateUnverifiableHistory`） | J03/J04/X02 的判定依据 |
| 执行时权限指纹 | `app/services/data_permission_resolver.py`（`computeCurrentFingerprint` / `computePolicyVersion`） | J03 的「当前指纹」算子 |
| 行/列/脱敏策略指纹 | `app/services/data_permission_contract.py`（`_policyFingerprints`） | J03 收窄 ⇒ 指纹变化的关键 |
| 资产授权合并 | `app/services/data_permission_asset_service.py`（`resolveEffectiveAssets`） | J03 真实收窄的写入面 |
| 复制可见性过滤 + 同事务归属 | `app/services/session_fork_service.py`（`forkSessionCopy`） | X01/X02/X03 的被测面 |
| 导出交付前复核 | `app/services/export_delivery_recheck.py`（`recheckExportDelivery`） | J05/X02 的被测面 |
| 会话归属守卫 | `app/api/v1/session_guard.py`（`assertSessionOwnership`） | J06/J07 的被测面 |
| 跨进程撤权屏障夹具 | `backend/app/tests/integration/p007_d05_support.py`（`_Gate`） | **D05 已交，本包直接复用**（任务书「勿另建夹具」） |

## 上游已合入 main 的包（本包只消费其结论，不重造）

| 包 | 交接物 | 本包引用的结论 |
|---|---|---|
| D01（P0-01 授权范围） | `Harness/changes/2026-12-16-v13-d01-p0-01/`（`scope-proof.json` / `asset-check.csv` / `identity-audit.csv`） | J01/J03 的授权侧口径；生产四项之一（调度身份 / 资产歧义）的依据 |
| D02（ONT-01 目录授权） | `Harness/changes/2026-12-16-v13-d02-ont-01/`（`directory-matrix.csv`） | J06/J07 的目录面角色口径 |
| D05（P0-07 跨进程撤权） | `Harness/changes/2026-12-16-v13-d05-p0-07/`（`evidence/propagation-summary.json` / `cache-recovery.md`） | J05/X02 的撤权窗口语义；`_Gate` 屏障夹具 |
| D06（P0-08 历史归属） | `Harness/changes/2026-12-16-v13-d06-p0-08/`（`role-matrix.csv` 46 行 / `audit-proof.md`） | J06/J07/J08 的归属面口径 |
| D04（P1-07 模型路由） | `Harness/changes/2026-12-16-v13-d04-p1-07/` | 受控数据模型白名单口径（续问用例的前置） |
| A01/A02/A03 | `Harness/changes/2026-12-16-v13-a0{1,2,3}-*/` | J04 的引用侧口径（A03 的 `_citationsUnverifiable` 版本维） |
| B01/B02/B03 | `Harness/changes/2026-12-16-v13-b0{1,2,3}-*/` | D07.04 的同版三轮与门禁判据 |

## 本包起点（改动前）的既有证据状态

| 验收项 | 起点证据 | 缺口 |
|---|---|---|
| J01 | `test_p0_09_t01_asset_key_gate.py::test_history_isolates_same_name_other_owner` | — |
| J02 | `test_p0_09_t02_visible_history.py`（4 入口） | — |
| J03 | `test_p103_dependency_contract.py::test_changed_fingerprint_isolates_old_aggregate` | **只验证「指纹不等 ⇒ 隔离」半段**；未验证「收窄 ⇒ 指纹变化」 |
| J04 | `test_p0_08_c05.py::test_c05_revoked_document_citation_is_isolated` | 未覆盖「同一条回答既有 SQL 又有已失权引用」的混合形态 |
| J05 | D05 `test_d05_03d_export_in_window_revocation_blocks_byte_delivery` | — |
| J06 | `test_p0_09_t03_public_example.py`（13 条） | — |
| J07 | `test_p0_09_t03_public_example.py::TestAdminUnownedAudit`（9 条） | 「显式正文授权」= T05 待决（见 `g1-checklist.md` §待决） |
| J08 | `test_p103_dependency_contract.py::test_x03_mixed_old_and_new_dependency_status_unknown` | 「恢复后按最新策略重新判定」的**复判**面未单独取证 |
| X01 | `test_p0_09_batch1_recheck.py::test_x01_fork_registration_failure_leaves_no_orphan` | 注入点在 flush **之前** ⇒ 证明不到「同事务」 |
| X02 | 同上 + D05 03d | asset 模式的**交付窗口**未单独取证 |
| X03 | `test_p0_09_batch1_recheck.py::test_t02_fork_copies_only_visible_answers` | 覆盖的是「复制**时**已失权」，不是「复制**后**才撤权」 |

## 起点基线跑数（改动前）

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p0_09_batch1_recheck.py
→ 57 passed in 66.97s     # exit 0
```

本包**不改动任何生产文件** ⇒ 该基线在包末仍须全绿（见 `verification.md` §回归）。
