# ONT-01 — tasks.md

| 任务 | 状态 | 证据 / 下一步 |
|---|---|---|
| **T01 核实目录基线** | ✅ 本批完成 | `baseline.md`；ORM 查询数 10→11 / 30→31（N+1 确认）；旧路径 / 角色 / 未绑类 / 失效附域已记录 |
| **T02 冻结样本与键** | ✅ 本批完成 | `scope-expectation.json`（六对象 code 清单 + 全权6/限权2/无权0）；迁移 0213 放开 header_class_id 可空（NCR 无主类）；`test_ont_01_acceptance.py::TestT02Samples` |
| T03 构建目录 | ⏳ 待做 | 域导航、搜索防抖、状态筛选、卡片列表、空态/错误重试、筛选重置页码 |
| T04 接入导航 | ⏳ 待做 | URL 保存筛选与页码、返回恢复滚动/焦点、详情 code 编码 |
| **T05 批量加载** | ✅ 本批完成 | `listObjectReads` 批量装配：10/30 对象 SQL 恒 2 条（附域查询 1 条）；`TestT05BatchLoad` |
| T06 保护统计 | ⏳ 待做（阻塞/降级） | 依赖 P0-01 的对象授权夹具（scope-fixtures.json 未提供）；先做契约/禁用降级 |
| T07 联验交互 | ⏳ 待做 | C01–C08 节点与 SQL 计数证据 |
| T08 交付入口 | ⏳ 待做 | 交给 02 目录定位/返回参数/C1 类型 |

本批新增测试：`backend/app/tests/integration/test_ont_01_acceptance.py`（T01 基线，1 passed）。
