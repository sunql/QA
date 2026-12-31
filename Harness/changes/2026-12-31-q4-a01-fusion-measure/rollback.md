# Q4-A01 · 融合量纲、拆分与证据复测 · rollback

- 任务号：**Q4-A01**（第四批 V1.3 · A 线）｜日期 2026-12-31｜分支 `feat/q4-a01-fusion-measure`
- 变更性质：**纯评测编排层**（`backend/scripts/eval/fusion/**`）+ **新增合成单测** + **文档产物**。
  **无生产代码改动、无数据库迁移、无配置变更、无发版、无 CI 基线改动。**

## 1　回滚面评估

| 面 | 影响 | 说明 |
|---|---|---|
| **生产运行（`backend/app/**`）** | **无** | 本包**未改**任何产品代码；`git show --stat 69987834` 可核 |
| **数据库** | **无** | 未新增/修改迁移；未写 5433；专用库 5434 只被读取 |
| **镜像 / 部署 / 发版** | **无** | 未构建、未发布、未改 `docker/` |
| **CI 基线** | **无** | 未改 `.github/workflows/`、`.github/ci-core-test-set.json`、`ci-known-flaky-tests.json` |
| **评测编排层** | **判定口径变化**（见 §2） | 评分器 / 运行器 / 四模式结果表三处口径归一 |
| **已落盘 artifacts** | **无** | `artifacts/run-diagnostic8/` 未被改写；新增证据在 `artifacts/rescore-after-fix/`、`artifacts/key-comparison.*` |

## 2　回滚会带来的**判定口径回退**（必须知道）

回滚本次改动 ⇒ 评测层回到「单位字面等值 + 裸数值比较」：

| 键 | 回滚后判定 | 影响 |
|---|---|---|
| `FUSION-014#10/#11` | **fail**（VALUE_MISMATCH） | 语义相同（30% ≡ 0.3 比例）被判事实错 ⇒ **量纲误判回退** |
| `FUSION-013#10/#11` | fail（判定不变，但详情退回 `unit 期望 '比例' 实得 '%…'`） | **100 倍量纲差不再可见**（详情不再给归一值） |
| 四模式结果表 | 假绿**回退**：`FUSION-013#10/#11` 重新记 `status=PASS` / `root_cause=none` | 汇总 `byStatus` **漏计失败** |
| `FUSION-014#10/#11` | `value_match` 退回 `no`、`root_cause=value_dimension` | 归因指向错误的那两行 |

⇒ **建议不回滚**；若必须回滚，须同时接受上述口径回退，并在 A05 正式评分前**重新标注**这 4 键。

## 3　回滚步骤

### 3.1 只回滚代码（保留证据与归档）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-a01
git revert --no-edit 69987834
```

### 3.1b 只回滚**评审修复**那一批（保留首轮量纲修复）

评审修复在首轮修复之上（提交见 `git log`）。若只需回退 3 HIGH + 3 MEDIUM：

```bash
git revert --no-edit <评审修复提交 SHA>
```

⚠️ 回退后 `value_compare.py` 会变成**无人调用**的死模块 ⇒ 需同时删除，
且 `scoring.py` 会回到 803 行（**越过 800 行硬上限**）⇒ **不建议单独回退**。

### 3.2 只回滚代码，保留本模块新增文件（若下游已引用 `unit_convention`）

```bash
git revert --no-edit 69987834
# 随后单独删除：
git rm backend/scripts/eval/fusion/unit_convention.py \
       backend/scripts/eval/fusion/value_compare.py \
       backend/app/tests/unit/test_q4_a01_unit_convention.py
```

> ⚠️ `unit_convention.py` 是**新增**模块，无历史版本；删它必须同时删掉三处引用
> （`scoring.py` / `v15_runner_judge.py` / `v152_mode_results.py`）⇒ **以 `git revert` 为准**。

### 3.3 只删本包产物（保留代码）

```bash
rm -rf Harness/changes/2026-12-31-q4-a01-fusion-measure/
```

> ⚠️ 该目录含**原始证据**（`artifacts/run-diagnostic8/`，429 中断前的抢救产物）
> ⇒ **不要删**；要删请先整体归档。

## 4　回滚验证

```bash
cd backend
.venv/bin/python -m pytest \
  app/tests/unit/test_q4_a01_unit_convention.py \
  app/tests/unit/test_v15_int03_generation.py \
  app/tests/unit/test_v10_a03_fusion_runner_fix.py \
  app/tests/unit/test_p1_09_review_gate.py -q
```

- **不回滚**：期望 33 + 309 全绿；
- **回滚后**：单测文件 `test_q4_a01_unit_convention.py` 随 `git revert` 一并撤销 ⇒ 上述命令里的该文件路径会报「不存在」，属**预期**（其余文件仍须全绿）。

## 5　不可回滚项（本包没有）

- 无发版、无数据迁移、无配置切换 ⇒ **无需生产回滚预案**；
- 本包**未**改 5433、**未**推 main、**未**开 PR ⇒ 不存在「已生效待回退」的对外影响面。
