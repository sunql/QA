# P0-08 V1.2 任务清单（T01–T08）

| T | 状态 | 本批动作 | 证据 |
|---|---|---|---|
| T01 建立路径清单（R1） | 完成 | 复核 22 条既有路由面 + 补 `POST /sessions/{sessionId}/fork` 行；标注每条的归属条件/副作用/测试节点 | `routes.csv` |
| T02 固定旧行为（R1） | 完成（复用） | 保留既有 25 条 guard 用例与 17 条 acceptance；新增 `X01` 覆盖「无消息但已有登记」与「从未创建/遗留无主」区分：已登记空会话归属保持、遗留无主不被认领 | `baseline.md`；`test_x01_registered_empty_and_legacy_untagged_not_claimable` |
| T03 先封闭历史入口（R2） | 完成（补修+补证） | RED 复现混合归属会话列表预览泄露他人消息 → 修 `listChatSessions` / `listSessions` 预览按调用者 owner 过滤；补分页过滤先于 LIMIT/OFFSET 用例；补 T06 类拒绝零副作用 | `design.md §1`；`test_t03_mixed_owner_previews_never_show_other_owner_content`、`test_t03_chat_history_pagination_filters_before_limit_offset` |
| T04 隔离与回填（R2） | 完成（隔离库演练） | 专用隔离库 `qa_metadata_test_p008b1` / `_p008dry`：dry-run 互斥分类之和=总数（2+1+1+2+1=7）、重复 dry-run 结果稳定且不写库；apply 只写唯一归属；重复 apply 新增/修改 0；人工修订不覆盖 | `ownership-dry-run.csv`；`evidence/dry-run.json`、`evidence/apply-1.json`、`evidence/apply-2.json` |
| T05 公共示例和新写约束（R2） | 部分完成（复用证据 + 待决） | 复用既有：公共示例脱敏副本、只读边界、原件不可达、审计失败 fail-closed 503、旧客户端新建会话绑定当前身份（已有 + C04/C06）；**「治理授权与普通管理员分开」待决**：RBAC 仅 `admin`、公共示例无生产创建入口（`createPublicExample` 仅测试/服务层） | `test_p0_09_t03_public_example.py`、`test_p0_08_acceptance.py` C04/C06、`design.md §3` |
| T06 验证读写与副作用（R3） | 完成（补证） | 新增用例：命中他人/遗留无主旧记录 + 无结果路径的拒绝请求 —— 模型调用 0、PDF 构建 0、INSERT/UPDATE/DELETE 写语句 0，拒绝响应不含正文；本人正常读/续问成功 | `test_t06_reject_paths_zero_model_sql_file_and_business_writes`；`verification.md` |
| T07 验证撤权与恢复（R3） | 完成（联合验证，补充 fork 入口） | 复用 P0-07 权威授权：撤权后历史/续问/导出/费用/证据/fork 全拒绝（fork 新增断言）；恢复后历史与 fork（副本归本人）恢复；权威不可用 503；消息级隔离 | `test_p0_08_c05.py`（7 条，含 fork 断言）；`verification.md §2b` |
| T08 回退回填批次（R4） | 完成（隔离库演练） | apply → 人工修订一条 → rollback：撤销未再变更行 1 条、人工修订行进 conflict 1 条、不覆盖；回退后守卫保持严格；输出冲突与剩余无主清单 | `batch-restore.md`；`evidence/rollback.json`、`evidence/ownership-after-rollback.txt` |
