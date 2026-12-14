# P0-02 任务清单

基线 `a2b13766`；状态机盘点见 `state-map.md`。

| T | 状态 | 依据 / 缺口 | 变更文件 | 关联用例 | 证据 |
|---|---|---|---|---|---|
| T01 盘点真实状态机 | **DONE** | 18 条不变式/缺口（state-map §11） | —（只读） | — | `state-map.md`（本目录） |
| T02 构建基线 | **DONE** | 「两版本 + 同版本两次索引 + 唯一标记」可重放夹具 + 指针/可见集合/运行状态读数 | `app/tests/integration/_p002_support.py`（非测试文件，不进分片） | C01/C02 | `verification.md` §1 |
| T03 隔离候选 | **DONE（判定层）** | 终态写入改 CAS（`_completeIndexRun` 只从 PENDING/WRITING 推进；`markIndexRunFailed` 不覆盖 VERIFIED/RETIRED）；`run_no` 撞车重取号重试（上限 3） | `document_index_service.py` | 3 条终态纪律用例 | `verification.md` §2 |
| T04 核验真正可查 | **DONE（片段集合维度）** | 对账增「预期 chunk_id 集合逐条比对」（集合由 run 行推导：version_id + run_no + expected_count）；数量相同但集合不符 ⇒ 禁止发布（新错误码）；查询 limit 提到 expected+1 使多余片段可见；flush 超时按**状态未知**处理（复查 → 补写 → 再复查） | `document_index_publish_service.py`、`document_index_service.py`、`milvus_timeouts.py` | C03×3 + C04×2 | `verification.md` §2 |
| T05 原子发布 | 部分 | 指针 CAS 已有（含版本守卫 + 单调前进）；**待办**：退役指针竞态（§11-9，退役批次与指针切换的读-改-写窗口）与两指针顺序契约显式化（§11-1） | `document_index_publish_service.py` | C02 已覆盖 | `state-map.md` §11 |
| T06 治理读路径 | **部分（停用已收口）** | ✅ **停用/归档/关闭 AI 上下文不再可检索**：RAG v1/v2 命中后按 `document_catalog.status` + `ai_context_enabled` 复核（`rag_service._filterHitsByCatalogVisibility`）；**待办**：同步路径绕过生效闸门（§11-11） | `rag_service.py` | 新增 1 条（RED-before 已验） | `verification.md` §2 |
| T07 验证恢复 | **部分** | ✅ 终态 CAS；✅ flush 超时恢复（查 → 补 flush → 再查）；✅ **reconcile 查询异常也退避重试**（此前只计数不齐重试 ⇒ 一次抖动就把批次钉死）；**待办**：无后台重发（§11-4） | 发布链 + 运维 CLI | C04 + 新增 1 条（RED-before 已验） | `verification.md` §2 |
| T08 演练交接 | 部分 | 回退目标校验（RETIRED/PENDING/非 VERIFIED 拒绝）已实测；**待办**：回退只动 v2 指针的版本指针契约（§11-10）+ release-fixture.json | `document_index_publish_service.py` / rollback 文档 | C07 待补 | `state-map.md` §11 |

## 建议顺序（与风险对齐）

1. **T02 夹具**（只读夹具先钉现状）；
2. **T03 CAS + T04 可检索核验**（数据正确性核心：ID 不符不得切换）；
3. **T05 退役竞态 + T07 故障注入**；
4. **T06 停用可见性**（与 P0-09 T02 的「当前授权」衔接）；
5. **T08 回退契约与演练**。

## 残余登记（不在本包放行范围）

- 生产 Miner/Worker 多副本、真实对象存储与 Milvus 配额：本地演练 + 生产另核。
- 旧库脱敏副本迁移演练：需运维提供副本（当前只有空库与测试库证据）。
