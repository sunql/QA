# P0-02 任务清单

基线 `a2b13766`；状态机盘点见 `state-map.md`。

| T | 状态 | 依据 / 缺口 | 变更文件 | 关联用例 | 证据 |
|---|---|---|---|---|---|
| T01 盘点真实状态机 | **DONE** | 18 条不变式/缺口（state-map §11） | —（只读） | — | `state-map.md`（本目录） |
| T02 构建基线 | 进行中 | 已有 4 套基线 23 passed；缺「两版本 + 同版本两次索引」的可重放夹具与唯一内容标记 | `app/tests/integration/test_p0_02_acceptance.py`（拟） | C01 基线 | `baseline.md` |
| T03 隔离候选 | 待做 | **缺 CAS**：`_completeIndexRun`/`markIndexRunFailed` 无条件覆盖终态（state-map §11-7）；`run_no` 读后插（§11-8） | `document_index_service.py` | C02/C03 | — |
| T04 核验真正可查 | 待做 | 对账只验 **条数 + 首条字段**，未验**预期片段 ID / 维度 / 首中尾唯一标记**（C03 要求「数量相同但 ID 不符禁止切换」） | `document_index_publish_service.py` + index_run 增列（拟 0209） | C03/C04 | — |
| T05 原子发布 | 待做 | 指针 CAS 已有；缺退役指针竞态（§11-9）与两指针顺序契约显式化（§11-1） | `document_index_publish_service.py` | C02/C05 | — |
| T06 治理读路径 | 待做 | v2 检索已 fail-closed；**停用/归档不收回可见性**（§11-13），同步路径绕过生效闸门（§11-11） | `document_service.py` / `rag_service.py` / 检索过滤 | C06 | — |
| T07 验证恢复 | 待做 | 无后台重发；reconcile 查询异常不重试（§11-4/6）；index 终态无 CAS（§11-7） | 发布链 + 运维 CLI | C05 | — |
| T08 演练交接 | 待做 | 回退只动 v2 指针（§11-10），需明确版本指针契约并演练 | `document_index_publish_service.py` / rollback 文档 | C07 | — |

## 建议顺序（与风险对齐）

1. **T02 夹具**（只读夹具先钉现状）；
2. **T03 CAS + T04 可检索核验**（数据正确性核心：ID 不符不得切换）；
3. **T05 退役竞态 + T07 故障注入**；
4. **T06 停用可见性**（与 P0-09 T02 的「当前授权」衔接）；
5. **T08 回退契约与演练**。

## 残余登记（不在本包放行范围）

- 生产 Miner/Worker 多副本、真实对象存储与 Milvus 配额：本地演练 + 生产另核。
- 旧库脱敏副本迁移演练：需运维提供副本（当前只有空库与测试库证据）。
