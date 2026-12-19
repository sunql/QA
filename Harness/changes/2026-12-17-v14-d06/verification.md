# D06 · V1.4 —— 验证记录（命令 / 退出码 / 实际与预期 / 样本指纹）

QA-System　｜　Harness V1.4　｜　D06（P0-08 · J07、J08）　｜　分支 `feat/v14-d06`　｜　基线 `5f6e6e99`

> 证据含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因与下游接收人。
> 禁存明文凭据、个人信息与未脱敏业务正文 —— 本文无口令 / 密钥 / 业务正文。

## 0. 环境（别名 `v14-d06`）

| 项 | 值 |
|---|---|
| 测试库 | `qa_metadata_test_v14d06` @ `localhost:5434`（`TEST_DATABASE_URL` = `DATABASE_URL`） |
| DSN 口令 | 从主检出 `backend/.env` 抄入 `/tmp/d06_env.sh`（**不入档**） |
| 迁移 | `alembic upgrade head` ⇒ head **0218**（exit 0；本包无迁移） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688` |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v14d06` |
| pytest | `python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest ...`（全程串行） |
| 生产 | **未连接 / 未写 / 未部署**；业务源未连接 |
| 角色 | 普通用户（asset 模式真实 DB 用户，非 admin）· 管理员（stub `root-admin` / admin）· `governance`（一次性差异对照） |

### 样本指纹（SHA-256）

| 文件 | SHA-256 |
|---|---|
| `backend/app/tests/integration/test_v14_d06_history_ownership.py`（**本包新增测试**） | `ede0f041e808e250e67f66b7ae253215d9dd6a335fc5bd06bf6c1a540a69503b` |
| `backend/app/tests/integration/p009_d07_support.py`（V1.3 夹具，复用） | `a94c6e491649d4a7a2e1ba69f9d39731f428971b991e763faae494e23d472747` |
| `backend/app/api/v1/session_guard.py`（**未改**，复用基线） | `a7a6f3c3d5dfcf12eb4ab11e97db1ce99f77133abc6ae518d17d7a199d075384` |
| `backend/app/services/history_visibility.py`（**未改**，复用基线） | `80a0ee99639e3c39b7ab0128aad4ef90724fef7c3699daa44527853a4eaf3fea` |
| `Harness/changes/2026-12-17-v14-d06/tools/d06_sample_drill.py`（盘点/演练工具） | `6997d583481d891f1a26abc2931ab8c835ebbf83ae70c2bfe6ba75b75c47b3af` |
| `ownership-counts.csv` | `1f4999654c62cd6b9cf976c10d7350ce205f7367170b758e3459195edf08bb48` |
| `evidence/dry-run-1.json` / `dry-run-2.json`（逐字一致） | `98c3f9abbbdad2fdb9c6adbf762d445accf9a780ce8a30e5d3b066b37af17028` |
| `evidence/apply-1.json` | `0a36e7f275e24db721bf45aa63ed7666b4ffe95e84ee1bfccb3a4c3320266ead` |
| `evidence/apply-2.json` | `2571bafad4a98157660226358432a65428acb990d6ebd9a5b30f4820ac138953` |
| `evidence/rollback.json` | `db881b9ca0e852f25354177f1d9df1b7fc98ccd383244f55d58e7252c95f50dd` |

## 1. 起始回归（基线，新增测试前）

```bash
cd backend && source /tmp/d06_env.sh
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_session_guard_api.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/integration/test_chat_history_api.py
```

| 项 | 实际 | 预期 | 退出码 |
|---|---|---|---|
| 起始三套件 | **72 passed in 65.48s** | 全绿 | 0 |

## 2. 新增测试（TDD：先写测试；首跑即绿 ⇒ 仅补测、无缺陷）

```bash
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -vv -p no:randomly \
  app/tests/integration/test_v14_d06_history_ownership.py
```

