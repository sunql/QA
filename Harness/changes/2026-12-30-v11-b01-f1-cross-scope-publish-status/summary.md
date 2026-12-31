# B01-F1 · 跨作用域发布状态纠偏 — summary

## 1. 核心结论

D-B01-01（域/全局交叠 → 对象误显示 ARCHIVED）**已修**：改走 **B1 关系表**
（迁移 0235），读侧「任一 ACTIVE 覆盖 ⇒ PUBLISHED」。
本地 **48 passed**（D-B01-01 范围）+ **25 passed**（CI 守卫）= **73 passed**；
迁移升级/降级**实跑可逆**，影响行数 **0**。

**缺口 #17 / #8 均已闭合**：发布语义决定书 **2/2 已签**（孙启琳兼任业务负责人 2026-12-30）；
CI selective vs R20 四组矩阵 **裁为无冲突**（runner 剥离 ambient env，四组设计不变）。

## 2. 逐项验收登记（任务书 §6 模板）

| # | 期望 | 实际 | 状态 | 证据 |
|---|---|---|---|---|
| 1 | 复现 D-B01-01 | 5433 只读实测：6 对象 × 3 ACTIVE（GLOBAL+ASSET+PROCUREMENT） | PASS | `baseline.md` §3 |
| 2 | 判定 B2 是否足够 | **不足**：一个域列装不下两个域 ⇒ 全局归档后仍误报 | PASS | `design.md` §2 |
| 3 | 迁移可逆 + 影响行数 | upgrade/downgrade 实跑；影响行数 **0**（新空表、不改 0234） | PASS | `verification.md` §2 |
| 4 | 批查 ≤1 SQL | 单条 `UNION ALL`（关系表 ∪ 存量单指针回退） | PASS | `design.md` §3.3 |
| 5 | `null`=未知不回落已发布 | 保持不变 | PASS | `design.md` §3.4 |
| 6 | 交叠场景正确 | 域归档→PUBLISHED；全局也归档→ARCHIVED | PASS | `verification.md` §3.1 |
| 7 | 发布语义授权 | **2/2**（发布负责人 + 业务负责人 孙启琳 2026-12-30） | **PASS** | `decision-publish-semantics.md` |
| 8 | CI selective vs R20 四组 | **裁为无冲突**（runner 剥离 ambient `QA_TEST_PG_RESET`，按组 env 显式设） | **PASS** | `decision-ci-selective-vs-r20.md` |
| 9 | C01 契约复核 | 未做 | **NOT_RUN** | 缺口 #20 |
| 10 | 5433 是否已应用 0235 | **已应用并复核**（2026-12-31：备份 → 5434 副本彩排 → 5433 应用；`alembic_version=0235`、表 192→193、BO 10→10、SR 9→9、关系表 0 行未回填、FK 均 RESTRICT；往返 downgrade/upgrade 可逆） | **PASS** | 本节下方「5433 应用记录」 |

## 3. 验证摘要（本地 + CI）

| 范围 | 结果 | 库 | 开关 |
|---|---|---|---|
| **CI（PR #403，run `52773513243`，`ea6f8a1d`）** | **9/9 success**；`integration shard 3` 1373 passed / 9 skipped | CI 5434 | selective（integration + unit） |
| D-B01-01 三文件 | **48 passed** | `qa_metadata_test_mig0235` | 默认 full |
| `test_b03_pg_reset.py` | **25 passed** | `qa_metadata_test` | selective |
| 四文件合并 | **73 passed** | `qa_metadata_test` | selective |

### 3.1 5433 应用记录（缺口 #19 闭合 · 2026-12-31）

用户授权后执行，全程「备份 → 彩排 → 应用 → 复核」四段式。

