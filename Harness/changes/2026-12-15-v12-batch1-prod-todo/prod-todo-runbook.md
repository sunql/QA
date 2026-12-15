# V1.2 批次 1｜生产侧待办执行单（只读核对 + 决策 + 观测）

> 2026-12-15 · 范围：P0-01 / P0-02 / P0-07 / P0-08 / P0-09 / P1-03 / P1-09 的**生产侧开放项**
> ⚠️ **本文件里的命令由生产机持有人执行**，本次交付只出命令与判据，不代跑、不代改生产。

## 0. 纪律

1. **本批全部核对命令都是只读的**（`audit` / `plan` / `dry-run` / `shadow` / `eval --run`）。
   写操作（`apply` / 回填 / 迁移）**不在本单授权范围内**，需另行书面授权。
2. **数字未知不得写 0**：生产上「启用调度缺执行身份数」「资产歧义数」「已批准题数」
   在拿到本单命令的真实输出前，一律记「未知」，**不得**写成 0。
3. 任何脚本在生产上**只读**执行仍可能触发连接池与锁：单条串行执行，不并发。
4. 输出里出现**用户名 / 正文 / 连接串 / 密钥**时，先脱敏再入档（脚本本身已只输出结构信息，
   但 `--output` 落盘前仍要人工过一眼）。

---

## 1. P0-01.T02｜存量调度执行身份核对（**只读**）

### 为什么必须做
迁移 0202 给 `agent_schedule` 加了执行身份 `user_id`。存量调度在生产**匹配不到行**
（`agent_definition.owner` 实为**组织/部门 code**，不是 username）⇒ 存量调度 `user_id` 为 NULL
⇒ 部署后首次执行被**跳过**（fail-closed）。**生产真实数量未知** ⇒ 必须先取零值证据再放行。

### 命令（生产机，在 compose 目录外均可；脚本读容器内 `DATABASE_URL`）

```bash
qa_compose exec -T backend python -m scripts.p0_01_schedule_identity_audit audit \
  --output /tmp/p001-sched-audit.json
qa_compose exec -T backend python -m scripts.p0_01_schedule_identity_audit plan \
  --output /tmp/p001-sched-plan.json
```

`audit` / `plan` 均只读、任意库可跑；输出**不含**用户名/正文/连接串。

### 判据

| 字段 | 含义 | 放行要求 |
|---|---|---|
| `countsByActive.active.null_identity` | 启用任务且 `user_id IS NULL` | **必须为 0** |
| `countsByActive.active.invalid_user` | 启用任务且 `user_id` 指向停用/不存在用户 | **必须为 0** |
| `countsByActive.active.pending` | 上面两项之和 | **必须为 0**（否则不放行） |
| `countsByActive.active.source_conflict` | `user_id` 指向启用用户、但 `agent_definition.owner` 是**另一个**启用用户 | 单列，**不计入 pending**，但**必须逐条人工确认**（两来源指向不同主体 ⇒ 哪个才是执行身份需业务定） |

组织 code（如 `PROCUREMENT_DEPT`）匹配不到用户 ⇒ 落 `unresolved`，**不猜、不扩权**。

### 停下条件

- `active.pending > 0` ⇒ **不放行**；先出补录方案（`plan` 的输出即建议值），再走单独授权的补录流程。
- `source_conflict > 0` ⇒ 需要业务确认「执行身份以谁为准」，不是技术问题。

### 归档

把两份 JSON 的**脱敏摘要**（计数表 + 逐行 `scheduleId/agentCode/status/ownerCode/isActive`）
存入 `Harness/changes/2026-12-15-v12-batch1-prod-todo/evidence/`。

---

## 2. P0-01.T01｜资产键歧义盘点（**只读**）

### 为什么必须做
新口径按**完整资产键**授权（`v1:<type>:<database>:<owner>:<name>`）。同一张表名可能出现在
多个 owner 下（`PURCHASE.ORDER_DETAIL` / `FINANCE.ORDER_DETAIL`）⇒ 目录解析出现
**多匹配**时**不扩权**（歧义即拒绝），但必须知道生产上有多少这种歧义、会不会挡住现役任务。

### 命令

