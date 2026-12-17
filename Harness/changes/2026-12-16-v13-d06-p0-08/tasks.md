# D06 · P0-08 —— 执行清单登记（D06.01–D06.04）

2026-12-16 ｜ 包号 **D06 · P0-08** ｜ 基线 SHA `993e7718`

登记口径（任务书 §1）：**已有证据** = 主干已有实现 + 本包已复跑通过；
**仅补测** = 行为已正确，本包只补自动化断言 / 文档；
**需修改** = 确认缺陷 ⇒ 已先写失败测试（RED）再最小修改（GREEN）；
**外部待验** = 本包无法在隔离环境取得证据 ⇒ 写明原因与复跑命令。

---

## D06.01　依据 T05 决策书写「普通用户 / 普通管理员 / 治理授权 / 无主会话」矩阵；未批准不新增角色、不扩大正文读取

| 子项 | 登记 | 证据 / 动作 |
|---|---|---|
| 四类主体矩阵 | **仅补测（文档交付）** | `role-matrix.csv`：4 类主体 × 会话类别（本人 / 他人 / 混合 / 无主 / 公共）× 6 操作（列表 / 分页 / 详情 / 复制 / 续问 / 导出）+ 删除/用量，共 46 行，每行绑定一个自动化节点 |
| 依据 T05 决策 | **外部待验** | T05「治理授权与普通管理员分开」**仍未决**（仓库 RBAC 只有 `admin`；`createPublicExample` 无生产 HTTP 入口）。前序登记见 `Harness/changes/2026-12-15-p0-08-batch1/summary.md` §5。⇒ 本包**按 T05 未批准**执行 |
| 未批准不新增角色 | **遵守（已自动化钉住）** | 本包**零新增角色、零新增角色判定分支**；`TestD06RoleMatrix::test_governance_role_is_not_introduced` 断言仓库里不存在第三种「治理授权」身份（守卫只有「命中 admin 角色 ⇒ 治理读通道」与「按归属」两条分支） |
| 不扩大正文读取 | **遵守（只收紧）** | 本包唯一的读侧变化 = **零**；写侧由「放行」收紧为「拒绝」（见 D06.02 缺陷 D1）。任何原本被拒的路径仍被拒（403/422），未见任何路径由拒变放行 |
| 「治理授权」在矩阵中的位置 | **仅补测** | `role-matrix.csv` 中「治理授权(未批准)」行 = 全部操作 `—`，备注写明「T05 待决 ⇒ 当前治理读通道 = admin + 审计」；**不写零、不假装存在** |

## D06.02　构造本人 / 混合 / 无主 / 公共样例与「历史依赖未知」数据；验证列表、分页、详情、复制、续问、导出可见集合一致

| 子项 | 登记 | 证据 / 动作 |
|---|---|---|
| 样本构造（本人 / 混合 / 无主 / 公共 / 历史依赖未知） | **仅补测** | `TestD06RoleMatrix` 5 条 + `TestD06AdminWriteBoundary` 6 条 + `TestD06V13_01ZeroSideEffect` 1 条 + `TestD06AdminWriteBoundary::test_admin_read_of_ownerless_session_is_audited` 1 条（共 13 条新用例，全部加在既有核心套件 `test_session_guard_api.py`，**零新增 integration 文件** ⇒ CI 分片归属不变，见 `design.md` §4） |
| 列表 / 分页 | **仅补测** | 本包补：混合归属会话在列表里**只用本人那半截**预览（`test_regular_user_mixed_session_list_shows_only_own_preview`）；分页复用既有 `test_t03_chat_history_pagination_filters_before_limit_offset`（过滤在 LIMIT/OFFSET 之前） |
| 详情 / 复制 / 续问 / 导出 | **需修改（缺陷 D1）** | **实测缺陷**：管理员（治理通道）**写入**他人 / 无主会话未被拒 ⇒ ① 写入后归属变混合 ⇒ **原属主 alice 对自己的会话 403（被锁死）**；② 无主会话永久失去回填 / 认领路径；③ 这次**写**在审计里长得像一次**读**（只有 `SESSION_ACCESS`）。<br>修法：守卫 admin 分支把**写**与**复制**同口径 —— 有记录且非本人独占 ⇒ 403（先写审计再拒绝）。详见 `design.md` §2、`verification.md` §2 |
| 六操作可见集合**一致** | **仅补测 + 记录差异** | 五类样本的六操作已逐格登记（`role-matrix.csv`）。两处**刻意**的不一致**记录不改**：<br>① 混合归属会话在列表可见（本人半截）但详情全 403 —— PR #204 已批准设计（既有断言「alice 的问题仍在列表」）；<br>② 公共示例副本可读但**不在任何普通用户列表** —— 公共示例无列表端点（仅服务层创建） |
| 历史依赖未知 | **仅补测** | 缺执行时指纹 ⇒ `policy_status=unknown`（不可证），**不伪造**执行时权限（`test_c05_undeterminable_scope_isolates_sql_answer` 既有覆盖）；副本不制造执行时权限（`design.md` §7） |

## D06.03　核对正文读取的审批依据与审计；审计失败不能返回受限内容；缺失历史依赖禁止伪造执行时权限