| 用例 | 对应 | 预期 | 实际 | 退出码 |
|---|---|---|---|---|
| `test_d06_02_metadata_and_body_are_separate_surfaces` | D06.02 / J07 | 管理员元数据列表可见且**不写审计**；正文 200 + 1 条 `SESSION_ACCESS`（`before_json={"ownerUserId": null}`，载荷无授权来源字段）；普通用户列表仅本人/无他人预览/无主不现；混合正文双归属者 403 | **PASSED** | 0 |
| `test_d06_02_audit_failure_blocks_body_but_not_metadata` | D06-C02 | 无主正文审计写失败 ⇒ **503**，正文与 `messages` 不出现；元数据列表（不依赖审计）仍 200 | **PASSED** | 0 |
| `test_d06_02_governance_role_is_not_honored_metadata_or_body` | D06.02 / J07 | `ADMIN_ROLE_CODE=="admin"`；DB 建同名 `governance` 角色挂给用户后：元数据列表不含他人会话、正文 403 中性文案、正文不出现 | **PASSED** | 0 |
| `test_d06_03_missing_dependency_revoked_then_regranted` | D06.03 / J08 / C04 | 缺指纹 ⇒ 200 + `policyStatus=unknown`；**不 clearCache** 删授权 ⇒ 403 无正文；恢复授权 ⇒ 200 仍 `unknown`；DB `policy_fingerprint` 仍 NULL | **PASSED** | 0 |
| `test_d06_04_regrant_restores_all_delivery_surfaces` | D06.04 | 撤权前五面可见（messages 含 chartOption/tableOption、chat-history 摘要、usage 聚合、export `%PDF`）；撤权后全拒 / 预览隔离占位 / 导出无字节 / 续问与复制 403；恢复后五面一致恢复；续问落新消息；复制副本继承正文与图表/明细 | **PASSED** | 0 |

⇒ 首跑 `5 passed in 6.54s`，退出码 0。**无 RED 阶段**（既有实现已满足；本轮为「仅补测」，每条用例均带前置对照与负例断言）。

## 3. 定向回归合并套件（起始 3 + 新 1 + 上游 J07/J08 两套件 + legacy baseline）

```bash
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_session_guard_api.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/integration/test_chat_history_api.py \
  app/tests/integration/test_v14_d06_history_ownership.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p103_t02_legacy_baseline.py
```

| 项 | 实际 | 预期 | 退出码 |
|---|---|---|---|
| 7 套件定向回归 | **114 passed in 82.84s (0:01:22)** | 全绿 | 0 |

其他：

| 命令 | 实际 | 退出码 |
|---|---|---|
| `.venv/bin/python -m ruff check <new test> <tool>` | `All checks passed!` | 0 |
| `git diff --check` | 无输出 | 0 |

## 4. D06.01 —— 隔离副本只读盘点（四类 + 样本哈希）

命令（`backend/` 下，`source /tmp/d06_env.sh`）：

```bash
TOOL=../Harness/changes/2026-12-17-v14-d06/tools/d06_sample_drill.py
PYTHONPATH=$PWD .venv/bin/python "$TOOL" seed --manifest ../Harness/changes/2026-12-17-v14-d06/evidence/sample-manifest.json
.venv/bin/python -m scripts.session_ownership_backfill dry-run --output ../Harness/changes/2026-12-17-v14-d06/evidence/dry-run-1.json
.venv/bin/python -m scripts.session_ownership_backfill dry-run --output ../Harness/changes/2026-12-17-v14-d06/evidence/dry-run-2.json
PYTHONPATH=$PWD .venv/bin/python "$TOOL" inventory \
  --csv ../Harness/changes/2026-12-17-v14-d06/ownership-counts.csv \
  --summary ../Harness/changes/2026-12-17-v14-d06/evidence/ownership-summary.json
```

| 步骤 | 实际 | 退出码 |
|---|---|---|
| `seed`（TRUNCATE + 8 合成样本；仅 `qa_metadata_test_v14d06`） | 8 samples，manifest 含完整 sha256 | 0 |
| `dry-run` #1 / #2 | `DRYRUN_STABLE=yes`（`cmp` 逐字一致） | 0 / 0 |
| dry-run 五类计数 | `personal 4 / organization 1 / public 0 / unknown 2 / conflict 1`，total **8** | 0 |
| `inventory` 四类计数 | **正常 2 / 混合 2 / 无主 2 / 旧依赖未知 2**，total **8** | 0 |

**样本登记（`sample_hash` = 完整 SHA-256；`session_id_masked` = sha256 前 12 位）**

