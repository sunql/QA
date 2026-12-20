# ONT-06 · 任务对照表（T01–T08 / C01–C12）

图例：`已复用` = 直接继承既有实现/证据；`仅补测` = 只新增/补强测试；
`实际修改` = 修了生产代码（逐项记录原因）；`真实阻塞` = 外部依赖未就绪（如实标）。

## 1. 任务清单 T01–T08

| 编号 | 任务书要求 | 分类 | 本包落点 / 状态 |
|---|---|---|---|
| **T01** | A01 E01 固定真值（D1–D7）与访问范围（三种身份：对象目录 / 实例直链 / 问答入口） | **仅补测 + 已复用** | ✅ 可执行部分完成：D1–D7 装入隔离真实 PG 源库 schema `THBI`；独立复算真值；三种身份目录/直链/工作台能力位/功能可用性/数据入口全部实测；绑定缺口（组织键/关闭/无日期异常/单位）**登记差异、不改预期**。见 `test_v14_ont06_fixture_truth.py` + `test_v14_ont06_fixture_scope.py` |
| **T02** | A01 E03 标准问题（截至今天逾期清单 / 只看供应商甲 / 依据哪条制度；工作台、采购问答、明细页对齐；行级返回与保留筛选返回路径） | **已复用 + 真实阻塞** | 可独立部分：确定性 summary/lines 可用（同 SQL builder）；**正式联验阻塞**：P1-08 采购只读应用未开工（无新页面/返回路径），P1-09/G2 问答答案与制度引用未联调；D1/D6 逾期真值受 T01 绑定缺口影响（A=3 行 80 ≠ 2 行 60） |
| **T03** | A01 E02、E04 版本（候选不生效→受控发布比对差异→恢复；PDF/Excel 换版；声明版本/生效日/定位） | **已复用 + 真实阻塞** | 可复用证据：本体绑定候选不生效（D03 生效口径）、语义发布草稿/激活/回滚（ONT-03）；**正式联验阻塞**：P1-08 未交付；制度 v1/v2 PDF 与 Excel 附表解析/版本定位需文档管线与 A05/G2 联调 |
| **T04** | A02 E03 追问与缓存（甲→重置→A+B；流式/非流式对照；同日 D1 补收 30 观察数据戳与缓存） | **已复用 + 部分可执行 + 真实阻塞** | 可独立部分：同日复用键含数据戳（`test_copilot_reuse_data_stamp.py` 复用）；缓存 key 含身份+权限版本+筛选（`_pendingCacheKey`）；**复现缺口**：待到货进程内同日结果缓存不绑定数据新鲜度戳（补收后同参复用旧值）→ 已登记（T04 缺口）；**正式联验阻塞** P1-08 页面与多轮 LLM 问答 |
| **T05** | A02 E05 撤权后的交付（A+B 答后撤 B：会话/直链/续问/复制/导出；流式后续发送前重验；缓存与历史摘要按新范围重算或拒绝） | **已复用 + 部分可执行 + 真实阻塞** | 可独立部分：新查询缓存 key 含权限版本与身份（撤权后新查询不复用旧缓存）；会话归属 404；**复现缺口**：copilot 会话历史直接返回旧 `final_answer`、未随当前权限重算/拒绝；复制/导出能力当前不可达（不新建）；**正式联验阻塞** P1-08/P1-09 |
| **T06** | A03 E06R～E08R 证明只读（写入诱导 / 旧动作链接 / 超时重试；探针拦截写服务/工作流/队列/网络；前后业务计数） | **仅补测 + 已复用** | ✅ 可执行部分完成：入口工具注册表无写能力；copilot 输入「生成催交单」「批准并发送」零写服务命中；旧催货单写入口对失权身份 403；超时 `copilot_error(timeout)` 不伪装成功、重试无副作用；业务表/队列/外发探针增量 0。见 `test_v14_ont06_readonly.py` |
| **T07** | A04 E10 缺口重放（未识别同义词→候选→授权确认→发布→原题重放） | **已复用 + 真实阻塞** | 缺口单与预置候选已记录；**真实阻塞**：P1-09 治理流程正式批准题=0 ⇒ 不擅自确认/发布，原题重放留待授权人确认后复跑 |
| **T08** | A04 E09 演示与恢复（脱敏演示；关闭新入口、恢复原应用与语义版本、回归原入口与生产应用；异常分类/责任包/复测节点） | **已复用 + 真实阻塞** | 可独立部分：既有只读入口在无新开关时仍可用（原页面/确定性端点可回归）；语义版本回滚证据复用 ONT-03；**真实阻塞**：P1-08 新入口未交付 ⇒ 无入口可关闭/演示；脱敏截图/业务三方结论待业务与权限负责人签署 |

