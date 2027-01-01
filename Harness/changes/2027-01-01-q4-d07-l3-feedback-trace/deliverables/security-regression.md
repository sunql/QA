# Q4-D07 · 安全回归（J07/J08 保守隔离）

- 跨部门（org B）：可见 2 条（仅本部门）；跨部门详情 404 无标题/版本/对象键/回链；trace/replay 403；导出不含他人执行。
- 撤权账号（真实 Bearer 会话吊销）：撤权前 200 → 撤权后 issues/summary/detail/export/trace/replay/深链 **全部 401**，响应无标题/版本/对象键/回链。
- 无主历史（owner=NULL，issue #444）：仅 admin 可见；user-a/user-b/user-none 列表空集 + 详情 404；不自动认领、不自动派单；非 admin 认领 403。
- 未知依赖：ops-health `unknown` 探针不显示 normal；质量扫描 `ERROR` 类别不关单、不记零。
- J07/J08：仓库无新裁定/签认 ⇒ **待验（保守隔离）**，不认定已解决、不代签。
- 组件级：`logs/vitest_feedback_quality.log`（57 passed，含撤权 403 清理与导出取件 403）。
