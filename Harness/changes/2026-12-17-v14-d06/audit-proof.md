# D06 · V1.4 —— 正文授权依据、角色差异与审计证明（专项交付 → D07）

2026-12-19 ｜ 包号 **D06 · V1.4** ｜ 基线 `5f6e6e99` ｜ 分支 `feat/v14-d06`
配套：`role-matrix.csv`（四类主体 × 操作可见集合）· `ownership-counts.csv`（隔离副本只读盘点）
上游：V1.3 D06 `2026-12-16-v13-d06-p0-08/audit-proof.md`（复用，不重写）

## 1. 谁凭什么能读到正文（V1.4 复核）

| 主体 | 审批依据 | 判定实现 | 拒绝 / 失败响应 |
|---|---|---|---|
| 普通用户 · **本人**会话 | ① 归属事实（`session_ownership` ∪ `session_message.user_id` 并集）② **当前**数据权限复核（`revalidateSessionReadAccess`：新会话 + 权威版本）③ 逐条可见性（`HistoryVisibility`：文档按当前状态、SQL 按当前资产授权 + 执行时指纹） | `session_guard.assertSessionOwnership` → `session_access_revalidation` → `history_visibility` | 失权 ⇒ 403；权威库不可用 ⇒ 503；无法归因 / 收窄 ⇒ 该条回答隔离（中性占位，不删行） |
| 普通用户 · **他人 / 混合 / 无主** | **无依据** ⇒ 拒绝 | 守卫在加载正文 / 继承上下文 / 调模型 / 生成文件 / 删除台账**之前**抛错 | 403（中性文案 `MSG_SESSION_NOT_OWNED`，不回显归属者 / 标题 / 费用 / 附件） |
| 普通管理员 · 跨用户**读**（他人 / 无主 / 混合） | ① `admin` 角色（排障）② **无主**正文：**以审计写成功为前提**（fail-closed） | 守卫 admin 分支 + `_auditAdminSessionAccess`（独立短会话 commit） | 放行 + 1 条 `SESSION_ACCESS`；无主审计失败 ⇒ **503**，不交正文 |
| 普通管理员 · **写 / 复制 / 删除**他人或无主会话 | **无依据** ⇒ 拒绝（#232） | 守卫 `isWrite` / `copy` 分支 | 403 `MSG_SESSION_ADMIN_WRITE_FORBIDDEN`（**先写审计再拒绝**） |
| 治理授权（未批准 / 不存在） | **无** —— 仓库只有 `admin` 一个内置治理角色；T05 已决策未实施 | `_isAdmin` 只判 `"admin"`；无 governance 分支 | 与普通用户同口径（元数据仅本人；正文 403） |
| 公共示例副本 | `session_ownership.is_public` 登记（脱敏 / 无原件引用 / 无台账） | 守卫 `facts.is_public` 分支 | 读 / 导出 / 复制放行；写 / 删除 / 续问 403 |
| 历史依赖未知（缺执行时指纹） | 当前批准契约（P1-03 T01/T02）：`policyStatus=unknown`（**不可证**），可见性按**当前**资产级重判；无法归因 ⇒ 隔离 | `HistoryVisibility._evaluateVisible` / `_dependencyStatus` | 缺依赖本身不伪造执行时权限；撤权后 403 / 逐条隔离 |

## 2. 审计写在哪、写了什么（V1.4 复核）

| 触发 | 动作 | 载荷 | 落点 |
|---|---|---|---|
| 管理员跨用户读（有主 / 无主 / 混合） | `SESSION_ACCESS` | `entity_type=session`、`entity_id_str=<sessionId>`、`actor=<admin userId>`、`before_json={"ownerUserId": <归属者或 null>}`、`after_json={"adminUserId": <admin userId>}` | `audit_log`（独立短会话 commit） |
| 管理员**被拒的写入**（续问 / 删除他人或无主） | `SESSION_ACCESS`（**先写后拒**） | 同上 | `audit_log` |
| 管理员**列表（元数据）**读取 | **不写** | — | **已知差异 2**：列表面一次看数十会话，仅逐会话详情 / 导出写审计（承 V1.3 role-matrix） |
| 管理员读公共示例 | **不写** | — | 普通读 |
| 普通用户被拒 | **不写** | — | 避免噪音 |