| 类别（四类） | 五类细分 | `session_id_masked` | `sample_hash` |
|---|---|---|---|
| 正常 | personal | `63472a725ecc` | `63472a725eccbf68393ab02b06870183e5c01c6903813afc95ec43e69bd6291d` |
| 正常 | personal | `806e84de76f3` | `806e84de76f3e36ffaa81cc453f91f57bf8c1226fb293233c02a30539f5983dd` |
| 混合 | conflict | `84dbbf39e983` | `84dbbf39e9839b4a8de6b86b4076b14cdad5824c2663329d6c5d5417198923f1` |
| 混合 | organization | `dc7dbbdc946d` | `dc7dbbdc946d58d8eff1d930243a641884f8ab54b9ff53602ae24b5f7abd5660` |
| 无主 | unknown | `040dd06189be` | `040dd06189bef4b2cf7a9f98c1821e0a5a0936bf55313091599ef0c16f69d4ab` |
| 无主 | unknown（仅用量台账） | `d9b0973fcee2` | `d9b0973fcee268c97ec5036a370dd65088ada2349e313e2757243bdfef5b2896` |
| 旧依赖未知 | personal + sql 无指纹 | `07a4376f0d41` | `07a4376f0d41819905c16d402a975db4cfcd4c4c839447801e06580b4f7ace1d` |
| 旧依赖未知 | personal + chart 无指纹 | `73f80b09ed45` | `73f80b09ed459b1363551bf6be62fd36c8bec92ce143bbb70c85cafbecaa5bc3` |

> **生产未执行**：无生产授权 ⇒ 未连接生产、未执行任何存量变更；生产四类真实数量 = **unknown**（不写 0），
> 只读核对单见 `audit-proof.md` §6。

## 5. D06.04 —— 隔离副本幂等预演与逆向对账

| 步骤 | 命令（核心片段） | 实际 | 退出码 | 证据 |
|---|---|---|---|---|
| 预演 ×2 | `python -m scripts.session_ownership_backfill dry-run --output …` | 两次逐字一致 `DRYRUN_STABLE=yes` | 0 / 0 | `evidence/dry-run-1.json` / `dry-run-2.json` |
| 回填 #1 | `… apply --operator d06-drill --i-understand` | `applied=4, skipped=4, conflict=0`；批次 `0eade4c9-7d2f-4d15-8994-354ceb8d0d4e` | 0 | `evidence/apply-1.json` |
| 回填 #2（重复） | 同上 | `applied=0, skipped=8, conflict=0`；`OWNERSHIP_SECTION_IDENTICAL=yes`（归属行逐字不变） | 0 | `evidence/apply-2.json` / `idempotence-check.txt` |
| 人工修订 | `UPDATE session_ownership SET user_id='d06-outside', change_version=2, updated_time=now() WHERE session_id='v14d06-normal-2'` | `UPDATE 1` | 0 | `evidence/manual-revise.txt` / `ownership-after-manual.txt` |
| 回退 | `… rollback --batch-id 0eade4c9-… --operator d06-drill --i-understand` | **reverted=3, conflict=1, skipped=0**；回退批次 `cc924e06-a554-44c9-83d6-7211cb6deb53` | 0 | `evidence/rollback.json` |
| 回退后对账 | 只读 snapshot | 3 条 backfill 登记行删除；人工修订行保留（`806e84de76f3\|d06-outside\|backfill\|v2`）；混合/无主始终无登记行 | 0 | `evidence/ownership-after-rollback.txt` |
| 逆向对账 | 回退后只读 dry-run | 五类 `personal 4→3、conflict 1→2、organization 1、unknown 2`（total 8，互斥完备） | 0 | `evidence/dry-run-after-rollback.json` |

说明：`apply #2` 仍写 1 条批次台账（现状行为），但**归属行零变化** ⇒ 幂等（`applied=0`）。
人工修订行在回退时进入 conflict 复核、**不被覆盖**；回退后不恢复 fail-open。

## 6. 验收矩阵（任务书 §4）逐项

