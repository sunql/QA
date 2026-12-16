# B01 · P0-02 真实向量发布与恢复 — V1.3 归档汇总

## 工作包信息

```
工作包  B01 · P0-02 真实向量发布与恢复（QA-Harness V1.3 · B_Excel与索引发布）
基线    main 12699c55（origin/main，含 PR #215/#216/#217/#218/#220/#221）
分支    feat/v13-b01-p0-02（未 push；合并由负责人做）
代码提交 2898c57c（test(p0-02): B01 · P0-02 真实向量发布与恢复取证）
        + fae8fb1c（test(p0-02): 证据 CSV 改 LF 行尾，lineterminator="\n"）
结论    真实 Milvus v2 集合上的发布/恢复取证完成（B01.01–B01.05 全绿，
        22 条新增用例）；生产代码零改动（未确认缺陷）；V1.2 批次登记的
        「真实向量未证」阻塞项解除（本地隔离库口径）
```

## 实际改动文件（仅测试件，生产代码零 diff）

| 文件 | 改动 |
|---|---|
| `backend/app/tests/integration/_p002_v13_support.py`（新） | 真实集合夹具：确定性合成向量（哈希向量器，1024 维）、`resetRealV2Collection`（每例 drop+重建，过 `guardIsolatedDatabase`）、`realV2Rows` / `realV2Search` / `purgeRealV2ByDocument`、PG 落行件（catalog·version·parse_run·index_run）、生产同形 v2 记录构造（15 字段）、`writeEvidenceCsv`（证据落盘） |
| `backend/app/tests/integration/test_p0_02_v13_real_milvus.py`（新，13 条） | B01.01（两版同名文件发布取证 + 两版共存）/ B01.02（错文档·错版本·缺归属·重复块·多出一行 + 并发争用 + 旧运行迟到 + 半写中断）/ B01.03（四态经原读取路径 + 旧版高相似不覆盖有效版 + 失权禁用不交付） |
| `backend/app/tests/integration/test_p0_02_v13_recovery.py`（新，9 条） | B01.04（flush 超时已落库 / flush 超时未落库 / 对账有界重试 / 进程重启重放 / 乱序重发 / 模型与维度变化隔离）/ B01.05（反向切回旧指针 + 真实业务查询 / 非法回退目标拒绝 / 重放幂等 / 隔离集合清理记录） |

无迁移、无接口契约变化、无生产配置变化、无生产代码改动。

## 未重写的现有能力（复用）

发布编排（对账三关 → VERIFIED → 指针 CAS → 保留窗口清理）、指针单调前进 +
版本守卫、回退目标状态校验（RETIRED / PENDING / 非 VERIFIED 拒绝）、flush 超时
恢复（查 → 补 flush → 再查）、v2 影子写（确定性 `vector_id`）、悬挂清扫
（`sweepStaleIndexRuns`，既有接线）、检索侧三层 fail-closed（批次指针 / 目录
可见性 / embedding 身份）、真实集合读写检索（`milvus_document_search`）。

## 测试结果

| 集合 | 结果 | 退出码 |
|---|---|---|
| 既有 `test_p0_02_acceptance.py` + `test_p0_02_batch1_recheck.py`（16 条） | 16 passed（基线与全量均绿；V1.2 的「本地不稳定项」本环境未复现） | 0 |
| 本批新增 `test_p0_02_v13_real_milvus.py`（13 条） | 13 passed | 0 |
| 本批新增 `test_p0_02_v13_recovery.py`（9 条） | 9 passed | 0 |
| 全量合跑（CSV LF 修复后最终复跑） | 38 passed in 277.22s | 0 |
| `ruff check`（三个新文件） | All checks passed! | 0 |

## 专项交付物（B01 → B02 / C01 / A01 / B03）

| 文件 | 内容 |
|---|---|
| `release-fixture.json` | 四态夹具（有效 / 候选 / 退役 / 不可恢复）+ 不变量 + 真实集合验证节点 + handoff 段（版本状态 + 索引标识 + 夹具配方） |
| `topk.csv` | 实测读数：请求 topK 10 / 实际命中 6 / rank / chunk_id / index_run_id / version_id / document_id / distance / PG 指针 / 是否交付 / 模型 / 维度 |
| `recovery.md` | 恢复路径实测表（12 行）+ 回退演练 + 隔离集合清理记录 + 未执行项 |
| `collection-cleanup.csv` | 隔离集合清理记录：库 `qa_v13b01` / 集合 `document_embeddings_v2` / 清理前 3 行 → 清理后 0 行 / 闸门 |

