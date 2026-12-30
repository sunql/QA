# B01-F1 · tasks

## 1. 已完成

- [x] **T1** 复现 D-B01-01：5433 只读实测三作用域交叠（6 对象 × 3 ACTIVE）
- [x] **T2** 判定已登记的 B2 不足（一个域列装不下两个域）⇒ 改走 B1
- [x] **T3** 迁移 0235：`business_object_release_publication`（复合 PK + 两侧 FK RESTRICT + 索引；不回填；不改 0234）
- [x] **T4** ORM `BusinessObjectReleasePublication`（comment 与迁移逐字一致）
- [x] **T5** 写路径：保持写 0234 单指针 + 新增关系表 `ON CONFLICT DO NOTHING`
- [x] **T6** 读路径：单条 SQL（`UNION ALL` 关系表 ∪ 存量单指针回退），保 ≤1 次批查契约
- [x] **T7** `_pickCoverage`：任一 ACTIVE ⇒ PUBLISHED；否则域优先于全局；未知 ⇒ None
- [x] **T8** 交叠用例改为断言修复后口径（域归档后仍 PUBLISHED；全局也归档后才 ARCHIVED）
- [x] **T9** `_HEAD_REVISION` 由 `0234` 改 `0235`（head 钉死口径同步）
- [x] **T10** 迁移升级/降级实跑演练

## 2. 未完成 / 阻断

- [x] **T11** 缺口 #17：发布语义书面决定 —— **2/2 已签**（发布负责人 + 业务负责人 均为 孙启琳，2026-12-30）
- [x] **T12** 缺口 #8：CI selective 与 R20 四组矩阵冲突 —— **裁决为无冲突**（runner 的 `ISOLATION_ENV_VARS` 剥离 ambient `QA_TEST_PG_RESET`，按组 env 显式设；四组设计不变）见 `decision-ci-selective-vs-r20.md`
- [ ] **T13** C01 卡片契约复核 —— 待 C01/C02
- [ ] **T14** 0235 与 `test_business_object_published_release_migration.py`（`_PREV_REVISION="0233"` round-trip）同库跨用例干扰复核 —— 待 B01-F1/C02/B03
- [ ] **T15** 5433 是否已应用 0235 的**只读核对** —— 待环境方（**本包未连 5433，状态「未知」**）
- [ ] **T16** 合并 —— 待合并（授权齐全、#8 已裁；待 CI 结果与闸门裁决）

## 3. 明确不做

- ❌ 不改 0234 的列与既有写路径语义
- ❌ 不按 `manifest_json` 回填历史指针（B03-6 数据治理项仍待授权）
- ❌ 不动 5433（需授权 + 当日备份）
- ❌ 不代签业务负责人一栏