| 编号 | 结论 | 实际依据 |
|---|---|---|
| **D06-C01** 用户自己的合法会话 / 正常读写 | **PASS** | `test_session_guard_api.py::TestD06RoleMatrix::test_regular_user_own_session_visible_on_every_operation`、`test_p0_08_c05.py::test_c05_owner_with_grant_sees_history_and_continues`、`test_v14_d06_history_ownership.py::test_d06_04_regrant_restores_all_delivery_surfaces`（全绿；读/评/写/复制/续问/导出/删除均正常） |
| **D06-C02** 治理读取审核失败 / 返回受限结果，不交正文 | **PASS（无主正文）＋ 已知差异 3（有主他人会话）** | `test_unowned_session_denied_when_audit_write_fails` + `test_d06_02_audit_failure_blocks_body_but_not_metadata`（503、无正文、无 messages）；有主他人会话审计失败仍 200（`test_owned_session_still_readable_when_audit_write_fails`，既有 P0-08 口径锁定）→ 见 `audit-proof.md` §3 |
| **D06-C03** 他人会话 / 管理员不能续问、删除、复制 | **PASS** | `TestD06AdminWriteBoundary::test_admin_write_into_foreign_session_is_rejected` / `::test_admin_delete_foreign_session_is_rejected` / `::test_admin_write_into_ownerless_session_is_rejected`；`test_p0_09_t03_public_example.py::test_admin_cannot_fork_other_users_session` / `::test_admin_cannot_fork_unowned_session` |
| **D06-C04** 旧消息缺依赖且权限恢复 / 按新策略复核，未知不能凭缓存放行 | **PASS（技术口径）** | `test_d06_03_missing_dependency_revoked_then_regranted`（不清缓存撤权⇒403；恢复⇒200 仍 `unknown`；指纹 NULL 不回填）+ `test_p103_t02_legacy_baseline.py::test_legacy_row_is_marked_unknown_and_still_released`；**J08 决策项未决不签** |

## 7. 逐项登记（已有证据 / 仅补测 / 需修改 / 外部待验）

| 项 | 判定 | 依据 |
|---|---|---|
| D06.01 | **仅补测** + **外部待验（生产盘点）** | 新增只读盘点工具与样本哈希；生产数字 unknown（不写 0），未连接生产 |
| D06.02 | **已有证据 + 仅补测** + **外部待验（T05 实施）** | 复用 #232；新增元数据/正文、审计失败、governance 角色差异 3 条用例；缺角色只交差异与依赖（`audit-proof.md` §4） |
| D06.03 | **已有证据 + 仅补测** + **外部待验（J08 口径裁决）** | 复用 dependency_contract / legacy baseline；新增不凭缓存 + 恢复重判 + 不回填用例；未定建议保持受限、不补造指纹 |
| D06.04 | **已有证据 + 仅补测** + **演练** | 复用 C05 恢复授权；新增五面恢复；隔离副本幂等 / 逆向对账全通过 |
| 生产代码修改 | **无需修改（零改动）** | `git diff 5f6e6e99 -- backend/app` 仅有新增测试文件 |

## 8. 未执行 / 外部待验（明确原因 + 复跑条件）

| 项 | 状态 | 原因 | 复跑命令 / 条件 |
|---|---|---|---|
| 生产存量四类真实数量 | **外部待验（unknown）** | 无生产授权；不得执行存量变更 | 发布负责人只读执行 `audit-proof.md` §6 三条命令 |
| J07 治理角色与授权记录 | **决策已下、实施未落地**（未签） | T05 实施属另包；本包不造角色 | 签署人批准后另包：角色 + 授权记录表/审计扩展（迁移 ≥0220） |
| J08「缺依赖一律隔离」 | **未决（不签）** | D07 待决 2 无新裁决 | 签署人 / G1 裁决；若选口径 B 另开变更 + 存量影响评估 |
| 有主他人会话审计失败 fail-closed | **已知差异** | 既有 P0-08 口径（审计仅留痕） | 签署人若要求严式失效则另开变更 |
| CI 基线重算 | **待统一重算** | 本包新增 1 个 integration 文件；禁止分批重算 | 与当批其它新增文件合并后统一重算（累计 **+5**） |
| CI 全量门禁 / 覆盖率 | **未执行（本地）** | 本包未 push / 未开 PR；全量 unit 不作本地门禁 | 合并后由 CI 跑（80% 门槛不变） |
| 真浏览器 / 前端 | **N/A** | 本包无前端改动 | 不适用 |
