# 变更：2026-12-17-v14-d06（V1.4 · D06 历史归属与治理读取）

- **日期**：2026-12-19
- **作者**：Claude（QA-System · Harness V1.4 · D 线）
- **Phase**：V1.4 W2–3 · D06（P0-08 · J07、J08）
- **状态**：in-review（代码与归档已提交分支 `feat/v14-d06`；**未 push / 未开 PR / 未部署生产**）
- **关联变更**：[V1.3 D06](../2026-12-16-v13-d06-p0-08/summary.md)（#232，复用）· [V1.3 D07](../2026-12-16-v13-d07-p0-09/summary.md)（#238，J01–J08 决策记录）· [V1.4 D07](../2026-12-17-v14-d07/summary.md)（#254）· [V1.4 D01](../2026-12-17-v14-d01/summary.md) · [V1.4 D02](../2026-12-17-v14-d02/summary.md) · [T05 决策书](../2026-12-15-t05-governance-role-decision/decision-brief.md)
- **迁移版本**：无（**零迁移 / 零 DDL**）
- **MEMORY**：本包**未新增** MEMORY 条目（与同批 V1.4 归档一致）；按
  [变更记录强制规范](../../rules/变更记录强制规范.md) §一.3，**合并前**需补 1 条 MEMORY 索引（合入前待办）

---

## 1. 需求

D06 在 V1.4 负责「历史归属与治理读取」的增量核对与补测（任务书 §3 D06.01–D06.04）：

1. **D06.01**：只读汇总正常 / 混合 / 无主 / 旧依赖未知四类数量，按样本哈希登记；
   无生产授权不得执行存量变更；
2. **D06.02**：核对 J07 正文授权决策与实际角色，分别验证元数据与正文、审计成功与失败；
   缺角色只交差异及实现依赖（不造角色、不扩大正文读取）；
3. **D06.03**：J08 按已批准规则验证缺依赖消息的隔离与重新授权；未定建议保持隔离，
   不补造历史指纹；
4. **D06.04**：验证恢复后续问 / 复制 / 图表 / 摘要 / 导出；以隔离副本完成幂等
   预演及逆向对账。

验收矩阵 D06-C01（本人合法会话正常读写）/ C02（治理读取审核失败不交正文）/
C03（管理员不能续问/删除/复制他人会话）/ C04（旧消息缺依赖且权限恢复、未知不能
凭缓存放行）逐行判定见 `verification.md` §6。

## 2. 设计评审

本包**零生产改动**：复用 #232 管理员受审计只读 + 禁止修改他人会话 + 逐条可见性求值器。
各项口径选择（详见 `design.md`）：

| 议题 | 候选 | 决定 |
|---|---|---|
| 四类归属统计 | A 复用 `session_ownership_backfill_service.dryRun` 五类分类器并派生四类 + 样本哈希 / B 另写四类 SQL | **A（采纳）**：与回填口径同源，不造第二套分类器；旧依赖未知在 Python 侧判 JSON 空（避免 JSON `'null'` 误判） |
| J07 缺治理角色 | A 本包造 `governance` 角色与放行分支 / B 现状 admin 唯一 + 补测差异与实现依赖 | **B（采纳）**：任务书硬约束「缺角色只交差异及实现依赖」；不造角色、不扩大正文读取 |
| J08 未定口径 | A 已批准契约（unknown 标记 + 当前资产级重判）/ B「缺依赖一律隔离」 | **验证 A（不改）+ 建议受限/隔离**：B 影响全部存量历史，属业务未决；不补造 / 不回填历史指纹 |
| 测试放置 | 新建 1 个 integration 文件 / 塞进既有文件 | 新建 `test_v14_d06_history_ownership.py`（任务书允许）；**已登记需重算 CI 基线（累计 +5）** |

## 3. 数据模型变更

**无**。不改表 / 列 / 索引 / CheckConstraint，**无迁移**（测试库 `alembic upgrade head`
已到基线 head 0218）。

## 4. 接口契约变更

**无**。无 API / DTO / 状态机变更；`session_guard.py` / `history_visibility.py` /
`session_fork_service.py` 与基线 `5f6e6e99` 逐字一致。

## 5. 实现要点

| 文件 | 性质 | 说明 |
|---|---|---|
| `backend/app/tests/integration/test_v14_d06_history_ownership.py`（新增，5 用例） | 测试 | D06.02 元数据/正文分离 + 审计失败 + governance 角色差异；D06.03 缺依赖撤权（不清缓存）/ 恢复重判 / 不回填指纹；D06.04 恢复后五面一致（messages 图表、chat-history + usage 摘要、export PDF、续问、复制）+ 撤权负控 |
| `Harness/changes/2026-12-17-v14-d06/tools/d06_sample_drill.py`（新增） | 归档工具 | `seed`（仅 `qa_metadata_test_v14d06`；8 合成样本）/ `inventory`（只读四类 + 样本哈希 CSV/JSON）/ `snapshot`（登记表与批次台账对账） |
| `role-matrix.csv` / `ownership-counts.csv` / `audit-proof.md` | 专项交付 → D07 | 四类主体矩阵 + 四类盘点 + 正文授权依据/审计/角色差异/J08 口径/生产只读核对单 |
| `evidence/` | 证据 | 样本 manifest、dry-run×2、apply×2、manual-revise、rollback、回退前后快照、逆向 dry-run、幂等核对、测试日志 |

## 6. 测试