```bash
qa_compose exec -T backend python -m scripts.p0_01_asset_key_backfill dry-run \
  --output /tmp/p001-asset-dryrun.json
qa_compose exec -T backend python -m scripts.p0_01_asset_key_backfill shadow \
  --output /tmp/p001-asset-shadow.json
```

`dry-run` / `shadow` 均只读、任意库可跑。

### 判据

- 每条歧义（`multi_match`）必须落到「**旧口径放行 / 新口径拒绝**」的对照结论上
  （与隔离库演练同构：`Harness/changes/2026-12-15-p0-01-batch1/asset-diff.csv`）。
- `zero_match`（目录里根本没有该对象）同理：新口径拒绝、旧口径放行 ⇒ 属于**收紧**，需确认收紧面。
- 盘点结论若显示「现役调度依赖的表在目录里查不到」⇒ 该调度在新口径下会被跳过 ⇒ 必须在放行前解决。

### 停下条件

任一现役（启用）调度依赖的表出现在 `zero_match` / `multi_match` 且无处置 ⇒ **不放行**。

---

## 3. P0-02｜真实 Milvus 可见性复验（**只读**评测，但会写评测结果表）

### 为什么必须做
P0-02 的可见性矩阵（`Harness/changes/2026-12-15-p0-02-batch1/milvus-visibility.csv`）是在
**替身 Milvus** 上验证的指针/对账逻辑；「真实 Milvus」下的可见性必须另跑一次才算数。

### 三个硬前提（踩过就是假绿）

1. **必须 `purge` → `seed` → `run`**：直接 `run` 时存量目录的 v2 向量不可见 ⇒ 指标上限只有 0.185
   （历史实测），会被误读成「检索能力崩了」。
2. **必须用 `--corpus-only`（集合仅含语料）口径**做基线对照：共享集合里的 21 篇非语料文档会
   污染对照，把 v1 的分压低 ⇒ 对差失真。
3. **删除后要延迟复查**：`segment` 未 `sealed` 的行会重新出现 ⇒ 删完等一个 seal 周期再核。

### 命令

```bash
qa_compose exec -T backend python -m scripts.eval.run_eval --purge-corpus
qa_compose exec -T backend python -m scripts.eval.run_eval --seed-corpus
qa_compose exec -T backend python -m scripts.eval.run_eval --run --corpus-only \
  --results-dir /tmp/a5-v12-batch1
# 归档文件名 = run-<UTC 时间戳>.json（在该 --results-dir 下）；比较两份归档：
qa_compose exec -T backend python -m scripts.eval.run_eval \
  --compare <基线归档.json> <本次归档.json>
```

> `--purge-corpus` 只删除 `DOC-EVAL-*` 语料（DB 行 + 关联 + Milvus 向量），**不删 MinIO 源文件**；
> 若生产 `APP_ENV=production`，脚本默认拒绝执行，需 `--allow-prod`（本单默认**不带**该参数；
> 若生产上跑不动，改在恢复副本上做，并把结论标注为「恢复副本实测」）。
>
> ⚠️ `--compare` 取**两份归档 JSON 的路径**（不是 `--results-dir`）。跨环境对差前先核对两份归档里的
> `corpusOnly` 字段必须**同为 true**、`vectorCollection` 必须**同名**（v1/v2 归档不可比）、
> `gitDirty` 与 `gitSha` 是否可复现。

### 判据

- v2 逐项 **= 基线**：`0.9877 / 1.0 / 0.9839 / 1.0 / 1.0`（四个指标：MRR / 命中率 / 证据覆盖 / 延迟分档等，
  以 `compare` 实际输出为准）。任何一项下降都要**逐项解释**，不得整体带过。
- 与基线**逐项相等**才记 PASS；口径不同（未 purge / 未 `--corpus-only`）的结果**不算**证据。

---

## 4. 凭据轮换决策

见同目录 `credential-rotation-decision.md`（决策项，需负责人拍板；本单只出材料与判据）。

---

## 5. 灰度观测

见同目录 `gray-observation.md`（生产部署后的观测项与判读阈值）。

---

## 6. 汇总归档

本单四项的真实输出汇总到 `Harness/changes/2026-12-15-v12-batch1-prod-todo/summary.md`，
逐项写「命令 / 退出码 / 真实计数 / 结论（放行 / 不放行 / 待决）/ 证据路径」。
**没有真实输出的项一律记「未核对」**，不得写 0。
