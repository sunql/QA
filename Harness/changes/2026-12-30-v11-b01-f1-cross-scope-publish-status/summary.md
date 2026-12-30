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
| 10 | 5433 是否已应用 0235 | **未知**（未连库） | **NOT_RUN** | 缺口 #19 |

## 3. 验证摘要（本地 + CI）

| 范围 | 结果 | 库 | 开关 |
|---|---|---|---|
| **CI（PR #403，run `52773513243`，`ea6f8a1d`）** | **9/9 success**；`integration shard 3` 1373 passed / 9 skipped | CI 5434 | selective（integration + unit） |
| D-B01-01 三文件 | **48 passed** | `qa_metadata_test_mig0235` | 默认 full |
| `test_b03_pg_reset.py` | **25 passed** | `qa_metadata_test` | selective |
| 四文件合并 | **73 passed** | `qa_metadata_test` | selective |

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
| #19 | 5433 `alembic_version` 只读核对 | 环境方 |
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
