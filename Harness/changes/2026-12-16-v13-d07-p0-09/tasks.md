# D07 · P0-09 跨线联合验收 G1（V1.3）—— 任务台账

| 编号 | 任务书条目 | 动作 | 状态 | 证据 |
|---|---|---|---|---|
| D07.00 | §1 起手 | 读任务书 / 总控派单 / 仓库规则；核对冻结候选 `29e189eb` | ✅ 完成 | `baseline.md` |
| D07.00a | §1 起手 | 确认工作区隔离（独立库 / Neo4j 7688 / Milvus `qa_v13d07`） | ✅ 完成 | `baseline.md` §环境别名 |
| D07.00b | §1 起手 | 确认**不 push / 不开 PR / 不合并 main**（三轮期间 main 冻结） | ✅ 完成 | 本包仅本地提交 `dc6d6176` |
| D07.01 | §3 D07.01 | J01–J08 + X01–X03 **逐条绑定**测试节点、角色、前后状态、证据 | ✅ 完成 | `J01-J08.csv` |
| D07.01a | §3 D07.01 | J03 **单步**真实收窄 ⇒ 指纹变化 ⇒ 旧聚合隔离 | ✅ 完成 | `test_p0_09_v13_d07_scope.py::test_j03_real_narrowing_changes_fingerprint_and_isolates_old_aggregate` |
| D07.01b | §3 D07.01 | J03 **多步**真实收窄 ⇒ 整条汇总隔离 | ✅ 完成 | `test_p0_09_v13_d07_scope.py::test_j03_multi_step_real_narrowing_isolates_whole_answer` |
| D07.02 | §3 D07.02 | 模拟**复制归属登记失败** ⇒ 无孤立副本、无旧字节 | ✅ 完成 | `test_p0_09_v13_d07_scope.py::test_x01_fork_registration_failure_leaves_no_orphan_after_separate_commit` |
| D07.02a | §3 D07.02 | 模拟 **PDF 已生成未交付时撤权**（asset 模式交付窗口） | ✅ 复用 | D05 `test_d05_03d_export_in_window_revocation_blocks_byte_delivery`（legacy 口径）+ D01 `test_v13_04_export_delivery_denied_after_grant_revoked`（asset 口径） |
| D07.02b | §3 D07.02 | 独立复核**历史消息** | ✅ 完成 | `test_p0_09_v13_d07_doc.py::test_j04_mixed_sql_and_revoked_citation_hides_clause_keeps_numbers` |
| D07.02c | §3 D07.02 | 独立复核**直接下载** | ✅ 完成 | `test_p0_09_v13_d07_doc.py::test_j04_revoked_citation_direct_download_is_blocked` |
| D07.02d | §3 D07.02 | 独立复核**复制后续问** | ✅ 完成 | `test_p0_09_v13_d07_doc.py::test_x02_copy_then_continue_question_uses_copy_visible_set` |
| D07.03 | §3 D07.03 | 复核 **J07 显式正文授权**决策（T05） | ✅ 完成 | `g1-checklist.md` §待决 1 |
| D07.03a | §3 D07.03 | 复核 **J08 旧依赖**处置口径（D06 明示「未签」） | ✅ 完成 | `g1-checklist.md` §待决 2 |
| D07.03b | §3 D07.03 | **调度身份**逐项记录依据（不执行生产操作） | ✅ 完成 | `prod-pending.csv` 行 1 |
| D07.03c | §3 D07.03 | **资产歧义**逐项记录依据 | ✅ 完成 | `prod-pending.csv` 行 2 |
| D07.03d | §3 D07.03 | **凭据轮换**逐项记录依据 | ✅ 完成 | `prod-pending.csv` 行 3 |
| D07.03e | §3 D07.03 | **多副本灰度**逐项记录依据 | ✅ 完成 | `prod-pending.csv` 行 4 |
| D07.04 | §3 D07.04 | 冻结节点清单交 B03 ⇒ 收同版三轮 + 门禁裁决 + 恢复数据 | ⏸ **待跑**（本轮不执行） | `verification.md` §D07.04 |
| D07.04a | §3 D07.04 | 交付**冻结节点清单**给 B03 | ✅ 完成 | `J01-J08.csv`（节点列）+ `g1-checklist.md` §冻结节点清单 |
| D07.05 | §6 | 归档六件套 + 三个专项交付物 | ✅ 完成 | 本目录 |
| D07.06 | §6 | **代码先提交，档案后写** | ✅ 完成 | `dc6d6176`（代码）先于本目录档案提交 |

## 未执行 / 不在本轮

| 项 | 原因 | 复跑条件 |
|---|---|---|
| D07.04 同版三轮 | 三轮正在 CI 上跑（run `50034312600`，候选 `29e189eb`），main 冻结；且**不得**自行触发远程复跑 | 产物到手后按 `verification.md` §D07.04 的 5 步执行 |
| 生产侧只读核对（调度身份 / 资产歧义） | 纪律禁止在生产执行写操作；只读核对需运维在生产执行 | `prod-pending.csv` 的「复跑命令」列 |
| 生产灰度 / 多副本观测 | 未部署生产 | 发版窗口 |
| J07 治理角色落地 | T05 决策已下（`decision-brief.md` §9），但**实施未在本包范围** | 另包实施（`g1-checklist.md` §待决 1 给了责任与限制） |

## 关联文件

| 文件 | 用途 | 接收方 |
|---|---|---|
| `J01-J08.csv` | J01–J08 + X01–X03 的逐条绑定（节点 / 角色 / 前后状态 / 证据位置 / 结论） | B03（冻结节点清单）、A05、发布负责人 |
| `g1-checklist.md` | G1 放行核对清单 + 待决项（责任与限制） | 签署人 |
| `prod-pending.csv` | 生产侧四项待办的依据与复跑命令（**unknown 不写 0**） | 发布负责人 / 运维 |