**V1.4 新增/复用节点**（本轮全部复跑 exit 0）：

- 元数据 vs 正文分离 + 审计载荷形状：
  `test_v14_d06_history_ownership.py::test_d06_02_metadata_and_body_are_separate_surfaces`
  （管理员列表可见 3 会话但审计 0 条；无主正文 200 + 1 条 `SESSION_ACCESS`，
  `before_json={"ownerUserId": null}`；普通用户列表无他人预览 / 无主不现，混合正文双归属者 403）
- 审计成功 / 失败：`test_p0_09_t03_public_example.py::TestAdminUnownedAudit`（既有）+ 本包
  `test_d06_02_audit_failure_blocks_body_but_not_metadata`
  （无主审计写失败 ⇒ 503，正文与 `messages` 均不出现；元数据列表不依赖审计 ⇒ 仍 200）
- 拒绝零副作用 + 审计按既有规则：`test_session_guard_api.py::TestD06V13_01ZeroSideEffect`
- 公共示例不写审计：`test_p0_09_t03_public_example.py::test_admin_reading_public_copy_is_not_audited`

## 3. 审计失败的口径与**已知差异**

| 场景 | 现行口径 | 依据 / 节点 | V1.4 处置 |
|---|---|---|---|
| 管理员读**无主**会话，审计写失败 | **503 fail-closed**，不交正文 | `session_guard.py`：`if not auditOk and ownerRef is None: raise 503`；`test_unowned_session_denied_when_audit_write_fails` + 本包 `test_d06_02_audit_failure_blocks_body_but_not_metadata` | **D06-C02 PASS**（该路径上审计是唯一授权依据） |
| 管理员读**有主**他人会话，审计写失败 | **仍 200**（授权依据是 admin 角色，审计只是留痕；写失败 `logger.exception`） | `test_owned_session_still_readable_when_audit_write_fails`（P0-08 既有锁定） | **已知差异 3**：若按 D06-C02 最严解释「所有治理读审计失败都不交正文」，此路径需另决策/变更（本包不改既有已批语义） |
| 管理员读**元数据列表** | 不写审计、无失败分支 | `listChatSessions` / `listSessions` | **已知差异 2**：元数据预览跨用户可见但无审计；承 V1.3（MEDIUM，记录不改） |
| 普通用户被拒 | 不写审计 | `TestD06V13_01ZeroSideEffect` | 维持 |

## 4. J07：正文授权**决策 vs 实际角色** —— 差异与实现依赖（缺角色只交差异）

**正式决策（T05 决策书，`Harness/changes/2026-12-15-t05-governance-role-decision/decision-brief.md`
§9「决策结果（2026-12-16 拍板）」）：**

- **D-1（OQ-1）**：**admin 也要进授权记录体系** —— 保留跨用户排障读取，但必须留下
  「谁授权、为什么」的记录（不是只有一条「读过了」流水）；治理写面须追到授权来源。
- **D-2（OQ-2）**：**governance 不继承 `requireAdmin`** —— governance 只管本体/对象治理面；
  用户 / 菜单 / 系统配置 / 审计仍属 admin；ONT-02 写面等 T05 落地后再改「admin 或 governance」。
- **D-3**：共享类禁写保持现状（与本包正文授权无关）。

**实际仓库事实（V1.4 复核）：**

