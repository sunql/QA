# ONT-04 关系有效期 · Tasks（缺口对照表 / 验收节点）

## 1. 缺口对照表

| 缺口编号 | 现状事实（recon 结论） | 本包处置 | 验收节点 |
|---|---|---|---|
| **G-01** ONT-04 阻塞 #3 | `document_entity_relation` **没有** `valid_from` / `valid_to` ⇒ 关联有效期只能靠文档状态 / 生效日间接推导 | 迁移 **0225** 增两列（TIMESTAMPTZ，**可空**）+ CHECK `ck_doc_rel_valid_range` | `test_check_schema_drift.py`（38 例绿）+ `alembic upgrade/downgrade/upgrade` 实跑（#272 迁移在场条件下）+ `alembic check` 无本包新增差异 |
| **G-02** 无有效期判定 SSOT | 仓内**没有**任何「关联有效期」判定 ⇒ 读侧各写一套就会成第二套 | 新增 `backend/app/services/knowledge/relation_validity.py`（**唯一**口径，纯函数） | `test_v14_ont04_relation_validity.py`（13 例绿） |
| **G-03** ONT-04 五态缺「关联自身有效期」一维 | `_basisStatus` 只看文档级三件事（status / effective_date / 已发布版本） | ONT-04 读侧**优先**关联窗口、**回落**文档级推导；五态仍互不混同 | `test_v14_ont04_knowledge_evidence.py::test_t05_relation_validity_window_drives_basis_status` |
| **G-04** P1-05 公共语义不可改 | `relation_access` 被其它包消费（`document_search` / `relation_inventory` / `relation_reconcile` 等） | **只增不改**：三个读入口加**可选** `validityAt`（默认 `None` ⇒ 行为不变） | P1-05 既有套件全绿（`test_v14_p105_relation_*` 4 个 unit 文件） |
| **G-05** 存量行零改写 | 加非空列会要求回填 ⇒ 写入未经确认的事实 | 两列**可空**；皆空 = 无期限约束 = 恒有效 | 迁移只 `add_column`，**零 UPDATE**；`alembic downgrade` 实跑无数据损失（本库无数据） |
| **G-06** 迁移号冲突 | 开工时 main 最高号 `0222`；`0223`（#271）随后合入 ⇒ `0225`/`0222` 会出两个 head；再后 **0224 被缺口线 2（PR #272）占用**（已开 PR、CI 在跑） | 两次让号 ⇒ 最终 **`0225` / `down_revision="0224"`**（`git mv` 保留历史；**0224 归 #272**；不伪造迁移） | `alembic heads` = **单 head `0225`**（#272 迁移在场条件下实测）；`test_shipped_chain_has_single_head` 绿 |

## 2. 任务分解与结论

| 任务 | 结论 | 实际修改 | 真实阻塞 / 遗留 |
|---|---|---|---|
| **T01 Recon（只读）** | ✅ 完成 | 归档 `baseline.md` §2（P1-05 三个读入口的过滤条件；ONT-04 五态来源；新增列后的语义变化；与 P1-05 口径对应表） | 无 |
| **T02 立唯一口径** | ✅ 完成 | `knowledge/relation_validity.py`（`evaluateRelationValidity` 纯函数 + `relationValidityPredicate` SQL 谓词 + `asUtc` 归一） | 边界「右闭」与仓内文档级「左闭右开」差一个瞬间 ⇒ 已登记（`design.md` §2.1），D02/D03 可一常量改齐 |
| **T03 加列（迁移）** | ✅ 完成 | `0225_relation_validity_window.py`（两列 + CHECK；down_revision=0224） | **0224 归缺口线 2 / PR #272** ⇒ 本包 **须待 #272 合入 main 后 rebase** 再跑全套（编排顺序，非缺陷） |
| **T04 ORM 对齐** | ✅ 完成 | `models.py`：`valid_from` / `valid_to`（`nullable=True` + `comment`）+ `ck_doc_rel_valid_range` | `models.py` 另有 11 条**既有** ruff 告警（未动） |
| **T05 读侧消费（P1-05）** | ✅ 完成（只增不改） | `relation_access.py`：三入口加可选 `validityAt` | 有效期**默认不参与过滤** ⇒ 写入口/检索侧何时启用由 D02/D03 决定 |
| **T06 读侧消费（ONT-04）** | ✅ 完成 | `object_knowledge_service.py`：`_now()` + `_relationBasisStatus()`（优先窗口、回落文档级） | 无 |
| **T07 测试** | ✅ 完成 | 单测 13 例（新文件）+ 集成 1 例（加进**既有** integration 文件） | — |
| **T08 归档** | ✅ 完成 | 本目录六件套 + `Harness/wiki/data-model.md` 增补 | — |
| **T09 写入口 / 回填** | ❌ **不做**（YAGNI + 边界外） | — | **待 D02/D03**：写入口何时填窗口、撤销语义、是否回填 |

