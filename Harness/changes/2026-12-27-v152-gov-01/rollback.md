# B4 · GOV-01（V1.5.2）· Rollback / 移交

## 1. 本包没有变更数据库 / 开关

| 项 | 状态 |
|---|---|
| 迁移 | **未新增 / 未修改**（head 仍 `0233`）⇒ 无 downgrade 风险 |
| 表 / 列 / 索引 / 唯一约束 | **无变化**（复用 `gov_quality_*` 与 `ops_feedback_case` 既有表） |
| 功能开关 | **未新增**（仍 `ENABLE_GOV_QUALITY_SCAN` 默认关 · `ENABLE_OPS_METRICS` 默认关） |
| 业务数据 | **零改写**（扫描只写 `gov_quality_*`；本包新增逻辑只读） |
| 生产部署 | **未部署**（本包不触碰生产） |
| G1–G5 | **不代签** |

⇒ 回退门槛：仅代码层回退；参数与字段均为**追加**，旧消费方可忽略。

## 2. 代码层回退（按提交）

| 提交 | 内容 | 回退影响 |
|---|---|---|
| `7aaf5be5` | `feat(gov01): …`（`linkage.py` / `context.py` / DTO / API / `trace.py` / `scanner.py` / 前端详情抽屉 / 测试） | `git revert 7aaf5be5`（或 `git revert e3729816..HEAD`）⇒ 回到 GOV-01 V1.5.1 原行为 |

- 回退后：质量面板恢复为「列表 + 既有操作」；`trace.py` 的 `linkedIssues` 恢复原 6 字段；
  前端不再读回链 query 参数（无害）；`recheckIssue` 在 `RESOLVED` 仍命中时保持旧行为（停在 RESOLVED）。
- 前端可**单独回退**：还原 `GovernanceQualityPanel.tsx` / `governanceQualityIssueDetail.tsx` / `types` / `i18n` 即可（后端为纯追加字段，旧前端照常工作）。
- `trace.py` 可**单独回退**：恢复原 `_linkedIssues`；不影响 GOV-01 质量页。但回退后同对象异版本会被一锅端 ⇒ **不建议**在 D3 前端消费 `backLink` 之前回退。

## 3. 隔离回退验证（不碰生产）

| 检查 | 方法 | 期望 |
|---|---|---|
| 暂停新增扫描、保留历史 | `ENABLE_GOV_QUALITY_SCAN=false` → `POST /api/v1/governance/quality/scan` | **404**；`GET /issues` / `/summary` / `/trend` / `/rules` 仍 200 且历史条数 / `firstBatchNo` 不变（既有 `test_c08_扫描开关关闭时暂停新增扫描且历史保留`） |
| 不批量改业务数据 | 扫描后核对本体类字段 | 业务表零改写（既有 `test_c08_不批量改业务数据且保留历史与原报告`） |
| 回链参数/详情 | 回退后旧前端 / 旧调用 | 只读既有端点仍返回旧字段；新字段缺失不报错（前端可选链已兼容） |
| 复检状态 | 回退后 `RESOLVED` 仍命中 | 恢复旧行为（停在 RESOLVED）——仅回退版本如此，非目标态 |
| 移权 / 越权 | 任意回退版本 | 仍必须：不可见 404、计数不泄露、写端点 requireAdmin；**若出现越权立即停用相关路径** |

复跑命令见 `verification.md` §1（专用库 `qa_metadata_test_v152_b4`，PG 5434）。

## 4. 立即停止条件与处置

| 触发 | 立即动作 | 保留证据 |
|---|---|---|
| 发现越权（非 admin 可写 / 非可见问题泄露标题、数量、版本、链接或反馈案件） | 停止受影响读/写路径（必要时 `git revert 7aaf5be5` 或摘路由）；**不回滚撤权** | 保存请求、响应、账号别名、时间与 `verification.md` 对照 |
| 发现业务数据被改写 | 停止扫描（`ENABLE_GOV_QUALITY_SCAN=false`），保留台账与批次 | 审计流水 + 业务表前后对照 |
| 回链误导（把「可能相关」当已确认整改关联 / 同对象异版本误挂） | 停用 `backLink` 消费（D3 反馈页可先回退链接按钮） | 保存 trace 响应与 `linkedIssues` 的 `relation/versionMatch` |

## 5. 移交清单

| 接收方 | 交付 / 事项 |
|---|---|
| **D3** | `navigation.backLink`（`gov01-quality-link/v1`）+ `linkedIssues[].relation/versionMatch/matchedBy`；D3 改反馈页读取 `backLink.path`；回执待回 |
| **D4** | 监控未知 / 快照过期已引用其 `probe-state.csv` 与用例；外部告警 / 恢复窗口待验（不混入通过数） |
| **A5** | 复检证据字段 `lastRecheck`、`closeEvidence`、复发历史事件可用于回填复测结论；需 A5 返回原题与复测运行差异 |
| **治理负责人 / 业务** | 真实角色分配、审批发布、真实样本走查与签认 |
| **B5** | 测试节点：integration +5（既有文件）、frontend +6（既有文件）、unit +0；**无新增测试文件、未改 `baseline.csv`**；新增 3 个源文件（非测试） |
| **D1/D2** | J07 无主内容 / J08 依赖未知待裁定；当前保守隔离（无归属仅 admin 可见，不再自动认领） |