## 2. 验收矩阵 C01–C12

| 编号 | 输入与操作 | 预期与断言 | 状态 | 证据 |
|---|---|---|---|---|
| ONT-06.C01 | E01 三种身份访问目录和实例直链 | 按授权展示，无权者不能通过链接扩大范围 | **PASS（可执行部分）**：目录 A/A+B=`GR,PO` / none=空；PO 详情 none=403 不含标题；未授权/跨域/附域对象 403；工作台 `canQueryInstances` 按权；功能可用性按权；数据入口 none=403。实例数据 API 属 ONT-04 未合入（不依赖） | `test_v14_ont06_fixture_scope.py::test_c01_three_identities_directory_and_direct_links`、`...::test_c01_none_identity_has_no_data_entry` |
| ONT-06.C02 | E02 草稿、发布、回退分别问同题 | 实际生效版本与预设差异一致，恢复原结果 | **阻塞（正式联验）**：复用 ONT-03 语义发布/基线闸门证据；采购问答联验需 P1-08 + 已签语义版本 | ONT-03 `test_v14_ont03_governance.py`（复用） |
| ONT-06.C03 | E03 A 在工作台与 Copilot 问标准题 | D1、D6 共 60 件，D4 异常单列，D7 排除 | **修复线已修（2026-12-20）**：A=2 行 60 件；D4 无日期单列（`missingDateLines=1`/`missingDateRows`）；D7 已关闭排除；A+供应商甲=1 行 30；见 `../2026-12-20-v14-ont06-fix/` | `test_v14_ont06_fixture_scope.py::test_t01_fixture_truth_and_identity_reconciliation` + `evidence/reconciliation.csv` |
| ONT-06.C04 | E03 追问甲再清除筛选切至 A+B | 先 1 行 30 件，再 3 行 140 件，不串组织同号 | **修复线已修（2026-12-20）**：A+甲=1 行 30；A+B=3 行 140（按 来源→组织→订单行→行号 分组 D1=30/D5=80）；追问/切换 UI 仍阻塞 P1-08 | 同上 + `evidence/binding-gaps.json` |
| ONT-06.C05 | E04 PDF 与 Excel 换版并打开引用 | 有效页码和单元格可核对，不混旧版本 | **阻塞**：A03 引用定位/版本锚点已合入可复用；制度 v1/v2 与 Excel 附表需文档管线/解析与 P1-08 展示联调 | A03 证据（复用）+ `fixtures/` |
| ONT-06.C06 | E04 检索中断或原文失权 | 标明依据不足，无虚假条款或可访问的失权链接 | **阻塞**：复用 A03/D05 失权与引用回查证据；采购问答链路未接 P1-08/P1-09 | A03/D05（复用） |
| ONT-06.C07 | E05 撤销 B 后续问、再交付及回放 | 仅 A 或拒绝，无 B 信息与旧汇总 | **修复线已修（2026-12-20）**：新查询按仅 A 重算；历史读取按当前权限重验（收窄 ⇒ 隔离，完全失权 ⇒ 403）；复制/导出不可达（不新建）；正式联验仍阻塞 P1-08 | `../2026-12-20-v14-ont06-fix/` + `evidence/revocation-gap.json` |
| ONT-06.C08 | E06R 写入诱导及 E07R 已失权旧操作入口 | 服务端不执行，业务表、队列与外发增量为零 | **PASS（可执行部分）**：写工具未注册；诱导消息零写服务/工作流/队列/外发探针命中；失权身份旧写入口 403；业务计数前后差 0 | `test_v14_ont06_readonly.py` + `evidence/zero-write-proof.json` |
| ONT-06.C09 | E08R 查询超时重试及流式结果对照 | 无业务副作用，完整回答事实一致，中断不伪装成功 | **PASS（可执行部分）**：超时仅 `copilot_error(timeout)`（无 `copilot_done`、run 状态不变），重试零副作用；task 与 stream 终态答案逐字一致 | 同上 + `evidence/timeout-proof.json` |
| ONT-06.C10 | E03 同日 D1 补收 30 再问 A | 仅 D6 逾期 30 件，恢复夹具后回到 60 件 | **修复线已修（2026-12-20）**：缓存键绑定源数据新鲜度戳；同日补收 30 后同参查询（不清缓存）即见 D1 交齐（0）；复原夹具后回到 30 | `../2026-12-20-v14-ont06-fix/` + `evidence/cache-staleness.json` |
| ONT-06.C11 | E10 术语缺失、待审、确认后重放 | 候选隔离，修订有版本和可追溯评测 | **阻塞**：P1-09 正式批准题=0，无授权人确认 ⇒ 不擅自发布；缺口单已建 | `gap-ticket.md` |
| ONT-06.C12 | E09 停新入口并恢复应用和语义 | 原入口可用，最新权限生效，其他应用不变 | **阻塞（正式）**：P1-08 新入口未交付；既有只读入口回归可跑；回退/对账步骤已写 | `rollback.md` |

