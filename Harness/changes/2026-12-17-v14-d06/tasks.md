# D06 · V1.4 历史归属与治理读取 — 任务清单

任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D06_历史归属与治理读取_Harness_V1.4.md`
基线：`origin/main` `5f6e6e99`　分支：`feat/v14-d06`

每项标注 **已有证据 / 仅补测 / 需修改 / 外部待验**。本包**零生产代码改动**。

## 1. 执行清单（任务书 §3）

| 编号 | 任务书要求 | 登记 | 本轮动作与落点 |
|---|---|---|---|
| **D06.01** | 只读汇总正常 / 混合 / 无主 / 旧依赖未知四类数量，按样本哈希登记；无生产授权不得执行存量变更 | **仅补测 + 外部待验（生产）** | 专用库 `qa_metadata_test_v14d06` 造 8 个合成样本（四类各 2）；只读工具 `tools/d06_sample_drill.py inventory` 派生四类 + 完整 SHA-256 样本哈希 → `ownership-counts.csv` + `evidence/sample-manifest.json` + `evidence/ownership-summary.json`；`dry-run` 两次逐字一致（`DRYRUN_STABLE=yes`）。**未连接生产、未执行任何存量变更**；生产只留只读核对单（`audit-proof.md` §6） |
| **D06.02** | 核对 J07 正文授权决策与实际角色，分别验证元数据和正文、审计成功和失败；缺角色只交差异及实现依赖 | **已有证据 + 仅补测 + 外部待验（T05 实施）** | 复用 #232 管理员只读 + 禁止写他人会话 + 审计；新增 `test_d06_02_metadata_and_body_are_separate_surfaces`（元数据不写审计 vs 正文写审计；普通用户集合/预览）、`test_d06_02_audit_failure_blocks_body_but_not_metadata`（无主审计失败 503 不交正文、元数据仍 200）、`test_d06_02_governance_role_is_not_honored_metadata_or_body`（DB 建同名 `governance` 角色仍 403 + 列表无他人）。差异与实现依赖 → `audit-proof.md` §4、`role-matrix.csv` |
| **D06.03** | J08 按已批准规则验证缺依赖消息的隔离与重新授权；未定建议保持隔离，不补造历史指纹 | **已有证据 + 仅补测 + 外部待验（J08 口径裁决）** | 复用 `test_p103_dependency_contract` / `test_p103_t02_legacy_baseline`；新增 `test_d06_03_missing_dependency_revoked_then_regranted`：缺指纹 → `unknown`；**不 clearCache** 直接撤权 ⇒ 403；恢复 ⇒ 200 仍 `unknown`；DB `policy_fingerprint` 仍 NULL（不回填）。未决口径：现批准 = 口径 A（asset 级重判 + unknown 标记），建议未定期间保持受限/隔离，不补造指纹 |
| **D06.04** | 验证恢复后续问、复制、图表、摘要与导出；以隔离副本完成幂等预演及逆向对账 | **已有证据 + 仅补测 + 演练** | 复用 `test_c05_regrant_restores_access`；新增 `test_d06_04_regrant_restores_all_delivery_surfaces`（撤权全拒 → 恢复后五面一致：messages/图表 chartOption+tableOption、chat-history 摘要 + usage 聚合、export %PDF、续问落新消息、复制继承正文与图表负载）；隔离副本演练：dry-run×2 → apply×2（幂等 applied 0/skipped 8，ownership 段逐字一致）→ 人工修订 → rollback（reverted 3 / conflict 1）→ 回退后 dry-run 逆向对账（personal 4→3、conflict 1→2），证据在 `evidence/` |

## 2. 验收矩阵（任务书 §4）逐行结论

| 编号 | 条件与动作 | 判定依据 | 本轮结论 | 绑定节点 / 证据 |
|---|---|---|---|---|
| **D06-C01** | 用户自己的合法会话 | 正常读写 | **PASS** | `test_session_guard_api.py::TestD06RoleMatrix::test_regular_user_own_session_visible_on_every_operation`、`test_p0_08_c05.py::test_c05_owner_with_grant_sees_history_and_continues`（本轮复跑 exit 0）+ `test_v14_d06_history_ownership.py::test_d06_04_regrant_restores_all_delivery_surfaces` |
| **D06-C02** | 治理读取审核失败 | 返回受限结果，不交正文 | **PASS（无主正文）** / **已知差异（有主他人会话仍 200）** | `test_p0_09_t03_public_example.py::test_unowned_session_denied_when_audit_write_fails` + `test_v14_d06_history_ownership.py::test_d06_02_audit_failure_blocks_body_but_not_metadata`（503 且无正文/无 messages）；有主口径见 `test_owned_session_still_readable_when_audit_write_fails`（既有锁定）→ `audit-proof.md` §3 差异 3 |
| **D06-C03** | 他人会话 | 管理员不能续问、删除或复制 | **PASS** | `test_session_guard_api.py::TestD06AdminWriteBoundary::test_admin_write_into_foreign_session_is_rejected`、`::test_admin_delete_foreign_session_is_rejected`、`::test_admin_write_into_ownerless_session_is_rejected`；`test_p0_09_t03_public_example.py::test_admin_cannot_fork_other_users_session` / `::test_admin_cannot_fork_unowned_session`（本轮复跑 exit 0） |
| **D06-C04** | 旧消息缺依赖且权限恢复 | 按新策略复核，未知不能凭缓存放行 | **PASS** | `test_v14_d06_history_ownership.py::test_d06_03_missing_dependency_revoked_then_regranted`（不清缓存撤权 ⇒ 403；恢复后重判 200 且仍 `unknown`；指纹不回填）+ `test_p103_t02_legacy_baseline.py::test_legacy_row_is_marked_unknown_and_still_released`；J08「一律隔离」口径**决策未决** ⇒ 不签 J08 决策项 |

## 3. 原包回归边界（任务书 §4）

- 拒绝访问不新增消息、任务或副本，审计按既有规则写入 ⇒ 复用
  `TestD06V13_01ZeroSideEffect::test_reject_paths_create_no_messages_tasks_or_copies`（本轮复跑）。
- 混合归属列表不暴露他人预览 ⇒ 复用
  `TestD06RoleMatrix::test_regular_user_mixed_session_list_shows_only_own_preview` + 本包
  `test_d06_02_metadata_and_body_are_separate_surfaces`（`BOB-SECRET` 不现于 alice 列表）。
- 未知依赖策略未决不签验收 ⇒ J07「经授权治理人员」与 J08「缺依赖一律隔离」**不签**，
  只交差异 / 依赖 / 建议（见 `audit-proof.md` §4–§5）。

## 4. 与并行包的边界

- **D07**：D06 维护历史读取逻辑与专项交付物（`role-matrix.csv` / `ownership-counts.csv` /
  `audit-proof.md`），D07 汇总 G1；**不重复写 D07 的 J01–J08 联合用例**。
- **C02**：FIX-05 的 V18/V19/V20/V37 不属本包。
- **T05 / 治理角色**：不造角色、不新增分支；差异与实现依赖交签署人另包实施。
- **生产**：不部署、不连生产、不改生产存量；生产数字一律 **unknown**（不写 0）。

## 5. 未执行 / 外部待验

| 项 | 原因 | 责任方 / 复跑命令 |
|---|---|---|
| 生产四类存量真实数量 | **无生产授权**，未连生产；生产数字 = **unknown**（不写 0） | 发布负责人按 `audit-proof.md` §6 只读命令执行 |
| J07 治理角色与授权记录实施 | T05 已决策、实施未落地；缺角色只交差异与实现依赖（本包不造角色） | 签署人批准 → T05 实施另包（需新迁移 ≥0220 区段） |
| J08「缺依赖一律隔离」口径 | 业务未决（D07 待决 2）；现实现为口径 A | 签署人 / G1 裁决；若选 B 另开变更 + 存量影响评估 |
| 有主他人会话审计失败 fail-closed | 既有 P0-08 口径（审计仅留痕，仍 200） | 签署人若要求严式 D06-C02 须另决策/变更 |
| 真浏览器 / 前端验证 | 本包无前端改动，未起真浏览器 | 不适用（N/A：D06 无前端改动） |
| CI 全量门禁与覆盖率 | 未 push、未开 PR；全量 unit 套件不作本地门禁（已知 IO 挂起） | 合并后由 CI 跑；**新增 1 个 integration 文件 ⇒ 需重算 CI 基线（累计 +5 待统一重算）** |
