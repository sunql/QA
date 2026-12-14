# G1 放行核对清单（V1.2 增量 · 2026-12-15）

> 上游清单：`Harness/changes/2026-12-13-p009-joint/G1-checklist.md`（2026-12-14）。
> 本清单只记录 **V1.2 批次（P0-01 / P0-07 / P0-08 / P0-09 / P1-03）之后的增量变化**，
> 不替代上游结论。

## 0. 结论先行

- **J03（行列/行范围收窄）已解除阻塞**：P1-03 V1.2 落地逐步依赖快照
  （`steps_snapshot[].dependency`）+ 多步逐步指纹隔离 ⇒ 旧聚合/图表/附件不再展示
  受限值；恢复授权后按最新策略重判。
- **J05 / X02（导出生成与交付之间撤权）已补齐**：交付前复核确切依赖 ⇒ 撤权后
  **不交付字节**（此前生成前只复核一次，窗口内失权仍会交付旧字节）。
- **复制通道的两个缺口已补齐**：复制前逐条可见性过滤（T02）+ 副本写入与归属
  登记同事务（T03/X01）。
- **生产条件仍未闭合**（§3）：调度身份 pending 数、资产映射歧义清单、凭据轮换、
  灰度与多副本监听观测 —— 全部**未知/待执行**，**不得写 0**。

## 1. J01–J08 覆盖（V1.2 增量）

明细见同目录 `J01-J08.csv`。

| 场景 | V1.2 前 | V1.2 后（节点） |
|---|---|---|
| J01 同名异 owner | ✅ | ✅（既有 `test_p0_09_t01_asset_key_gate.py`） |
| J02 部分撤权四入口一致 | ✅（fork 逐条过滤**未做**） | ✅ **已补**：`test_p0_09_batch1_recheck.py::test_t02_fork_copies_only_visible_answers` |
| J03 行列收窄 | ⛔ 阻塞（缺执行期指纹） | ✅ **已解**：`test_p103_dependency_contract.py::test_changed_fingerprint_isolates_old_aggregate` + `::test_x01_two_step_narrowed_first_step_isolated_whole_answer` |
| J04 文档失权 | ✅ | ✅（既有） |
| J05 生成与交付间撤权 | 🟡（复核只在生成前） | ✅ **已补**：`test_x02_export_revoked_between_build_and_delivery_delivers_no_bytes` |
| J06 公共示例 | ✅（登记失败/并发负例待补） | ✅ **已补**：`test_x01_fork_registration_failure_leaves_no_orphan` + `::test_t03_concurrent_forks_are_isolated_from_source` |
| J07 无主/混合/管理员 | ✅（「显式正文授权」是否治理审批面 = 待拍板） | ✅（**待拍板项未变**，见 §4 待决 1） |
| J08 缺依赖隔离 + 恢复重判 | ✅ | ✅（既有 + P1-03 V1.2 混读 unknown） |

## 2. V1.2 各包增量与交接

| 包 | 增量 | 交接物 | 对 G1 的影响 |
|---|---|---|---|
| P0-01 | 回填资产键对齐 database 段；未解析视图 fail-closed；目录 scope 夹具（全权 6 / 两对象 2 / 无权 0）；调度审计按启用状态拆分 + 来源冲突 | `Harness/changes/2026-12-15-p0-01-batch1/`（`access.csv`/`asset-diff.csv`/`scheduler-check.md`/`scope-fixtures.json`） | 资产映射口径收口；ONT-01 目录授权可消费 |
| P0-07 | 业务结果缓存**身份隔离**（X02 真实缺陷）；X01 慢读撤权；传播 CSV（90 样本）；可复用撤权屏障夹具 | `Harness/changes/2026-12-15-p0-07-batch1/`（`propagation.csv`/`cache-scope.md`/`delivery-timeline.md`） | 跨进程撤权 ≤5s 有据；P0-09 可复用夹具 |
| P0-08 | 混合归属列表预览按调用者过滤；X01/分页/T06/fork 用例 | `Harness/changes/2026-12-15-p0-08-batch1/`（已并入 main `8a8ab85e`） | 列表面与消息面同一可见集合 |
| P1-03 | 逐步依赖快照（`steps_snapshot[].dependency`）；多步逐步指纹隔离；X01/X02/X03 | `Harness/changes/2026-12-15-p1-03-batch1/`（`dependency-v1.json`/`step-map.csv`/`j03-handoff.md`） | **解除 J03 阻塞** |
| P0-09 | 复制可见性过滤 + 复制原子性 + PDF 交付前复核 | 本目录（`J01-J08.csv`/`fork-atomicity.md`/`pdf-recheck.md`） | J02/J05/J06/X01/X02 闭合 |

## 3. 生产条件（G1 之外，发版另核）——**未知不写零**

| 条件 | 状态 | 证据 / 责任 |
|---|---|---|
| 启用调度身份 pending=0 | ⏳ **生产数未知** | 只在隔离库演练（`qa_metadata_test_p001b1`）；生产需运维按 `scheduler-check.md` 只读核对（`p0_01_schedule_identity_audit.py audit`），**本批未执行** |
| 资产映射歧义清单 | ⏳ 未在生产核对 | `p0_01_asset_key_backfill.py dry-run/shadow`（只读）——需运维在生产/恢复副本执行 |
| 凭据轮换 | ⏳ **待拍板** | 脱敏已完成（132 文件），真消除靠轮换旧值 |
| 灰度与多副本监听观测 | ⏳ 发版时执行 | P0-07 `cache-scope.md` 列出观测口径 |
| 行为收紧影响面 | ⏳ 发版前只读核查 | 非 ACTIVE catalog 数、同名跨 owner 表的文档数、关闭 AI 上下文的文档数 |

## 4. 待决（需签署人拍板）

1. **J07「显式正文授权」是否做成治理审批面**：仓库 RBAC 仅 `admin`；
   「治理授权与普通管理员分开」尚未实现（建议独立 RBAC 角色方案，另包）。
2. **J08「旧消息缺依赖」的处置口径**：当前 = `policy_status=unknown`（不可证），
   可见性沿用资产级（不隔离存量）；若签署人要求「缺依赖一律隔离」，
   需另开变更（影响面 = 全部存量回答）。
3. **P1-03.T05 定位原文**（文档版本 / 页框 / 锚点）：等 P1-02 + PDF/Excel 就绪。
4. **核心测试集合纳入**：P0-09/P0-01/P0-07/P1-03 的新增套件入
   `.github/ci-core-test-set.json`（该文件**仅 P0-06 维护**，本包不并行修改）。

## 5. 签署建议

- **G1 讨论**：J01–J08 全绿（V1.2 增量后）+ 三项缺陷修复 ⇒ 可提交 G1 签署讨论；
  **生产放行另需 §3 全表闭合**（其中两项本包**未执行**，属运维/签署人职责）。
- 单包通过**不等于** G1/G2 放行；本清单不替代阶段签署。