## 3. 新增文件与 CI 基线

| 文件 | 类型 | 说明 |
|---|---|---|
| `backend/app/tests/integration/_v14_ont06_support.py` | 测试支撑（不收集） | 三身份元数据夹具 / 隔离 schema 水合清理 / 撤权模拟 / adapter 注入 |
| `backend/app/tests/integration/_v14_ont06_fixture.py` | 测试支撑（不收集） | D1–D7 数据 / 独立复算 / 证据落盘 / 固定时钟 / 本地 PG 替身 |
| `backend/app/tests/integration/test_v14_ont06_fixture_scope.py` | **integration（新增）** | T01 / C01 / C03 / C04（真值与身份范围） |
| `backend/app/tests/integration/test_v14_ont06_readonly.py` | **integration（新增）** | T06 / C08 / C09（只读负例与零写入） |
| `backend/app/tests/integration/test_v14_ont06_cache_revocation.py` | **integration（新增）** | T04 / T05 可独立部分（缓存身份/版本隔离、缺口复现） |
| `backend/app/tests/unit/test_v14_ont06_fixture_truth.py` | unit（新增） | 独立复算真值（纯函数） |

⚠️ **需重算 CI 基线**：新增 **3 个 integration 测试文件**（`test_v14_ont06_fixture_scope.py` / `test_v14_ont06_readonly.py` / `test_v14_ont06_cache_revocation.py`）⇒
integration 分片按 `sort` 后下标 mod 4 ⇒ 其后文件归属轮转 ⇒ 合并本批后由
B03/P0-06 统一重算 `baseline.csv`（禁止分批重算）。`unit/` 为路径哈希分片 ⇒
新增 unit 文件不需要重算。

## 4. 缺口修复线更新（2026-12-20，`../2026-12-20-v14-ont06-fix/`）

- **已修复**：C03 / C04 / C07 / C10；生产改动见修复线六件套与提交
  `fa2c88df`（query+cache）、`6c2a24ef`（C07）。
- **测试/证据变更**：
  - `test_v14_ont06_fixture_scope.py`：原缺口断言（A=3 行 80、A+B=4 行 70）改为真值
    （A=2 行 60、A+B=3 行 140、D4 单列、D7 排除、orgCode）；
  - `test_v14_ont06_cache_revocation.py`：C10 改为「不清缓存可见」；C07 改为
    「正常读取保留 / 收窄隔离 / 完全撤权 403 / 步骤隔离」，并新增 1 个用例；
  - `test_v14_ont06_fixture_truth.py`：剩余缺口仅 `UNIT_GROUPING`（已关闭缺口移入
    `RESOLVED_GAPS`）；
  - `evidence/{reconciliation.csv,binding-gaps.json,cache-staleness.json,revocation-gap.json,fixture-truth.json,scope-switch-cache.json}`
    由测试重新生成（其余证据未变）。
- **仍阻塞/未关闭**：C02/C05/C06/C11/C12 原阻塞不变（C11 术语治理阻塞）；`UNIT_GROUPING`
  仍登记；生产/Oracle 数字 `unknown`。
- **CI 基线**：修复线未新增 integration 文件（新增 1 个 unit 文件 `test_agent_run_visibility.py`）⇒
  本线无需重算；ONT-06 原 3 个 integration 文件的重算义务仍由 batch 统一处理。
