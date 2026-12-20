# ONT-06 · 恢复记录（T08 / E09 可执行部分）

> 任务书要求：关闭新入口、恢复原应用与语义版本、回归原采购只读入口和生产应用；
> 业务、权限及技术负责人分别记录结论。**三方结论本包不得代签**。

## 1. 入口与版本现状（2026-12-20）

| 项 | 现状 | 处理 |
|---|---|---|
| P1-08 采购只读应用（新入口） | **未开工 / 未交付** | 无入口可关闭；正式 E09 演练**阻塞** |
| 既有采购只读入口 | `GET /api/v1/procurement/pending-delivery/{summary,lines,sites}` 始终注册（只读）；`/procurement/copilot/*` 受 `ENABLE_AGENT_ORCHESTRATION` 开关，关闭时整组 404（既有契约） | 回归见 `verification.md` |
| 语义版本 | 本包**未**发布/切换/回滚任何语义版本 | 既有回滚证据复用（`2026-12-17-v14-ont03`：副本式回滚产生新发布标识、历史行归档） |
| 数据/文档版本 | D1–D7 隔离测试夹具；脱敏 PDF/Excel 静态素材（v1/v2） | `thbi` schema 用过即删；素材为静态文件 |
| 生产应用 | **未部署、未触碰** | 未执行生产核验 ⇒ 生产结果 **unknown**（不宣称已验证「未变」；未改生产任何行） |
| 审计 | 测试库正常审计行由用例 TRUNCATE 重置；生产审计未触碰 | 无删除生产审计动作 |

## 2. 恢复动作（隔离环境复跑）

1. 清缓存：`clearPendingResultCache()` + `getDataPermissionService().clearCache()`
   （权限版本变更走 `bumpPolicyVersion`）；
2. 恢复夹具：删除 T04 补收演练插入行（用例已自动清理）；重跑
   `seedOnt06World` 可重建 `thbi` schema 与 D1–D7；
3. 关闭新入口演练：设 `ENABLE_AGENT_ORCHESTRATION=false` 时 copilot 路由 404
   （既有测试 `test_copilot_route_absent_when_orchestration_disabled` 复用）；
   pending-delivery 确定性端点保持可用；
4. 回归原只读入口：见 `verification.md` 起始回归 + 本包套件。

## 3. 异常分类（详见 `rollback.md` §3）

- 绑定/查询口径缺口（组织键/关闭/无日期/单位）→ 采购查询/绑定线；
- 缓存新鲜度缺口（同日补收）→ 采购查询/P1-08；
- 历史权限重验缺口（撤权旧答案）→ Copilot / D05-D06 历史可见性线；
- 外部前置未交付（P1-08 / P1-09 批准=0 / G1-G2）→ 对应责任包，复测节点见 `rollback.md`。

## 4. 三方结论（**待签署，不代签**）

| 角色 | 结论 | 签署 |
|---|---|---|
| 业务负责人 | 待填写（D1–D7 真值由业务确认；本包仅按任务书原文复算） | ☐ |
| 权限负责人 | 待填写（撤 B 后历史重验缺口须先修复才可启用） | ☐ |
| 技术负责人 | 待填写（P1-08/P1-09/G1-G2 前置未就绪；缺口未清零前不宣称可启用） | ☐ |
