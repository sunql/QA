# ONT-01 — tasks.md

| 任务 | 状态 | 证据 / 下一步 |
|---|---|---|
| **T01 核实目录基线** | ✅ 本批完成 | `baseline.md`；ORM 查询数 10→11 / 30→31（N+1 确认）；旧路径 / 角色 / 未绑类 / 失效附域已记录 |
| **T02 冻结样本与键** | ✅ 本批完成 | `scope-expectation.json`（六对象 code 清单 + 全权6/限权2/无权0）；迁移 0213 放开 header_class_id 可空（NCR 无主类）；`test_ont_01_acceptance.py::TestT02Samples` |
| **T03 构建目录** | ✅ 本批完成 | `BusinessObjectPage.tsx`：域导航（主域/附域）、搜索防抖 300ms、状态筛选（全部/已绑类/待完善）、卡片/列表切换、空态、错误+重试、筛选变重置页码；两视图有序 code 集一致（测试断言） |
| **T04 接入导航** | ✅ 本批完成 | URL 保存 domain/q/status/view/page；刷新/直接访问恢复；详情深链 `/business-objects/{encodeURIComponent(code)}` + 返回列表；滚动/焦点恢复（sessionStorage + focusCode）；旧菜单/旧路由保留 |
| **T05 批量加载** | ✅ 本批完成 | `listObjectReads` 批量装配：10/30 对象 SQL 恒 2 条（附域查询 1 条）；`TestT05BatchLoad` |
| T06 保护统计 | 🟡 部分（阻塞） | 已做：前端请求序号（过期响应丢弃，只接受最后一次响应）；页面无跨身份缓存（切身份 reload 即重拉）。⏳ 阻塞：对象级授权过滤依赖 P0-01 的 `scope-fixtures.json`（全权/两对象/无权）未提供 —— 后端 list 仍只做 getCurrentUser 登录依赖，按任务书「缺上游 → 契约/禁用降级」记录 |
| T07 联验交互 | 🟡 部分 | 见 verification.md C 矩阵：C01/C03/C06/C07 有可复验节点；C02/C04 阻塞于 P0-01；C05 详情往返已验；C08 摘要超时未做 |
| **T08 交付入口** | ✅ 本批完成 | `handoff.md`：目录定位/返回参数/C1 类型/ON T-03 待办过滤协议（`status=unbound` / 孤立类判据）/旧菜单兼容 |

本批新增测试：`backend/app/tests/integration/test_ont_01_acceptance.py`（T01 基线，1 passed）。
