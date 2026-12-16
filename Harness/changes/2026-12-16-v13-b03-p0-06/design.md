# B03 · P0-06 —— design.md（本包做法与取舍）

包号 **B03** ｜ 分支 `feat/v13-b03-p0-06` ｜ 基点 `origin/main` = `993e7718`

## 1. 本包要解决的三件事

| 项 | 命题 | 本包的做法 |
|---|---|---|
| B03.01 | 「CI 到底跑了什么」与「我们以为它跑了什么」是不是同一件事 | 把**期望作业/节点**（从 `ci.yml` + `ci-core-test-set.json` 解析 + pytest 实收）固化成 `baseline.csv`；再与**真实 run**（`49828383342`）逐项对照；核 #221 守望脚本的两条性质；输出增删与重命名 |
| B03.02 | 「挂死一个用例」会不会把整个分片的失败集合搞空 | 把「超时止于单用例、其余用例继续」从**叙述性证据**（`pyproject.toml` 注释）升级为**可执行证据**（子进程 pytest）；并修掉 `testSyncMissingEmbeddings` 里把「类」与「属性」混为一谈的断言 |
| B03.03 | 「迁移成功」是不是等于「数据恢复成功」 | 真实 pg_dump → 重建库 → psql 恢复 ⇒ 逐项对账（迁移头 / 计数 / **归属** / **证据** / **指针** / **向量可检索性**），并用**四条负例**证明对账不是恒绿 |

## 2. 关键取舍

### 2.1 「基线」只记**期望**，不记「绿」

`baseline.csv` 的 `baseline_status` 一律 `static`。
理由：真实红绿来自**远程 CI run**；在 B03.04 跑出三轮之前，任何「绿」的写法都是**冒充实测**。
⇒ 真实结论一律进 `runs.csv`（带命令、退出码、证据路径）。

### 2.2 两个基线口径**不混用**

2026-12-14 的 `baseline.csv` 取自 `898105f4`（`feat/p006-test-baseline`，含 #193/#194），
而 #602 被裁决 run 的 head 是 `d4dfb459`（#191 的 squash merge）。
`git merge-base --is-ancestor 898105f4 d4dfb459` ⇒ **false**（不同线）。
⇒ `gate-diff.md` 给出**两个口径**：相对旧 CSV、相对 `d4dfb459`。混用会得出假的「净增删」。

### 2.3 断言按 **(type, ontology_id)** 复合键，不按裸 id

`ontology_class.id` 与 `ontology_property.id` 是**两张表各自的 autoincrement 序列**
⇒ 数值**可以重叠**。Milvus 侧靠行内 `type` 字段区分，服务实现也用复合键做锁内重判
（`ontology_service.py:2225-2227`）⇒ **产品是对的，断言是错的**。
⇒ 本包**不改产品语义**，只把断言改成复合键，并**新增**一个显式同号场景把这条性质钉住。

### 2.4 `syncedCount` 与 `missingCount` 口径不同 —— 记录，不改契约

服务实现：`missingCount`/`failedCount` **只算类**（:2286/:2288），`syncedCount` = **类+属性+指标**（:2287）。
这是**既有契约**（`EmbeddingSyncMissingResult` 响应模型），改动会波及消费方 ⇒ 本包**只把口径写清**，
断言写成「类同步数 = `syncedCount` − 属性 − 指标」的形式 ⇒ 口径将来变了也会假红，而不是假绿。

### 2.5 向量可检索性**必须**在恢复库这一侧读指针

向量在 Milvus、**不在 pg_dump 范围内** ⇒ 恢复 PG 本身不改变向量。
真正要验的是：**恢复库里的发布指针（`published_index_run_id`）还指向活的向量**。
⇒ 从**恢复库**读已发布文档 → 用**真实读路径** `searchDocumentChunks` 检索 → 命中数 > 0 且与 `written_count` 对齐。
（负例 `NC-4`：把向量删掉 ⇒ 该判据判红 ⇒ 证明它不是恒绿。）

### 2.6 负例注入是「对账脚本」的必备配套

一份「跑完是绿」的脚本不构成证据 ⇒ 用 `SKIP_RESTORE=1` 在**故意制造差异**的恢复库上重跑，
要求每条判据都**真的判红**。四条负例分别覆盖：归属、证据、发布指针、向量。

### 2.7 守望脚本：**一次调用必须产出三轮**

原脚本循环 `for round in 2 3` ⇒ 只触发一次复跑 ⇒ 最多拿到 attempt 1/2 ⇒ **凑不出三轮**
（#221 的归档能列三轮，是人工另外补触发过 attempt 3）。
⇒ 改为三轮循环（`ROUNDS`，默认 3）；记录文件按 **attempt** 命名（`attempt{N}.json`），
并保留 `round{N}.*` 兼容名。**理由**：文件名带 attempt ⇒ 「轮次有实际 attempt 递增」这件事**肉眼可查**。

### 2.8 本包**零门禁改动**

`.github/ci-core-test-set.json` / `ci.yml` / `ci-known-flaky-tests.json` **一律不动**
⇒ 无「门禁变更需独立提审」事项；核心集合的新增（41→51）是他线 2026-12-15 的更新。

## 3. 隔离设计

| 资源 | 本包用 | 禁碰 |
|---|---|---|
| PostgreSQL | `qa_metadata_test_v13b03`（源）/ `qa_metadata_test_v13b03_restore`（恢复） | `qa_metadata`、其他线的 `qa_metadata_test_*` |
| Neo4j | `bolt://localhost:7688` | 7687（本机生产实例） |
| Milvus | 库 `qa_v13b03` | `default` 库的集合；其他线的 `qa_*` 库 |
| MinIO | `localhost:9000`（`qa-objects`） | 生产 `qa-objects` 桶前缀 |
| 业务源 / 生产 | **只读** | 部署生产、外发业务内容、代签验收 |
| pytest | 串行（`/tmp/qa_pytest_lock.py`） | 无锁直跑 |

种子脚本自带 fail-fast：库名不以 `qa_metadata_test` 开头、或主机不是回环 ⇒ **直接退出**。

## 4. 交付物清单

| 文件 | 内容 |
|---|---|
| `baseline.md` / `baseline.csv` | 基线口径 + 逐作业/逐节点期望清单（1277 行） |
| `gate-diff.md` | 实际 CI vs 测试节点比对、增删与重命名、#221 守望脚本核验 |
| `restore-check.csv` | 备份恢复对账明细（57 项，全 PASS） |
| `runs.csv` | 本轮全部实测运行台账（命令 / 退出码 / 证据 / SHA） |
| `verification.md` | 验收矩阵 C01–C05 / X01–X02 / V13-01–02 + **B03.04/05 命令与判定口径（待跑）** |
| `tasks.md` | 逐项登记（已有证据 / 仅补测 / 需修改 / 外部待验） |
| `design.md` / `rollback.md` / `summary.md` | 本文件 / 回退演练 / 汇总 |
| `tools/gen_baseline.py` | 基线生成器（可复跑） |
| `tools/seed_restore_fixture.py` | 恢复演练夹具播种（12 表 + 2 chunk） |
| `tools/restore_negative_controls.sh` | 四条负例注入（NC-1..NC-4） |
| `evidence/*` | 原始日志 / JSON / CSV（CI 作业、闸门摘要、核心检查、pytest、恢复、负例、alembic 漂移） |
