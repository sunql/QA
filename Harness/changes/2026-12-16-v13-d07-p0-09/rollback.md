# D07 · P0-09 跨线联合验收 G1（V1.3）—— 回退

## 1. 本包的可回退性（本包自身）

| 项 | 结论 |
|---|---|
| 生产代码改动 | **零** ⇒ 本包**无需**生产回退 |
| 迁移 | **未新增** ⇒ 无 `alembic downgrade` 需求 |
| 配置 / 种子 / 环境变量改动 | **零** ⇒ 无需恢复 `.env` / `system_config` |
| 新增文件 | 3 个测试文件 + 1 个档案目录 ⇒ 回退 = 删文件 |

### 回退命令

```bash
cd <worktree>/v13-d07

# 若本包已被合入 main（当前**未合入**：三轮期间 main 冻结）
git revert dc6d6176            # 保留历史，不改写已推送的提交

# 若只是本地丢弃（未推送）
git reset --hard 29e189eb      # 回到冻结候选

# 或按文件精确移除
rm -f backend/app/tests/integration/test_p0_09_v13_d07_scope.py \
      backend/app/tests/integration/test_p0_09_v13_d07_doc.py \
      backend/app/tests/integration/p009_d07_support.py
rm -rf Harness/changes/2026-12-16-v13-d07-p0-09/
```

### 回退验证

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p0_09_batch1_recheck.py
→ 期望：57 passed（与 baseline §1 同）
```

## 2. 回退代价与风险

| 项 | 代价 | 风险 |
|---|---|---|
| 回退本包 | **无功能回退**（本包零生产改动）⇒ 只是少了 7 条取证用例 | 三组跨包接缝（J03 真收窄 / X01 同事务 / X03 复制后撤权 / X02 副本续问）**失去自动化回归** ⇒ 后续若有人改动这几处判定，**不会被 CI 拦住** |
| 保留本包 | CI 多 2 个文件 / 7 条用例（约 +11s） | 新增 `test_*.py` ⇒ `integration/` 分片「下标 mod 4」**轮转一位** ⇒ 需复核同分片邻居的顺序依赖（Milvus `qa_ci` 惰性创建 / Neo4j teardown-only 清图） |

⇒ **建议保留本包**；若因分片轮转顾虑暂不并入，则把两文件的用例**暂不纳入核心集合**
但仍随分支保留 ⇒ 至少本地/CI 非核心路径能跑。

## 3. 上游依赖的回退（D07 不负责，仅登记）

本包**只消费**已合入 main 的 D01/D02/D04/D05/D06/A01/A02/A03/B01/B02/B03 的结论，
**未改动**它们的任何文件 ⇒ 上游回退时本包无需同步回退（但本包引用的**节点路径**
会随之失效 ⇒ 需同步更新 `J01-J08.csv` 的节点列）。

| 上游 | 若其回退 | D07 的动作 |
|---|---|---|
| D05 | 撤权窗口语义变化 | 复核 `J05` / `X02` 行的节点路径是否仍存在 |
| D06 | 归属面口径变化 | 复核 `J06` / `J07` / `J08` 行的引用 |
| P1-03 | 指纹算法变化 | **必须**重跑本包 J03 两条用例（它们直接断言「收窄 ⇒ 指纹变化」） |

## 4. 灰度与放量纪律（G1 之外）

本包**不涉及生产放量**（零生产改动）。但 G1 放行后的生产侧纪律（由发布负责人
执行，本包只登记依据）：

| 纪律 | 内容 | 依据 |
|---|---|---|
| 停止扩大灰度 | 任一入口出现越权 / 错数 / 重复写入 ⇒ **立即停止**该入口 | `00_总控与派单顺序.md` §5.4 |
| 保留原权限限制 | 回退到上一已验版本时，**权限限制与审计不得放宽** | 任务书 §6「回退演练」 |
| 迁移回退 | 若放行批次含新迁移 ⇒ 先 `downgrade` 再回退镜像（D06 记录过 0148 的教训） | `Harness/changes/2026-12-15-v12-batch1-prod-todo/` |

## 5. 本包执行的回退演练（实测）

本包为**验收包**（无生产改动、无迁移）⇒ **无可演练的生产回退**。
已执行的等效动作：

| 动作 | 结果 |
|---|---|
| **变异还原演练**（= 生产改动的反向演练） | 5 组变异（M1–M5）逐条改坏生产判定 ⇒ 对应用例红 ⇒ **立即还原**；每次还原后 `git diff --stat` 复核**生产文件零改动** ⇒ exit 0 |
| **测试库清理演练** | 测试夹具逐例 TRUNCATE（`qa_metadata_test_v13d07`）⇒ 本包结束时该库可整体销毁，无残留 |
| **本包提交回退演练** | `git reset --hard 29e189eb` 可回到冻结候选（本包提交 `dc6d6176` **未推送** ⇒ 回退无历史污染风险） |

⚠️ **未执行**：生产侧回退演练（未部署生产 ⇒ 无对象可回退）。
登记在 `prod-pending.csv`，由发布负责人在发版窗口执行。