## 交接给 B02 / C01 的版本状态与索引标识（B01 的交接物）

| 维度 | 口径 |
|---|---|
| 版本状态 | 表 `document_version`；状态取值 `PENDING` / `PUBLISHED` / `SUPERSEDED`；版本指针列 `document_catalog.published_version_id`；指针 CAS 的版本守卫取 `MAX(document_version.id)` ⇒ 候选批次必须挂在最新版本上（否则被版本守卫拦下，不是被对账拦下）；PENDING 版本的批次不可作为回退目标（`rollbackToVerifiedRun` 显式拒绝） |
| 索引标识 | 表 `document_index_run`；状态取值 `PENDING` / `WRITING` / `WRITTEN` / `VERIFIED` / `RETIRED` / `FAILED`；`run_no` 版本内唯一（撞车重取号，不丢整批）；chunk_id 口径 `v{version_id}r{run_no}s{seq:04d}`（seq 从 1 起）；vector_id 口径 `i{index_run_id}s{seq:04d}`（显式主键 ⇒ 按 run 幂等重写）；embedding 身份 `embedding_model` + `embedding_dimension`（迁移 0214，记实际 provider 模型名；与当前生效身份不符 ⇒ 检索侧隔离该批次）；发布指针 `document_catalog.published_index_run_id`（单调前进；回退用独立 CAS 允许反向）；集合 `document_embeddings_v2`（生产检索开关 `DOCUMENT_VECTOR_COLLECTION` 默认 v1，v2 切换 = 门控 Phase 5 未切） |

完整配方见 `release-fixture.json` 的 handoff 段（5 步可复跑）。

## 未解除阻塞 / 待决

1. 真实语义模型（bge-m3）下的召回质量未证：本地 embedding 服务（ollama `:11434`）未运行 ⇒ 用确定性合成向量 ⇒ 本包证的是机械口径（行数 / 归属 / 指针 / topK / 过滤 / 幂等 / 清理），不证语义召回质量 ⇒ 外部待验（复跑条件见 `verification.md` §6）。
2. 生产 Milvus（`default` 库）上的取证未做：`guardIsolatedDatabase` 物理禁止在默认库做破坏性清理；生产灰度未授权 ⇒ 属门控 Phase 5。
3. 旧库迁移演练（0205 → 实际头）属 B03（P0-06）范围，本包无迁移。
4. CI 全量门禁 / 覆盖率：本包未 push ⇒ 合并后由 CI 跑（新增两个 integration 文件会改变分片归属）。
5. PR #222（P1-01 切片三）在审：与本包范围无交集（执行号贯通）⇒ 未移植其代码；本包基线已 fast-forward 到 origin/main `12699c55`。
6. V1.2 批次的「真实向量未证」：本包已在本地隔离库口径下解除；生产库口径仍挂（见 #2）。

## 判定

| 问 | 判定 | 依据 |
|---|---|---|
| 能否交接 | 能 | 三个专项文件 + 六份归档齐备；B02/C01 需要的版本状态 + 索引标识已写进 `release-fixture.json` handoff 段与本文件；复跑命令可复制 |
| 能否验收 | 能（限本包范围） | B01.01–B01.05 逐项有真实集合上的实测读数与可复跑节点；38 passed / exit 0；但语义召回质量（外部待验）与生产库口径未覆盖 ⇒ 验收结论限本包范围（真实集合机械口径），不构成生产放行依据 |
| 是否可启用 | 不可 | ① 生产检索开关 `DOCUMENT_VECTOR_COLLECTION` 仍为默认 v1（v2 切换 = 门控 Phase 5，未获发布授权）；② 本包零生产改动 ⇒ 无需切换即无启用面；③ 生产库口径未取证 + 语义召回质量未证 ⇒ 不得据此做生产放行结论（总控 §5） |
