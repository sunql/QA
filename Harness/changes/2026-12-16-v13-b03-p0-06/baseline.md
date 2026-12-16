# B03 · P0-06 —— baseline.md（发布基线口径）

包号 **B03** ｜ 分支 `feat/v13-b03-p0-06` ｜ 基点 `origin/main` = `993e7718`
产物：`baseline.csv`（1277 行数据 + 1 行表头）｜ 与 `2026-12-14-p0-06-batch1/baseline.csv` **同列同口径**

## 1. 被比对的 CI run（实际）

| 项 | 值 |
|---|---|
| run id | `49828383342` |
| head SHA | `8234970bcd76fe1319e4a01bc77c6ad510c1abff` |
| event / created | `push` / 2026-12-16T15:07:26Z |
| 结论 | CI 9/9 `success`；独立门禁 `merge-gate / failure-set-diff` = **failure**（作业 ID `153614372484`） |
| 核心集合检查 | `check_core_test_set.py --run 49828383342` ⇒ **退出码 0 / OK** |

⚠️ 该 run 的 head（`8234970b`）**不等于**本包基点（`993e7718`）——本包基点比它更靠后（多出 B02/C01/D03 三个合并提交）。
因此本包把「**实际 CI**」与「**本分支测试节点**」**分列两个口径**，不混用（见 `gate-diff.md` §2）。

## 2. 期望作业（9 个）

| 作业 | 分片 | 依赖 | 超时(分) |
|---|---|---|---:|
| Frontend / typecheck + coverage | - | node22, npm | 20 |
| Backend / unit shard 0..3 | 0..3 | postgres, neo4j | 90 |
| Backend / integration shard 0..3 | 0..3 | postgres, neo4j, milvus, minio | 120 |

与 2026-12-14 基线**逐项一致**（无增删改）。

## 3. 分片映射（与 `ci.yml` 同款）

| 范围 | 规则 | 来源 |
|---|---|---|
| backend unit | **路径稳定哈希**（sha256(相对 `app/tests/unit` 的路径) mod 4） | `backend/app/utils/ci_shard.py::assignShard` |
| backend integration | `find app/tests/integration -name 'test_*.py' -print0 \| sort -z` 后**下标 mod 4** | `ci.yml:452-464`（**刻意不改哈希**：`integration/` 存在跨文件副作用） |
| frontend | whole-job（无分片） | — |

## 4. 本分支测试节点（当前 HEAD）

| 口径 | 数量 | 分布 |
|---|---:|---|
| unit 测试文件 | **631** | 0=142 / 1=168 / 2=158 / 3=163 |
| integration 测试文件 | **469** | 0=118 / 1=117 / 2=117 / 3=117 |
| 核心集成套件 | **51** | 0 缺失 |
| 核心集成节点 | **586** | pytest `--collect-only` 实收 |

## 5. `baseline.csv` 列口径

| 列 | 含义 |
|---|---|
| `kind` | `job`（9 行）/ `core-suite`（51 行）/ `core-node`（586 行）/ `unit-file`（631 行） |
| `job` | 该行归属的 CI 作业名 |
| `shard` | 所属分片号（integration 作业行本身为 `-`） |
| `node` | `job` 行为空；其余为测试文件路径 / 测试节点 id |
| `depends_on` | 作业依赖服务 |
| `timeout_min` | 作业超时（分钟） |
| `baseline_status` | 本轮**未拉远程三轮**（B03.04 待跑）⇒ 作业行一律 `static`（静态期望） |
| `notes` | 备注 |

⚠️ `baseline_status=static` **不表示「绿」**：它只表示「这是**期望**作业/节点」；
真实结论以 `runs.csv` 与 `gate-diff.md` §1 的实际 run 为准。

## 6. 重生成命令

```bash
# 1) 收核心节点（真实收集，不是猜的）
cd backend
uv run python -m pytest --collect-only -q $(python3 -c \
  "import json; print(' '.join(json.load(open('../.github/ci-core-test-set.json'))['coreIntegrationTests']))")
# 期望：586 tests collected

# 2) 生成本文件同目录的 baseline.csv（脚本随本归档交付）
python3 tools/gen_baseline.py <repo_root> baseline.csv <collect_out.txt>

# 3) 独立复核（不需要 CI 权限）
python3 .github/scripts/check_core_test_set.py --repo sunql/QA --run <RUN_ID>
```

## 7. 已知限制

- `baseline_status` 只有 `static`：真实红绿要等 B03.04 在**冻结候选 SHA** 上跑三轮（命令与判定口径见 `verification.md` §5.1）。
- 核心节点数随**被参数化**的用例变化（pytest 节点 id 含参数）⇒ 586 是**当前参数组合**下的实收数；换环境（不同 Milvus/PG 版本）可能差个位数，属正常。
- 2026-12-14 的旧基线取自 `898105f4`，与 #602 的 head `d4dfb459` **不同线** ⇒ 比对时必须声明口径（`gate-diff.md` §2.1 / §2.2）。
