# 生产待查表（V1.5.2 · INT-07 增量）—— **只读核对；不写 0，不代签**

> 沿用 `Harness/changes/2026-12-22-v15-int07/prod-pending.csv` 的 13 项；本表只记录
> V1.5.2 期间**状态变化**与新增项。**本包未连生产、未部署、未试删、未轮换任何密钥。**

| # | 条件 | 生产状态（V1.5.2） | 隔离/已知实测 | 依据 | 责任方 | 只读复跑 / 复验条件 |
|---|---|---|---|---|---|---|
| 1 | 启用调度身份 pending 数 | **UNKNOWN（未核对）** | 隔离副本 active pending=2（null_identity 1 + invalid_user 1）；releaseGate=BLOCK | `Harness/changes/2026-12-17-v14-d01/identity-inventory-summary.json` | 运维 + 仓库负责人 | 生产只读审计命令（同旧表）；生产只读连接 + 维护窗口 |
| 2 | 资产映射歧义清单（zero_match + multi_match） | **UNKNOWN（未核对）** | 隔离副本 ambiguity total=2 | `Harness/changes/2026-12-17-v14-d01/identity-inventory-summary.json` | 运维 + 业务责任人 | 生产只读 dry-run；生产只读连接 |
| 3 | 凭据轮换（provider 侧旧 key 吊销） | **待用户吊销（未完成）** | **SECRET_KEY 绝不轮换**；本包未轮换任何密钥 | `Harness/changes/2026-12-15-v12-batch1-prod-todo/credential-rotation-decision.md` | 用户 + 发布负责人 | provider 后台核销回执 |
| 4 | 灰度与多副本失效传播观测 | **UNKNOWN（未测）** | 单实例同进程 ≤5s；多副本/多容器未测 | 旧表 + `verification.md`（缓存撤权同版复跑） | 发布负责人 + 运维 | 预发多副本受控窗口采集 |
| 5 | 登录端点每 IP 限流退化为全局限流（FORWARDED_ALLOW_IPS 未配） | **UNKNOWN（未核对）** | 源码级已复现（D09 归属） | `Harness/changes/2026-12-17-v14-d09/` | 运维 + 发布负责人 | 预发发登录观察应用侧 client host；**只登记不改（D09 领域）** |
| 6 | **B6 文档删除授权面**（DELETE /documents/{id} 非 admin + 密级闸不生效） | **已修复并合入 main（#290 `c112e2b9`）；生产仍为旧代码 ⇒ 生产状态：待发布后复验（未核对，不得写已修复）** | 隔离库 B6 7 用例 + 真实 Bearer 矩阵通过；拒绝时原件/元数据/图/向量索引不变 | `Harness/changes/2026-12-22-v15-b6-delete-auth/verification.md`；本包 `artifacts/matrix-document.json`；`test_document_delete_v2_shadow.py` | 发布负责人（发版审批）+ 运维（只读复验） | 发布后在预发用**非 admin** 对**可丢弃低密级测试文档**发一次 DELETE 验证 403；**禁止试删生产正式文档** |
| 7 | CI 基线重算 | **PENDING（本包未合并 ⇒ 尚未影响主干基线）** | 本包新增 1 个 integration 文件 + 7 个新节点（3 条 J04 + 4 条矩阵） | `baseline.md` §5；`Harness/rules/测试规范.md` | B5（INT-08）/ 合并负责人 | 合并后按 `gen_baseline.py` **一次**重算（禁止分批） |
| 8 | Agent 运行历史重验（#269 组合版）生产复验 | **UNKNOWN（未核对）** | 隔离库同版复跑 `test_v15_int_07_run_visibility.py`（6 条）通过 | 旧表 + 本包 verification | 发布负责人（生产只读复跑） | 生产只读按 J01/J08 输入复跑历史读取 |
| 9 | Wiki 写面生产审计抽查 | **UNKNOWN（未核对）** | 隔离库现状：创建/更新无审计行、写面无角色门（D-05/D-06） | `test_v15_int_07_wiki_audit.py` | Wiki 治理线 + 发布负责人 | 只读抽查 `audit_log` / `learning_feedback` / `created_by_user_id` |
| 10 | 外部开放面（REST/MCP）生产拒绝路径 + 真实客户端委托 | **UNKNOWN（缺真实回执）** | 隔离库拒绝码契约 5 条通过；领域端口零调用；成功路径不可达 | `test_v15_int_07_int05_rejection.py` | INT-05 牵头 + INT-04 | 真实测试客户端 + 已发布应用 + 授权委托 + 预发；**禁止桩服务代签** |
| 11 | 真实多副本部署下的活跃任务租约 / 失主拒写 / 工具停用传播 | **UNKNOWN（未测）** | 隔离库同版复跑工具停用三层 + 编排/研究租约通过 | `test_v14_d08_tool_disable_matrix.py` 等；本包 verification | 发布负责人 + 运维 | 两个及以上后端副本共享 PG + 受控窗口 |
| 12 | 流式（SSE）单帧之后撤权边界 | **UNKNOWN（策略未核定 D-07）** | 分段屏障已验（`test_d05_03b`）；单帧之后无复查 | 本包 verification；`sensitive_gate.py:16-20` | 发布负责人 + 安全责任人 | 预发观察流式中途撤权；策略核定后补用例 |
| 13 | 存量无依赖历史口径裁决（消息侧 D-03 / Agent 运行侧 D-04） | **待裁决** | 隔离库现状已固化（unknown 标记；运行侧不隔离） | `test_p103_dependency_contract.py` / `test_v15_int_07_run_visibility.py` | 签署人 + 业务责任人 | 书面裁决后改写哨兵断言并复跑 |
| 14 | **新增**：文档 POST/PUT 相邻写面（任意登录 + 未过密级闸，D-B6-04） | **待裁定（未核对）** | 隔离库真实 Bearer 现状：只读 PUT 200（sentinel 用例） | `test_v15_int_07_permission_matrix.py`；`artifacts/matrix-document.json` | 业务责任人 + 发布负责人 | 策略批准后另立包收紧；生产核对只在预发用可丢弃文档 |
| 15 | **新增**：数据源维护 CRUD（任意登录用户，维护权限待产品裁定） | **待裁定（未核对）** | 隔离库真实 Bearer 现状：只读 create/update/delete 201/200/204（sentinel） | `test_v15_int_07_permission_matrix.py`；`artifacts/matrix-datasource.json` | 产品 + 业务责任人 | 裁定后另批改守卫；生产只读核对现有数据源清单与审计 |

**已核实不在待查清单（避免重复加守卫）**：
- `POST /api/v1/semantic/releases/{releaseId}/activate` —— 整组 `include_router(dependencies=[Depends(requireAdmin)])` 已保护
  （`main.py:969-984`；`test_semantic_release_route_auth.py` 9 路由全 requireAdmin）⇒ **生产同构，无缺口、未叠加新守卫**。
- 本体 joins/relations/restore/batch 8 条写面 admin-only —— #286 已合入 main（`9abb091b`），生产随该版本发布生效；
  隔离库行为矩阵（真实 Bearer）通过、生产只读复验仍属发版后事项（不写已核对）。
