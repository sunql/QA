# D02 · ONT-01 业务对象目录授权 —— tasks

| 任务 | 状态 | 分类 | 证据 / 说明 |
|---|---|---|---|
| **D02.01** 沿 list、search、count、summary、详情直达追踪用户与资产 | ✅ 完成 | 需修改 | 基线追踪记录见 `baseline.md` §2/§4；后端过滤在响应前，前端搜索/计数/分页/卡片基于已过滤列表；`test_d02_list_scope_filtered_before_pagination`（授权 11/总数 16：返回严格为授权 code）；`ont_01.test.tsx` C02/C07/V13-01 |
| **D02.02** 后端在统计、搜索、排序、分页前应用可见 code 集；主附域去重；空交集返回空；未绑对象按维护策略 | ✅ 完成 | 需修改（复用 `deriveObjectScope`） | `backend/app/services/business_object_scope.py` + `business_object.py` list 接线；`listObjectReads` 增可选 `rows` 早过滤；`test_d02_list_matches_d01_directory_handoff_three_groups`、`test_d02_list_scope_filtered_before_pagination`、`test_d02_maintenance_only_unbound_object`；SUPPLIER 跨两域单 code 出现一次 |
| **D02.03** 直达详情/字段/摘要/关联导航同范围；缓存按身份/权限版本隔离；权限失败不回退全量；摘要超时可保留已授权基础项 | ✅ 完成（边界见下） | 需修改 | 后端 `getBusinessObject` 403 无受限元数据 + `Cache-Control: no-store` + 单请求实时解析（不缓存）；前端身份 effect + 迟到响应丢弃；`total` 错误/加载不渲染；详情路由 `getBusinessObject` 门禁。用例：`test_d02_unauthorized_direct_access_denied_without_metadata`、`test_d02_permission_resolution_failure_fails_closed`、`test_d02_revocation_takes_effect_immediately`、`ont_01.test.tsx` V13-01 越权直达页面 / X02 / C08。**工作台后端读模型属 D03 边界，未改（见 design §4）** |
| **D02.04** 复跑 C02/C04/C08、快速切换身份、深链返回与搜索计数；列表与卡片并集比较 | ✅ 完成 | 仅补测（+最小修 C05/C08） | `ont_01.test.tsx`：C02（授权 2 + 搜索/卡片无供应商）、C05（第 2 页→详情→返回：过滤/页码/焦点/滚动）、C08（超时不显示假零、重试不重建整页依赖）、X02/C06（切身份迟到旧响应不覆盖）、C07（10/30 对象摘要 HTTP 恒定 1 次）、V13-01（6/2/0 列表/卡片/计数一致）；后端 T05 10/30 SQL 恒定 3 条（附域 1 条） |

## 复用 D01 夹具

- `d01-scope-proof.json`：`directoryHandoff.stableKeys` + `expectationGroups`（full 6 / two 2 / none 0）由 `test_d02_emit_directory_matrix_and_role_responses` 直读校验；`d01-asset-check.csv` / `d01-identity-audit.csv` 作为交接上下文归档（见 `baseline.md` §2）。

## 外部待验 / 未执行

| 编号 | 事项 | 原因 | 复跑条件 / 命令 |
|---|---|---|---|
| N-1 | 生产/同构 `AUTH_MODE=real` 未登录与伪冒身份 | 本地为 stub 模式；已补「伪冒 admin 头查无 DB 账号 ⇒ 空范围」用例，但真实 JWT 链未在生产同构环境跑 | 生产同构环境无 Authorization 请求 `GET /api/v1/business-objects` ⇒ 期望 401/403；带过期/吊销 token ⇒ 401 |
| N-2 | 真实浏览器 + 真实后端端到端联验（不经浏览器层 mock） | 前端截图 e2e 使用自包含路由 mock（与 D03 同模式）；统一环境需发布/测试协同起栈 | 起 Vite + 后端（指 `qa_metadata_test_v13d02`）后用 `npx playwright test e2e/v13-d02-directory-scope.spec.ts`（或接入共享 e2e 登录态 mock 后跑真实栈） |
| N-3 | 工作台 API `/object-workbench/{code}` 对无权账号的读侧 403 | D03 既有契约 `test_ont_02_acceptance.py::TestObjectQueryAccess` 期望 200 + 能力位 false；归属 D03/D07 边界 | D03/D07 决策后由对应包改；当前 D02 详情页面已通过 `GET /business-objects/{code}` 门禁 |
| N-4 | 生产放行 / 切流量 | 未获批准，规则禁止 | 待 G1 联合验收与发布负责人批准 |

## 改动文件

- 新增 `backend/app/services/business_object_scope.py`、`frontend/e2e/v13-d02-directory-scope.spec.ts`
- 修改 `backend/app/api/v1/business_object.py`、`business_object_service.py`、`messages_zh.py`、`backend/app/tests/integration/test_ont_01_acceptance.py`
- 修改 `frontend/src/pages/BusinessObjectPage.tsx`、`frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx`、`frontend/src/pages/__tests__/ont_01.test.tsx`、`frontend/src/tests/ObjectWorkbenchListPage.test.tsx`