## 3. 五情形覆盖对照

| 情形 | 单测 | 集成（真实 PG + 完整 API 链路） |
|---|---|---|
| 无期限（存量行） | `test_unbounded_window_is_always_effective`、`test_five_scenarios_matrix[None-NNone-EFFECTIVE]` | `DOC-VALID` ⇒ `VERIFIED`（回落路径） |
| 已过期 | `test_expired_window_is_excluded` | `DOC-REL-EXPIRED`（文档 ACTIVE + 有发布版本）⇒ `EXPIRED`，原因含「有效期」 |
| 尚未生效 | `test_not_yet_effective_window_is_excluded` | `DOC-REL-FUTURE` ⇒ `NOT_YET_EFFECTIVE`，原因含「有效期」 |
| 有效期内 | `test_window_covering_now_is_effective` | `DOC-REL-WINDOW` ⇒ `VERIFIED` |
| 候选不参与正式判断 | （由 P1-05 既有机制承担，本包未改） | `DOC-CANDIDATE` ⇒ 不在 `formal`，在 `candidates` |
| 过期 / 冲突 / 缺依据 / 服务失败**不混同** | 既有 T05 用例（未改，仍绿） | 关系级 `EXPIRED` 与文档级 `EXPIRED` **原因文案不同**（可区分） |

## 4. 提交记录（本地，**不 push、不开 PR、不合并**）

rebase 到 `b0f71b71`（0223 合入 main）后的最终提交序列：

1. `6539fd46` feat(v14-ont04-relvalidity): 关联有效期窗口列（迁移 **0225**）+ 有效期判定口径 SSOT
2. `a90fafae` feat(v14-ont04-relvalidity): ONT-04 依据状态优先用关联自身有效期（回落既有推导）
3. `34f5714d` test(v14-ont04-relvalidity): 五情形用例（无期限 / 已过期 / 尚未生效 / 有效期内 / 候选不参与）
4. `16849913` docs(v14-ont04-relvalidity): 归档六件套 + data-model wiki
5. `62a546e8` docs(v14-ont04-relvalidity): 迁移号引用更正（**0224 归 #272，本包最终 0225**）
6. `1d951416` docs(v14-ont04-relvalidity): 归档补记一次并发导致的假红取证
7. `7bc88f5f` refactor(v14-ont04-relvalidity): 迁移号 0224 → **0225**（0224 归缺口线 2 / PR #272）

⚠️ 这 7 个 SHA 是**最终**编号；因两次迁移号改号而重建过一轮
（改号前为 `d4207aec` / `104f7ed3` / `749826df` / `12b7af0b` / `3e78c0ea` /
`9cd36406`）⇒ **内容一致**，仅迁移号字面量与 commit message 不同。

### 迁移号变更史（真实，两次让号）

| 阶段 | 迁移文件 | revision | down_revision | 触发 |
|---|---|---|---|---|
| 开工 | `0225_relation_validity_window.py` | `0225` | `0222` | main head = 0222 |
| 第一次改号 | `0224_relation_validity_window.py` | `0224` | `0223` | #271（0223）合入 main ⇒ 0222 两个下游 |
| **最终** | **`0225_relation_validity_window.py`** | **`0225`** | **`0224`** | **#272（0224）已开 PR 占用 0224** |

⚠️ rebase 前的旧 SHA（`bae3bcaa` / `3c99aacb` / `6374b876`）已因迁移号改名而重建，
**内容一致、仅迁移号与 commit message 不同**。**未伪造过任何迁移**。

## 5. CI 基线

- **未新增 `integration/` 测试文件** ⇒ integration 分片归属（排序后下标 mod 4）**不变**
  ⇒ **无需重算 CI 基线**。
- 新增 **1 个 `unit/` 测试文件**（`test_v14_ont04_relation_validity.py`）
  ⇒ unit 分片按**路径 sha256 哈希**分配 ⇒ **不移动其它文件的归属** ⇒ **无需重算**。
- 改动**既有** integration 文件 `test_v14_ont04_knowledge_evidence.py`（**加** 1 个用例，
  不删不改既有断言）⇒ 该文件用例数 +1（该分片的用例计数会变，**由 B03 在本批合入后
  统一重算一次**，本包不单独重算）。