| 子项 | 登记 | 证据 / 动作 |
|---|---|---|
| 正文读取的审批依据（四类主体） | **已有证据 + 仅补测** | 逐主体登记于 `audit-proof.md` §1 与 `design.md` §6：本人 = 归属 + 当前数据权限复核 + 逐条可见性；他人/混合/无主 = 无依据 ⇒ 拒绝；admin = 角色（无主场景以审计写成功为前提）；公共 = `is_public` 登记 |
| 审计按既有规则写入 | **仅补测** | 本包补：`TestD06V13_01ZeroSideEffect::test_reject_paths_create_no_messages_tasks_or_copies` 断言普通用户被拒**不写**审计、管理员跨用户动作**各写一条** `SESSION_ACCESS`；`TestD06AdminWriteBoundary::test_admin_write_is_still_audited` 断言**被拒的写入也留痕** |
| 审计失败不能返回受限内容 | **已有证据**（口径确认，非缺陷） | 无主会话 + 审计写失败 ⇒ **503 fail-closed**（既有 `test_p0_09_t03_public_example.py::test_unowned_session_denied_when_audit_write_fails`）；有主会话 + 审计写失败 ⇒ 仍放行（授权依据是 admin 角色，审计只是留痕）—— 口径写入 `audit-proof.md` §3 |
| 缺失历史依赖禁止伪造执行时权限 | **已有证据** | `HistoryVisibility._dependencyStatus`：有 SQL 但无执行时指纹 ⇒ `unknown`（不可证），**不默认有权**；有指纹但当前重算不一致 ⇒ 隔离。副本不复制 `session_query_state` ⇒ 副本数据回答读时隔离 |

## D06.04　隔离副本只读盘点；复用已有演练；新增缺陷才重跑修复 / 重复执行 / 回退；生产只交核对单

| 子项 | 登记 | 证据 / 动作 |
|---|---|---|
| 隔离副本只读盘点 | **仅补测** | `python -m scripts.session_ownership_backfill dry-run`（不写任何表）在本线隔离库 `qa_metadata_test_v13d06` 跑 ⇒ `ownership-counts.csv` + `evidence/dry-run-1.json` / `dry-run-2.json`（两次逐字一致） |
| 复用已有演练 | **仅补测（复用，不重做流程）** | 复用 `2026-12-15-p0-08-batch1/batch-restore.md` 的七步（dry-run ×2 → apply ×2 → 人工修订 → rollback → 对账）⇒ 本线重放并记录差异（`evidence/`） |
| 新增缺陷 ⇒ 重跑修复 / 重复执行 / 回退 | **需修改 + 已执行** | 缺陷 D1（管理员写路径）已 RED→GREEN→回归；**回退演练**（关闭新增治理读路径 ⇒ 新用例转红 ⇒ 恢复后转绿）见 `rollback.md` §2 |
| 生产只交核对单 | **外部待验（未执行生产）** | 只产出只读核对命令 + 判据（`audit-proof.md` §5 / `rollback.md` §4）；**未连生产、未写生产、未填未知数字为 0**；生产回填与生产放行由发布负责人执行 |

## 未执行 / 外部待验汇总

| 编号 | 项 | 原因 | 复跑命令 / 条件 |
|---|---|---|---|
| X-1 | 生产库归属盘点与回填 | 本包只交核对单；不写生产 | `python -m scripts.session_ownership_backfill dry-run`（生产库，只读）+ `audit-proof.md` §5 判据 |
| X-2 | 治理授权角色（与普通管理员分离） | T05 未决 ⇒ 未批准不新增角色 | 业务决策后另包；RBAC 与公共示例入口属 `createPublicExample` 无 HTTP 入口的配套设计 |
| X-3 | 公共示例的列表 / 创建 HTTP 入口 | 公共示例目前只有服务层入口，矩阵中该行标「不在列表」 | 见 `design.md` §5 已知差异 2 |
| X-4 | 真机（非 stub 身份）下的读面 | 本地走 stub 头；`dbUserId is None` ⇒ 逐条可见性求值器不启用（既有设计） | 生产同构验证：带真实 Bearer 的管理员读无主会话 ⇒ 期望 200 + 一条 `SESSION_ACCESS` |
| X-5 | `pytest-cov` 对 `app/api/v1/session_guard.py` 的**行归属**不可信（62% 与行为断言矛盾） | coverage 7.15.4 + CPython 3.12.14 `sys.monitoring`；单测探针显示「断言 403 的用例」仍把 `raise` 行记为 missing | 复跑：`pytest --cov=app --cov-report=term-missing <4 套件>` ⇒ 以**行为断言**为准（守卫每条分支都有状态码断言） |
| X-6 | **跨线 pytest 互斥锁工具失效**（`/tmp/qa_pytest_lock.py`） | PEP 446：Python 3.4+ 里 `os.open` 返回的 fd **默认不可继承** ⇒ `execvp` 后 fd 被关闭 ⇒ `flock` 随之释放 ⇒ 锁只覆盖「启动瞬间」，同机多线**实际并发**（本包实测到两条线同时在跑） | 已就地修复：`os.set_inheritable(lockFd, True)`（/tmp 工具，不在仓库内；**请各线同步该修复**）。验证：两条并发调用时后者应阻塞至前者退出 |