| 套件 / 命令 | 结果 | 退出码 |
|---|---|---|
| 起始三套件（修复前基线） | **72 passed in 65.48s** | 0 |
| 新增 `test_v14_d06_history_ownership.py`（首跑即绿，仅补测） | **5 passed in 6.54s** | 0 |
| 7 套件定向回归（起始 3 + 新 1 + `test_p0_09_t03_public_example` + `test_p103_dependency_contract` + `test_p103_t02_legacy_baseline`） | **114 passed in 82.84s** | 0 |
| `ruff check`（新测试 + 工具） | `All checks passed!` | 0 |
| `git diff --check` | 无输出 | 0 |
| 隔离副本幂等 / 逆向对账（8 合成样本） | dry-run×2 逐字一致；apply #1 `applied=4/skipped=4`；apply #2 `applied=0/skipped=8` 且归属段逐字相同；rollback `reverted=3/conflict=1/skipped=0`；回退后五类 `personal 4→3, conflict 1→2` | 0 |

无新增生产代码 ⇒ 无新增模块覆盖率门槛对象；全部既有测试通过。
未跑全量 unit（仓库已知 IO 挂起，不作本地门禁）；未 push ⇒ CI 未跑。

## 7. 安全审查

触发面：认证 / 授权 / 审计（本包只补测试，未改生产实现）。人工逐条自查：

| 级别 | 项 | 结论 |
|---|---|---|
| **MEDIUM（已知差异，记录不改）** | 管理员元数据列表跨用户可见且**不写审计**（已知差异 2，承 V1.3） | 已在 `audit-proof.md` §3 登记；本包测试钉住现状；待签署人决定是否收紧 |
| **MEDIUM（已知差异，记录不改）** | 管理员读**有主**他人会话审计写失败仍 200（授权依据=admin 角色，审计仅留痕；已知差异 3） | 既有用例锁定；若按 D06-C02 最严解释须另决策/变更 |
| **HIGH（决策未落地，不放行）** | T05 D-1「admin 进授权记录体系」未实现：审计载荷仅 `ownerUserId` / `adminUserId`，无「谁授权、为什么」；无 governance 角色 | 只交差异与实现依赖（`audit-proof.md` §4）；本包不造角色、不扩大正文读取 |
| **MEDIUM（未决）** | J08 缺依赖口径未决（现口径 A：unknown 可见但不可证） | 建议保持受限、不补造历史指纹；口径 B 另开变更 |
| 无 | 侧信道 / 注入 / 密钥 | 拒绝文案中性不回显；未接触生产/凭据入库；证据仅脱敏 id 与合成数据 |

## 8. 部署验证

- **未部署、未连生产、未切流量、未外发业务内容、未代签验收、未 push**。
- 隔离环境：`qa_metadata_test_v14d06` @ `localhost:5434`（可销毁）· Neo4j `bolt://localhost:7688` ·
  Milvus `qa_v14d06`；`alembic upgrade head` exit 0（head 0218）。
- 真实数据库验证：隔离副本 8 合成样本走 `scripts.session_ownership_backfill` 七步演练
  （dry-run ×2 / apply ×2 / 人工修订 / rollback / 逆向对账），全部 exit 0，证据见 `evidence/`。
- **生产数字 = unknown**（不写 0）：四类存量、旧依赖未知存量、管理员审计量均未生产采集；
  只读核对单见 `audit-proof.md` §6。
- **CI 基线义务**：新增 1 个 integration 测试文件 ⇒ **需重算 CI 基线**
  （当前台账已累计 +4 ⇒ 本包 +1 = **+5**，须当批统一重算一次，禁止分批）。

## 9. 关联

- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D06_历史归属与治理读取_Harness_V1.4.md`
- 设计 / 验证 / 回退：`design.md` · `verification.md` · `rollback.md` · `tasks.md` · `baseline.md`
- 专项交付（→ D07）：`role-matrix.csv` · `ownership-counts.csv` · `audit-proof.md`
- 上游：`../2026-12-16-v13-d06-p0-08/summary.md` · `../2026-12-16-v13-d07-p0-09/J01-J08.csv` ·
  `../2026-12-17-v14-d07/g1-checklist.md` · `../2026-12-15-t05-governance-role-decision/decision-brief.md` ·
  `../2026-12-17-v14-d01/role-snapshot.md`
- Wiki：`Harness/wiki/session-ownership.md` · `Harness/wiki/data-permission.md`
- Rules：`Harness/rules/权限与安全规范.md` · `Harness/rules/测试规范.md` · `Harness/rules/变更记录强制规范.md`
- 下游接收人：**D07**（汇总 G1）· 签署人（T05 / J08 决策）

## 10. 判定

| 项 | 判定 | 依据 / 前提 |
|---|---|---|
| **能否交接** | ✅ **能** | 六件套 + 三专项 + 证据 + 工具齐全；全部命令可复跑；未执行项列出原因与复跑条件 |
| **能否验收** | ⚠️ **部分可提交 D07** | D06-C01/C03 **PASS**；D06-C02 **PASS（无主正文）** 但有主他人会话审计失败为已知差异；D06-C04 **技术口径 PASS**，J08 决策未决**不签**；J07「治理角色」缺角色**不签**（只交差异与依赖）；生产数字 unknown |
| **是否可启用** | ⚠️ **测试环境可启用 / 不得切生产** | ① 零生产代码改动 ⇒ 不改变任何线上行为；② J07 治理角色与授权记录未落地（T05 另包）；③ J08 口径与有主审计失败口径待签署人裁决；④ 生产条件 unknown、未获发布授权；⑤ 新增 integration 文件须随批重算 CI 基线 |