| 阶段 | 动作 | 结果 |
|---|---|---|
| Phase 0 预检（只读） | 查 `alembic_version` / 表数 / 行数 | `0234`；192 表；`business_object` 10；`semantic_release` 9；0235 表**不存在** ✓ |
| Phase 1 回滚锚点 | `pg_dump -Fc` → `backups/pg/qa_metadata_pre0235_2026-12-31_0849.dump` | 19.8MB；`pg_restore --list` 可读（2057 条目）；`backups/` 已 gitignore |
| Phase 2 彩排（5434 副本） | dump 恢复到 `qa_metadata_test_rehearse0235` → upgrade → downgrade → 再 upgrade | 往返全干净：`0234/192 表 ⇄ 0235/193 表`，`business_object` 恒 10，`semantic_release` 恒 9，关系表恒 0 行 |
| Phase 3 应用（5433） | `alembic upgrade head` | `Running upgrade 0234 -> 0235` |
| Phase 4 复核 | 版本 / 表数 / 行数 / FK / 存量指针 | `alembic_version=0235`；193 表（只多 1）；BO 10→10、SR 9→9；关系表 **0 行**（按设计不回填）；`published_release_id` 非空 = 0；两个 FK 均 **RESTRICT**；`/api/v1/health` **HTTP 200** |

**回退办法**：先 `alembic downgrade 0234`（可逆，已实测；0235 表为空，摘表零数据影响），
再换回旧镜像。**顺序不可颠倒** —— 旧镜像的 alembic head 是 0234，DB 在 0235 时
`alembic upgrade head` 会报 `Can't locate revision '0235'` ⇒ 容器起不来。

⚠️ **未随本记录闭合的事项**：现役后端镜像（`qa-system-backend` / `qa-backend:offline`，nav-1229）
的 alembic head 仍是 0234 ⇒ **backend 容器在换镜像前一旦重启即 restart 循环**。
解除办法 = 部署含 0235 的新镜像（三个消费者 `qa-backend` + `qa-agent-orchestration-worker` +
`qa-document-worker` 必须一起 recreate）。此项属「本地发版」范畴，与本迁移授权相互独立。

## 4. 未修复但已上报的根因（不在最小修复范围）

- **B03-6 历史指针缺失**：0234/0235 均不回填 ⇒ 迁移前已发布对象恒 `null`=未知。
  补录需授权，且**禁止**按 manifest 成员关系自动回填。
- **O-14 仍未对齐**（`o14_aligned=false`）：11 条真值 vs 868 项快照，
  阻断方 = 业务建模人员 + C4。D01-R 已给出「禁止跨粒度相减」的口径清单。

## 5. 阻塞 / 待下游

| 缺口 | 内容 | 责任 |
|---|---|---|
| #17 | 发布语义书面决定（**2/2 已签**） | ✅ 已闭合 |
| #8 | CI selective vs R20 四组矩阵 —— **裁为无冲突**（四组设计不变） | ✅ 已闭合 |
| #18 | 本六件套（**本目录**） | ✅ 已闭合 |
| #19 | 5433 `alembic_version` 核对 —— **已应用 0235 并复核**（含彩排与回滚锚点） | ✅ 已闭合 |
| #20 | C01 `publishStatus` 契约复核 | C01 / C02 |
| #21 | 0235 与 0233 round-trip 同库跨用例干扰 | B01-F1 / C02 / B03 |
| #22 | 回归数口径统一（**已统一 48/25**） | ✅ 已闭合 |

## 6. 回退

`git revert c19a57d2` + `alembic downgrade 0234`。
存量数据零影响（0235 不回填；降级只摘空表）。详见 `rollback.md`。

## 7. 提交记录

| SHA | 内容 |
|---|---|
| `c19a57d2` | D-B01-01 B1 关系表 + 迁移 0235 + 读/写路径 + 交叠用例改口径 |
| `e7b4fdc2` | CI integration 分片改 selective + G1 签认结论（同 PR #403） |
| `ea6f8a1d` | CI unit 分片也设 selective（修 unit shard 撞 90 分钟上限） |

**均在 PR #403（分支 `docs/ui-v15-b-after`），挂起未合并。**