| # | 事实 | 代码/证据位置 |
|---|---|---|
| F1 | 内置治理角色只有 `admin`（`ADMIN_ROLE_CODE = "admin"`）；无 `governance` 角色定义 | `backend/app/models/rbac.py:35`；本包测试断言 `ADMIN_ROLE_CODE == "admin"` |
| F2 | 生产代码无 governance 角色分支 / 能力位（`grep governance backend/app` 仅命中测试与注释） | `backend/app/api/v1/session_guard.py::_isAdmin` 只判 `"admin"` |
| F3 | 会话正文审批依据仍是「归属 + admin 角色」；**无**「谁授权、为什么」授权记录载体（`audit_log` 无授权来源字段） | 本包 `test_d06_02_metadata_and_body_are_separate_surfaces` 断言审计载荷仅 `{"ownerUserId"}` / `{"adminUserId"}` |
| F4 | 即使 DB 里建出同名 `governance` 角色并挂给用户，元数据仅本人、正文对他人仍 403 | 本包 `test_d06_02_governance_role_is_not_honored_metadata_or_body` |

**差异结论**：**决策 D-1/D-2 尚未落地为代码** —— 现状 = 「唯一治理角色 admin + 只写
`SESSION_ACCESS` 流水；无 governance 角色；无逐会话授权记录」。

**实现依赖（交签署人 / T05 实施另包，不在本包范围）：**

1. **角色与判定**：新增 `governance` 角色（RBAC `roles` 行 + 绑定机制），并在
   `session_guard.py` 增治理分支；**不得继承** `requireAdmin`（D-2）。
2. **授权记录载体**：新增「谁授权 / 覆盖哪条会话 / 有效期 / 是否仍有效」的表或审计扩展
   （D-1、OQ-4）；需迁移 —— 当前迁移头 **0218**，#255 占 0219 ⇒ 新迁移用 **0220+**。
3. **审计覆盖面裁定**：元数据列表是否写审计（已知差异 2）、有主会话审计失败是否改为
   fail-closed（已知差异 3）。
4. **公共示例入口**（OQ-3）属 T05 实施清单，不在 D06。
5. 本包**不造角色、不新增分支、不扩大任何正文读取**；J07「经授权治理人员」部分**不签**。

## 5. J08：旧消息缺依赖的隔离 / 重新授权（已批准规则 vs 未决口径）

**正式决策状态**：J08「缺依赖一律隔离」与否 **未决**（D07 待决 2；V1.3 D06 明示
「本轮不签该项验收」）。V1.4 仍无新裁决。

**已批准规则（P1-03 T01/T02 契约），本轮实测：**

| 情形 | 处理 | 标记 | 证据节点 |
|---|---|---|---|
| 有执行时指纹且与当前一致 | 展示 | `complete` | `test_p103_t02_legacy_baseline.py::test_matching_fingerprint_is_marked_complete` |
| 有指纹但当前不一致（收窄/变更） | 隔离旧聚合值 | `narrowed` | `test_p103_t02_legacy_baseline.py::test_narrowed_row_is_isolated_and_marked_narrowed` |
| **无**执行时指纹（存量行等），能归因到唯一数据源且当前资产仍授权 | 可见但**不可证** | `unknown`（**不得标 complete**） | `test_p103_t02_legacy_baseline.py::test_legacy_row_is_marked_unknown_and_still_released`；本包 `test_d06_03_missing_dependency_revoked_then_regranted` |
| 无指纹且无法归因 / 所需表失权 | 隔离该条（中性占位，保留行） | `unknown` | `test_p0_08_c05.py::test_c05_undeterminable_scope_isolates_sql_answer` |
| 撤权（**不清缓存**）后读取 | 403 / 逐条隔离，**不凭旧缓存放行** | — | 本包 `test_d06_03_missing_dependency_revoked_then_regranted`（直接删授权行、不调 `clearCache` ⇒ 403） |
| 恢复授权后读取 | 按**最新**授权重判（200），仍 `unknown` | `unknown` | 同上；DB `policy_fingerprint` 仍为 **NULL**（读路径不写回） |

**D06 建议（未定期间，不代签）**：

