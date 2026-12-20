# D03 · 回退方案（V1.4）

> 任务书 §6：「回退验证：回退增量展示，保留服务端权限和原列表。图不一致先暂停受影响写入。」

---

## 1. 改动清单（可回退的最小单元）

| # | 文件 | 改动 | 影响面 | 可独立回退？ |
|---|---|---|---|---|
| 1 | `backend/app/services/ontology_service.py` | 新增 `_resolveAliveParent()`；`createClass` / `updateClass` 改用它（父类须**存在且有效**） | **只收紧**：原本会被接受的「墓碑父类」写入现在 422 | ✅ 是（改动自洽：一个函数 + 两处调用点） |
| 2 | `backend/app/services/ontology_service.py` | `updateClass` 最前面加 `SELECT ... FOR UPDATE` 行锁 | 并发改父串行化；不改动任何权限/校验口径 | ✅ 是（删 4 行） |
| 3 | `backend/app/services/messages_zh.py` | 新增 `MSG_PARENT_CLASS_EXPIRED` | 纯文案 | ✅ 是 |
| 4 | `backend/app/api/v1/procurement_bindings.py` | `listBindings` 传 `onlyEffectiveCounts=effectiveOnly` | **只收紧**：`effectiveOnly=true` 时的条数不再含候选/已失效子行 | ✅ 是（1 行） |
| 5 | `frontend/src/components/ontology/ClassCardGrid.tsx` | 组徽标 `count={ownCards.length}` → `count={allCards.length}`；二级组加 `data-testid` | **只改展示**：徽标显示该组总数而非已渲染张数；`data-testid` 供测试定位 | ✅ 是 |

⚠️ **无迁移**（head 仍 0219）⇒ 回退**不需要** `alembic downgrade`。
⚠️ **无 DDL / 无种子数据变更 / 无配置变更** ⇒ 回退不需要数据修复脚本。

## 2. 回退验证（逐项）

### 2.1 回退「增量展示」（改动 5）

| 动作 | 期望 |
|---|---|
| 把 `count={allCards.length}` 改回 `count={ownCards.length}` | 卡片视图恢复旧呈现（徽标 = 已渲染张数）；**服务端权限与列表不受影响**（改动 5 纯前端） |
| 命令 | `cd frontend && npx vitest run src/tests/V14D03OntologyCards.test.tsx` ⇒ 徽标用例**变红**（该用例正是钉住新口径的） |
| 风险 | 低（纯呈现）。⚠️ 回退后「计数与明细不一致」的口径裂缝**回归** ⇒ 仅当业务坚持旧口径时回退 |

### 2.2 回退「服务端权限与原列表」（改动 4）

| 动作 | 期望 |
|---|---|
| `git checkout -- backend/app/api/v1/procurement_bindings.py` | `GET /procurement-bindings?effectiveOnly=true` 的条数恢复「全量」口径；`GET /effective` 与 admin 详情**不受影响**（它们本来就不经这条路径） |
| 命令 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly app/tests/integration/test_v14_d03_effective_bindings.py` ⇒ `test_d03_04_effective_only_list_count_is_self_consistent` **变红**（钉住新口径） |
| ⚠️ 注意 | 回退会**恢复**「同一生效绑定在两个端点给出两个 `propertyCount`」的不自洽 ⇒ **不建议回退**，除非业务明确要求管理台全量视图也显示候选条数 |

### 2.3 回退「父类有效性校验」（改动 1 + 3）

| 动作 | 期望 |
|---|---|
| `git checkout -- backend/app/services/ontology_service.py backend/app/services/messages_zh.py` | 墓碑父类重新可被选为父类（**继承链可能悬空**）；`createClass` / `updateClass` 恢复原逻辑 |
| 命令 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly app/tests/integration/test_v14_d03_inheritance.py` ⇒ `test_new_class_with_expired_parent_is_rejected` 与 `test_update_parent_to_expired_parent_is_rejected` **变红** |
| ⚠️ 风险 | **中**：回退后「子类指向已失效父类」的悬空继承链会重新出现 ⇒ 只在业务坚持「允许挂墓碑父类」时回退（当前**无**该业务口径） |

### 2.4 回退「行锁」（改动 2）

| 动作 | 期望 |
|---|---|
| 删掉 `updateClass` 里的 `SELECT ... FOR UPDATE` | 恢复「并发改父丢更新」的旧行为 |
| 命令 | 同 2.3 的套件（并发用例**不会**变红 —— 该竞态**不是确定性复现**，见 `verification.md` §5 的说明）⇒ 回退判据要看**代码 diff**，不看测试颜色 |
| ⚠️ 风险 | 低（只是恢复旧的并发语义）。但**不建议**回退：行锁只影响并发时序，不改变任何单请求的结果 |

## 3. 「图不一致先暂停受影响写入」

本包的图相关残留（D03.03 并发改父 ⇒ 图同步在 commit 之后 ⇒ 图上最终边可能与 PG 终值不同）：

| 步骤 | 动作 | 命令 / 判据 |
|---|---|---|
| 1 | **暂停**受影响写入 | 停用本体类写端点（维护窗口内不开放「改父类」操作）⇒ 期间只有读 |
| 2 | 对账 PG 与图 | `GET /api/v1/ontology/classes` 的 `parentClassId` 与 Neo4j `(:Class)-[:SUBCLASS_OF]->(:Class)` 的目标逐类比对 |
| 3 | 修复 | admin 点「补图信息」（`syncMissingGraph`，`POST /api/v1/ontology/embeddings/sync-missing-graph` 一族）⇒ 幂等重建 SUBCLASS_OF 边 |
| 4 | 复核 | 重新对账 ⇒ PG 与图一致后**恢复写入** |

⚠️ 本包**未**实现「PG 与图的持续对账」（那属 D07 / P1-05 的增量对账面）⇒ 上面第 2 步是**手工**的。

## 4. 总回退（一键回本包全部改动）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-d03
git revert <D03 提交 SHA>          # 或：git checkout <基线 SHA> -- \
                                  #   backend/app/services/ontology_service.py \
                                  #   backend/app/services/messages_zh.py \
                                  #   backend/app/api/v1/procurement_bindings.py \
                                  #   frontend/src/components/ontology/ClassCardGrid.tsx
```

| 回退后要跑 | 期望 |
|---|---|
| 后端 | `test_ont_02_acceptance.py` + `test_ontology_class_grouping.py` + `test_ontology_class_grouping_acceptance.py` 全绿（**原列表与原权限未动**） |
| 前端 | `ClassTabAuthorizedView.test.tsx` + `OntologyClassCard.test.tsx` + `OntologyPage.test.tsx` 全绿 |
| ⚠️ 本包新增的测试 | 会**变红**（它们钉住新口径）⇒ 回退时**一并移除**本包新增的 3 个 integration 文件 + 1 个前端测试文件，否则 CI 必红 |

⚠️ **迁移**：无 ⇒ 无 `alembic downgrade` 步骤。
⚠️ **生产**：本包**未部署** ⇒ 无生产回滚动作。
