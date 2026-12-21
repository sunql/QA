# tasks · 关联有效期写入口

| # | 任务 | 状态 | 节点 |
|---|---|---|---|
| T1 | 写入路径盘点（recon） | ✅ | `summary.md` §2 |
| T2 | 写侧纯函数（归一 + 自洽校验） | ✅ | `services/knowledge/relation_validity.py::prepareRelationValidityWindow` |
| T3 | 创建端点带窗口（可选） | ✅ | `unit/test_v14_relvalid_write.py::test_both_none_is_unbounded_and_valid` 等 |
| T4 | 更新端点带窗口（区分没传/显式 null） | ✅ | `unit::test_update_dto_distinguishes_absent_from_explicit_null`、`integration::test_update_can_clear_window_back_to_unbounded` |
| T5 | 审计留痕（before/after 含窗口） | ✅ | `integration::test_create_relation_with_window_persists_and_is_audited` |
| T6 | 读侧联动（改窗口 ⇒ 依据状态变化） | ✅ | `integration::test_update_window_changes_read_side_basis_status` |
| T7 | 候选结构隔离 | ✅ | `integration::test_pending_candidate_blocks_formal_judgement` |
| T8 | 归档与复跑记录 | ✅ | 本目录六件套 |

**本包关闭 #274 归档 §真实阻塞第 1 条（写入口未做）。**