1. 保持**受限行为**：不把 `unknown` 当 `complete`、不以 unknown 放行无权资产、不扩大读取；
2. **不补造 / 不回填历史指纹**（那等于伪造执行时授权）；
3. 若签署人采纳 J08 字面（口径 B：缺依赖一律隔离），须另开变更并做**存量影响评估**
   （会隔离全部存量回答，`dependency_status.py` 模块注释已写明「推翻会隔离全部存量历史，
   需业务确认追溯强度」）；本包**未实施 B**。

## 6. 生产核对单（**只读**；本包未执行生产）

> 无生产授权 ⇒ **不执行存量变更**；生产数字一律 **unknown**（**不得写 0**）。
> 以下命令由发布负责人用**只读连接**执行（口令不入档）。

```bash
# ① 归属分类只读预演（不写任何表；输出仅脱敏 sessionId + 计数）
cd backend
DATABASE_URL=<生产只读连接> python -m scripts.session_ownership_backfill dry-run --output /tmp/v14d06-prod-dryrun.json

# ② 旧依赖未知存量（只读；assistant 带数据依赖但无执行时指纹）
PGPASSWORD=<pwd> psql -h <host> -p 5432 -U <user> -d <meta_db> -c \
 "SELECT count(DISTINCT session_id) FROM session_message
   WHERE role='assistant' AND policy_fingerprint IS NULL
     AND ( (sql_generated IS NOT NULL AND trim(sql_generated) <> '')
           OR chart_option IS NOT NULL AND chart_option::text <> 'null'
           OR table_option IS NOT NULL AND table_option::text <> 'null'
           OR steps_snapshot IS NOT NULL AND steps_snapshot::text <> 'null' );"

# ③ 管理员跨用户审计留痕（只读）
PGPASSWORD=<pwd> psql -h <host> -p 5432 -U <user> -d <meta_db> -c \
 "SELECT action, count(*) FROM audit_log WHERE action='SESSION_ACCESS' GROUP BY action;"
```

判据：

1. `dry-run` 退出码 `0`；`total = personal + organization + public + unknown + conflict`（互斥完备）；
2. `unknown` / `conflict` 不为 0 是正常的（存量无主 / 混合本就该隔离）—— 不得为好看填 0；
3. 旧依赖未知数量若为 0，须停下来确认口径（是否历史已被统一补指纹）—— 不允许为好看填 0；
4. `SESSION_ACCESS` 量级与管理员跨用户访问次数相符；若某条会话只有读审计却有管理员写入
   痕迹（`session_message.user_id = 管理员`）⇒ 修复前遗留冲突会话 ⇒ 列人工复核清单，
   **本包不代为修复**（禁止批量重写生产历史）。

## 7. 证据文件位置

| 文件 | 内容 |
|---|---|
| `role-matrix.csv` | 四类主体 × 操作逐格结论 + V1.4 节点 + 决策状态 |
| `ownership-counts.csv` | 隔离副本四类盘点（样本哈希 + 脱敏 id + 五类细分 + 计数块） |
| `evidence/sample-manifest.json` | 8 个合成样本哈希清单 |
| `evidence/ownership-summary.json` | 四类 / 五类计数汇总 |
| `evidence/dry-run-1.json` / `dry-run-2.json` | 只读预演两次（逐字一致） |
| `evidence/apply-1.json` / `apply-2.json` | 回填与重复执行（幂等） |
| `evidence/manual-revise.txt` / `ownership-after-manual.txt` | 人工修订 1 行 |
| `evidence/rollback.json` | 回退结果（reverted 3 / conflict 1） |
| `evidence/ownership-before-apply.txt` / `ownership-after-apply.txt` / `ownership-after-apply-2.txt` / `ownership-after-rollback.txt` | 登记表 + 批次台账快照（对账） |
| `evidence/dry-run-after-rollback.json` | 回退后只读逆向对账（四类计数变化） |
| `verification.md` | 命令、退出码、实际与预期、逐项结论 |
