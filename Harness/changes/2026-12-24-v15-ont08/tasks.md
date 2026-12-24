# ONT-08 任务完成情况

| 任务 | 状态 | 证据 |
|---|---|---|
| T01 域模型 + 迁移 0230 | ✅ | `ontology_modeling_models.py`（3 表）+ `0230_v15_ont08_modeling_candidates.py`；`alembic heads` = 0230 单 head |
| T02 服务层（提取 / 提示 / 审核 / 范围 / 脱敏 / 评估 / 真值） | ✅ | 7 模块 2644 行 |
| T03 API + 接线 | ✅ | 10 端点；`main.py` + `tests/_testapp.py` 同步；开关默认关 |
| T04 守卫登记 | ✅ | `test_feature_flags_two_state`（`_ROUTE_GATES`）+ `test_governance_write_route_auth` |
| T05 草稿入口接通 | ✅ | `draft_change_service.py` / `draft_manifest.py` 增补；**接受只生成草稿** |
| T06 单元测试 | ✅ | 14 passed |
| T07 集成测试 | ✅ | 16 passed |
| T08 效果基线 | ✅ | `GET /baseline` 返回可复算数字；真值 `proc-truth-v1` |
| T09 前端候选溯源与逐条处置 | ✅ | OntologyDiscoveryPage 扩展 |
| T10 迁移演练 | ✅ | 7 步全绿（对称可逆 + 有数据时响亮失败） |
| T11 归档六件套 | ✅ | 本目录（另保留 `HANDOVER.md` 记录中途接手与失败清单） |
