# P0-06 收口：核心测试集合扩充建议 + Milvus flush 挂起定位（批次 2）

2026-12-16 ｜ 对应 `docs/1211/1214/QA_Development_Plan_V1.2.md` §3「P0-06 测试发布」行

## 1. 判据文件不动（先出建议，等 CODEOWNER 复核）

`.github/ci-core-test-set.json` 是**合并判据**（merge-gate 直接读它），
「改动 = 改判据，**必须 CODEOWNER 复核**」⇒ 本次**不改该文件**，只出建议：

### 1.1 建议补入的集成套件（批次 2 五个包新增，51 → 55）

| 套件 | 包 | 为什么算核心 |
|---|---|---|
| `app/tests/integration/test_p107_model_gateway.py` | P1-07 模型网关 | 含**受控数据 → 未授权外部模型**的拒绝矩阵（403）与能力契约（跨能力不降级）—— 属 ACL/验收类 |
| `app/tests/integration/test_ont_02_acceptance.py` | ONT-02 工作台 | 工作台验收（可见集合、冲突保留、旧入口回归） |
| `app/tests/integration/test_p0_03_acceptance.py` | P0-03 PDF 解析 | 解析验收（清晰扫描≥95%、页状态覆盖 100%、静默丢页 0） |
| `app/tests/integration/test_governance_write_route_auth.py` | ONT-02 治理写面 | **治理写面的路由鉴权守卫**（写面不得放宽） |

> 批次 2 其余新增套件都是 **unit**（`test_model_gateway_capability` / `test_object_workbench_service` /
> `test_excel_cell_semantics` / `test_document_region_*` / `test_pdf_region_*` / `test_knowledge_*`）
> ⇒ **已自动属核心**（核心集合 = backend unit 全部分片），无需登记。

### 1.2 影响与前置条件

- 核心集合 51 → **55** 个集成套件；这 4 个套件的任何失败都会**直接**判闸门红。
- 前置：建议先在 main 上观察这两轮 CI（批次 2 合并后）这 4 个套件**连续全绿**，
  再提交判据文件变更（由 CODEOWNER 复核后合入）。
- 变更判据文件本身会让 merge-gate 判 **exit 6（CI_SURFACE_CHANGED）** ⇒ 需一次人工裁决
  （与本 PR 的裁决同款流程）。

## 2. 「Milvus flush 挂起」的定位结论

**症状**：CI 的 backend integration 分片偶发
`Failed: Timeout (>600.0s) from pytest-timeout`，且失败点**随机落在不同用例**
（实测见过 `test_ontology_unified_id.py::testCreateMetric_neo4j_receives_unified_id`）。

**根因**：`docker/docker-compose.yml` 挂载的 `docker/milvus-user.yaml` 把 Milvus 的
**集合级 flush 配额**覆盖成出厂的 **0.1 qps**（= 每集合 10 秒才允许 1 次 flush）。
本地/CI 里向量写路径是「删 + 插」，插入后要等 flush 才可见 ⇒ 排队时间被配额放大；
一个分片里用例多、集合多 ⇒ 排队时间可以超过 **600 秒** ⇒ pytest-timeout 掐断。

**证据**：
- 失败是 **timeout**（不是断言失败）⇒ 断言本身没红，是等待被掐断；
- 同一套测试在**本地**跑通过（本地库集合少、flush 队列短）⇒ 环境相关；
- 仓内既有记录：「Milvus flush 配额 1117（0.1 qps）」、「CI 里表现为 integration
  shard 耗时 70+ 分钟、撞 job 超时被 cancel ⇒ 让 merge-gate 的基线失败集合不完整（门禁误报）」。

**处置**：
1. **不**把 flush 配额调大（生产用同一份配置 ⇒ 会放大真实写延迟）；
2. CI 侧把该失败登记进 `.github/ci-known-flaky-tests.json`（环境红豁免名单），
   **前提**是先拿到「同一 SHA 重跑即绿」的证据（单纯复跑 run 不改变已冻结的合并 commit，
   但**重跑 job** 可以）；
3. 根治方向：向量写路径改为「upsert + 显式 seal」而非依赖自动 flush 可见性
   （⇒ 属 P1-02/P0-02 的索引服务范围，见计划 §4）。

## 3. 「冻结新候选后同 SHA 三轮」的现状

- 已完成：**隔离库 0205 → 0216 连续升级 + 往返可逆 + 本次改动零新增漂移**
  （见 `Harness/changes/2026-12-16-ont02-class-card-view/summary.md` §4.1）。
- 未完成：同一 SHA 的**三轮**全量回归（每轮 ≈ 40–50 分钟 backend + 15 分钟 frontend）。
  做法：冻结候选 SHA ⇒ 对同一 SHA 连跑三轮 CI ⇒ 逐轮记录「核心集合红数 / 全量失败集合 /
  已知环境红命中」⇒ 与旧版三轮档案（PR #208）对照。
  ⚠️ 开工前先确认 CI 配额（三轮 × 9 job × 2 个 PR 会互相 cancel —— 仓内既有教训：
  「CI 推一轮别再动」「分片轮转会假造净新增」）。

## 4. 关联

- 计划：`docs/1211/1214/QA_Development_Plan_V1.2.md` §3（P0-06 行）
- 记忆：`qa-system-milvus-flush-quota`（0.1 qps）、`qa-system-p006-test-baseline`
- 变更：`2026-12-15-v12-batch1-handover/gate-adjudication.md`（同款闸门裁决留档）
