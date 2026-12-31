# Q4-B02 · tasks ｜ 0235 多作用域发布状态验证

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B02_0235多作用域发布状态验证.md`
> 本包是 **B01-F1 原包的补验与补充总结**，**不重做**原包交付物。

## 1. 任务书 §2 执行步骤 → 逐条落地

| 任务书步骤 | 本包动作 | 状态 | 证据 |
|---|---|---|---|
| §2.1 在隔离 PG 副本记录 0234 状态，按当前 Alembic 配置升级至 0235；核对约束、索引、无自动历史回填，执行可逆演练 | 克隆 `qa_metadata_test_q4b02_mig`；记录 0234 快照（表清单 md5 `d4936e48…` / 186 表 / 存量指针）；upgrade → 核对约束+索引+0 回填；downgrade → upgrade 往返 | **DONE** | `verification.md` §2.1–§2.6 |
| §2.2 运行 `test_b01_publish_responsibility_regression.py`；验证全局、甲域、乙域先后激活与归档，重复激活、回滚复制、并发和空关系回退 | 既有 20 例重跑（20 passed）；**另补 6 例**（三作用域交叠 / 写读一致 / 未知不回落 / 存量回退 / 回滚副本 / 单条 UNION ALL）；「重复激活」以 `ON CONFLICT DO NOTHING` 幂等实测替代；「并发」= 同库并发干扰实测 | **DONE** | `verification.md` §1、§3、§4 |
| §2.3 对照 `business_object_publish.py` 的关系写入与读侧回退，核对不同权限角色的列表、详情和 API；断言任一有效覆盖仍 ACTIVE 时对象不误报已归档，关联细节不可越权 | 写路径（`writePublishPointers`）与读路径（`resolvePublishInfos`）逐对象对齐；交叠场景断言（域归档后仍 PUBLISHED）；**权限越权项引用既有回归**（`test_invisible_object_leaks_nothing`、`test_acl_owner_is_not_exposed_as_responsibility`），本包未新增越权用例（读侧 0235 关系表不改变可见性过滤，见下） | **DONE**（权限项**引用既有证据**，未新写） | `verification.md` §3.1–§3.2、§3.6 |
| §3.1 保留原 48 项报告与实际重跑差异 | **原包 48 / 25 / 73 三档口径全部逐字复现且无差异**（48 passed / 25 passed / 73 passed）；另重跑 0234 迁移文件 4 例（4 passed）。**唯一差异**：`test_b03_pg_reset.py` 在**非规范库名**下有 1 例红（库名硬编码前置，换规范库名即 25 passed ⇒ 非回归） | **DONE** | `verification.md` §1、§1.1、§1.1.1 |
| §3.1 批量查询不出现逐对象访问 | 实测读 `semantic_release` 的 SELECT **恰好 1 条**（含 UNION ALL 与 NOT EXISTS 回退） | **DONE** | `verification.md` §3.5 |
| §3.2 无记录沿用现有回退合同，历史未知值不伪造 | 关系表空 ⇒ 回退 0234 单指针；两者皆空 ⇒ **未知（None）**，不伪造 | **DONE** | `verification.md` §3.3、§3.4 |
| §3.2 隔离迁移结果和目标部署状态分列 | 四栏分列（隔离演练 / 本包测试库 / 5433 目标库 / 运行态后端） | **DONE** | `verification.md` §6 |
| §4 交 C01 真实对象编号、状态矩阵及迁移日志 | 已在 `summary.md` §4 交接清单给出（对象编号 `B02OBJ01/02/03`、状态矩阵、迁移日志行） | **DONE** | `summary.md` §4 |
| §4 交 B04 版本兼容结论 | 已在 `summary.md` §5 交接（版本兼容结论 + 缺口 #21 结论 + CI 血缘） | **DONE** | `summary.md` §5 |
| §5 先验证降级影响并保留关系数据快照；仅在授权副本演练，不能直接在共享库降级 | 降级影响已实测（关系表丢失、0234 列与存量指针完好、行不丢）；**关系数据快照** = 迁移前导出的 `(bo_code, release_id)` 行集（本包副本 2 行）；**全部演练只在 `qa_metadata_test_q4b02_mig` 副本**；5433 **未降级**（仅只读） | **DONE** | `verification.md` §2.4、`rollback.md` §2 |

## 2. B01-F1 原包遗留项 → 本包闭合情况

| 原包编号 | 原包状态 | 本包结论 |
|---|---|---|
| **T14** 0235 与 `test_business_object_published_release_migration.py`（`_PREV_REVISION="0233"` round-trip）同库跨用例干扰复核 | 未做 | **✅ 已实测并闭合结论**（干扰**存在**；同库**同进程串行安全**、**跨进程并发不安全** ⇒ **需要隔离库**；根因**不是** 0235 引入，见 `verification.md` §4） |
| **T15** 5433 是否已应用 0235 的只读核对 | 未做（状态「未知」） | **✅ 已核对**：`alembic_version=0235` / 193 表 / 关系表 **0 行** / `published_release_id` 非空 **0** / FK 均 RESTRICT / 索引在；并补充多作用域 ACTIVE 覆盖形态（`baseline.md` §3） |
| **T13** C01 卡片契约复核 | 未做 | **不在本包**（归 Q4-C01 / C02） |
| **T16** 合并 | 未做 | **不在本包**；本包**不推 main、不开 PR** |

## 3. 本包自建工作项

| # | 工作项 | 状态 |
|---|---|---|
| B02-1 | 隔离副本 0234→0235→0234→0235 往返演练 + 约束/索引/不回填核对 | **DONE** |
| B02-2 | 关系表 4 条 FK/PK 负例 + `ON CONFLICT DO NOTHING` 幂等 | **DONE** |
| B02-3 | 补验脚本 6 例（写读一致 / 三作用域交叠 / 未知不回落 / 存量回退 / 回滚副本 / 单条 UNION ALL） | **DONE**（6 passed） |
| B02-4 | 同库并发干扰实验（E2：含迁移往返）＋ 无 alembic 对照实验（E3） | **DONE**（结论见 `verification.md` §4） |
| B02-5 | 5433 只读核对（含多作用域覆盖形态） | **DONE** |
| B02-6 | 运行态后端核对（三消费者 Image ID / `alembic current` / health） | **DONE** |
| B02-7 | CI 证据按**内容**核销到本包基点（`dba1b06a` vs `d9d1ffcd` 关键文件逐字相同） | **DONE** |
| B02-8 | 六件套落档 | **DONE** |
| B02-9 | 复现原包 **48 / 25 / 73** 三档回归口径（规范库名 `qa_metadata_test`） | **DONE**（48 / 25 / 73 全 passed，与原包逐字一致） |
| B02-10 | **越权负例（0235 关系表路径）**：先实测既有负例是否恒真 → **假设被推翻**（既有覆盖有效）；补 1 例把**前置写进断言**的用例 | **DONE**（7/7 passed） |

## 4. 明确不做（纪律）

- ❌ 不重建表、不另加平行迁移（任务书明写）
- ❌ 不改生产代码 —— 本包只出证据；补验脚本**不进** `backend/app/tests/`（避免改动 CI 分片面），跑完即删
- ❌ 不写 5433（dev/prod 同库）—— 全程只读 SELECT
- ❌ 不用 sqlite 内存库、不用 mock 代替真实验收
- ❌ 不代签、不自动发布、不合并、不推 main、不开 PR
- ❌ 不按 `manifest_json` 回填历史指针（B03-6，需单独授权）
- ❌ 不为绕开 §4 的并发发现而改迁移脚本或改测试的 `_PREV_REVISION`（那是给产品让路换测试）
- ❌ 不把 `merge-gate` 的失败写成通过（不在本包授权范围）
