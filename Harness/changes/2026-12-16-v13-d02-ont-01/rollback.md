# D02 · ONT-01 业务对象目录授权 —— rollback

## 1. 回退口径（硬约束）

- **禁止恢复未过滤列表**：不得把 `business_object_scope` 接线或 `getBusinessObject` 的范围校验回退成「仅登录依赖」；删除范围过滤会直接重新暴露受限对象名称/计数/元数据。
- **回退顺序**：只停用/回退受影响**前端入口改动**或**新增行为门禁**，保留服务端范围校验；若业务对象目录整体入口需要关闭，则同时停用目录页面入口并保留 `GET /business-objects` + `/{code}` 服务端过滤（旧调用方仍拿到已过滤结果）。
- **无数据/DDL 回退**：本包无迁移、无新表、无数据写入；回退代码即可，不需数据清理。
- **缓存**：服务端无新增缓存；响应 `Cache-Control: no-store` 保留（回退前端也不应移除该头）。

## 2. 回退演练（测试环境实测）

演练时间：2026-12-17；SHA `a55ebcd8`；日志 `evidence/rollback-drill.log`。

### 2.1 步骤

1. 备份当前前端改动文件（`frontend/src/pages/BusinessObjectPage.tsx`、`frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx`）。
2. 将这两个前端文件临时回退到基线 `8234970b`（旧前端入口：无身份重拉/超时不隐藏假零/无详情门禁），**后端 `business_object_scope` 与 API 范围校验保持当前版本**。
3. 跑后端 D02 验收子集：确认服务端范围过滤仍生效，不存在未过滤回归。
4. 跑旧前端基线 `src/tests/BusinessObjectPage.test.tsx`：确认旧入口在已过滤 API 上仍可用。
5. 恢复前端文件并 `git reset` 清理暂存；确认工作区仅剩归档目录未跟踪、`HEAD` 仍为 `a55ebcd8`。

### 2.2 实测结果

| 检查 | 结果 | 退出码 |
|---|---|---|
| 后端 D02 范围用例（旧前端 + 当前后端） | **9 passed, 3 deselected**（完整三组 6/2/0、403 无元数据、撤权、fail-closed 均绿） | 0 |
| 旧前端入口基线 `BusinessObjectPage.test.tsx` | **18 passed** | 0 |
| 恢复后工作区状态 | 干净（仅归档目录未跟踪；`restored_sha: a55ebcd8`） | 0 |

### 2.3 结论

- 回退前端后旧入口仍可用，且服务端授权过滤没有被绕过；已演练通过。
- 注意：回退前端会失去 D02 的体验层保护（X02 身份重拉、C08 假零隐藏、C05 返回焦点/滚动、V13-01 详情页面门禁），但**不会放宽服务端数据可见范围**（6/2/0 与 403 仍由后端保证）。

## 3. 生产预案（未执行，待批准）

1. 若新前端触发不可恢复交互问题：
   - 发布负责人按版本回滚前端镜像到上一稳定标签；
   - **不得**回滚后端范围校验代码；若必须整体回滚，须先停用目录入口并评估越权风险，经 G1/安全负责人书面批准；
   - 回滚后复测：`GET /api/v1/business-objects` 用 admin/two/no-rights 账号分别得到 6/2/0，two 账号直达 SUPPLIER 仍 403。
2. 若仅需关闭目录入口：停用菜单/路由（保留 `GET /business-objects` 服务端过滤），原对象维护入口仍按服务端权限运行。
3. 遗留风险：工作台 API `/object-workbench/{code}` 读侧归属 D03（见 `design.md` §4）；回退 D02 不应改该包行为。
