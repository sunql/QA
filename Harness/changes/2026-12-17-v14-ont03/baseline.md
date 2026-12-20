# ONT-03 · 基线与复用判断

- **日期**：2026-12-19
- **工作区**：`.worktrees/v14-ont03`（分支 `feat/v14-ont-03`）
- **任务书标注基线**：`9b375b1f`（C01 二次重算 CI 基线）
- **实际 HEAD（以此为准）**：`12077da8`（C03 合并 + 二次重算 CI 基线）
  ⇒ **任务书基线已过期**；`9b375b1f` 只作对照，本包所有取证均在 `12077da8` 之上。
- **本包提交**：`0b85a1d9` / `b6e5dfbd` / `eae53e91` + 归档提交

## 已合入 main 的上游（直接引用，未重造）

| 上游 | commit | 本包引用的东西 |
|---|---|---|
| D02 · 业务对象维护侧权限 | `ca419a56` | 写端点挂 admin 维护闸门；「整组需管理员」口径 |
| D09 · 启动校验与路由去重 | `85d10606` | `main.py` 装配段收敛 + AST 防回退守卫（本包**新增独立 router**，不改语义发布挂载段） |
| C02 · 文档清理四维对账 + 两种审核路径取证 | `e6aec41b` | 路径 A 审计零行 / 路径 B 全留痕 / MERGED 死状态占分母（**登记，不实现**） |
| B04 · 特征规则缓存三层修复 | `55a8f2db` | `registry_not_ready` 降级口径（**显式核**：发布检查路径**不消费**特征规则注册表） |
| A01 · 统一检索 | `c26978fa` | `DENIED ≡ EMPTY` / `INCOMPLETE` 口径（用于影响面的权限语义） |
| C03 · 研究任务租约与实例恢复 | `e7e1eeb0` | —— （HEAD 组成，无直接依赖） |

## 复用判断（哪些是「已有等价实现及有效证据」，直接引用）

| 组件 | 位置 | 复用结论 |
|---|---|---|
| 发布状态机 + 闸门 | `backend/app/services/semantic_release_service.py` | **复用**：草稿 / 校验 / 激活 / 归档 / 副本式回滚全部沿用；本包只**加**两道重验，不改既有迁移与判据 |
| 发布校验项落表 | `backend/app/services/semantic_release_check_service.py` | **复用**：覆盖写 + 先落证据再抛错 |
| 发布快照 Registry | `backend/app/services/semantic_registry_service.py` | **复用**：正式查询读 ACTIVE 快照（运行期真相） |
| 差异引擎 | `backend/app/services/semantic_diff_service.py` | **复用**：纯函数、稳定字段键、确定性排序、覆盖度披露 |
| 基线差异编排 | `backend/app/services/discovery_diff_service.py` | **复用**：基线 = 已发布 ACTIVE，候选 = 当前治理表 |
| 提案与四眼审核 | `backend/app/services/discovery_proposal_service.py` | **复用**：`base_release_id` 本来就在提案上（本包只是把它**随发布行落库**） |
| 对象工作台装配 / 写保护 | `backend/app/services/object_workbench_service.py` | **复用**：一跳关联、行锁、revision、共享类禁写 |
| 影响面**本地**维度 | `backend/app/services/ontology_impact_service.py`（本包新增） | **新写**：仓内**没有**影响面计算（`discovery_proposal_service.ProposalImpact` 只是「变更条数 / 风险级别」摘要，**不是**下游影响面） |
| 治理面板 | `backend/app/services/ontology_governance_service.py`（本包新增） | **新写**：仓内**没有**对象级待办聚合 / 版本差异视图 |

## 明确**未**复用的东西（避免误以为已覆盖）

- **C3 影响数据（P1-05）**：未交付 ⇒ 「催交清单 / 采购助手 / 文档」三个维度**未计算**。
- **G1 / G2 签署**：本包**未替代**任何签署，也未把模拟结果计入 G3。
- **第四批 P1-04 的实际交付**：未就绪 ⇒ T07 的 E02 / E09 / E10 联合回归**未执行**。
- **治理表字段级草稿**：本体表无草稿 / 生效版分离 ⇒ **仍未实现**（正面登记，见 `state-map.md` §直写污染）。
