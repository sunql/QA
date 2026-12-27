# R18 · 联合验收台账设计（T02 / T06 / C02 / C06）

## 1. 目标与边界

R18 首波只做两件事：**备环境与样本**、**建可执行台账**。正式 L1/L2/L3 走查与 R17 正式评分共用一轮（R17 未完成 ⇒ 全部正式走查记 `待验`）；本单**不伪造真实环境、不代签 G1–G5、不直接修业务代码、不改 CI 阈值/权限/不造生产数**。

- 台账 5 个 CSV：`L1.csv`、`L2.csv`、`L3.csv`、`chain-index.csv`、`evidence-index.csv`；
- 校验脚本：`tools/validate_ledger.py`（纯标准库，校验表头、枚举、18 步覆盖、chainId 引用闭合、待验行不得预填运行号等）；
- 守卫测试：`backend/app/tests/unit/test_v152_r18_ledger_guard.py`（7 例，纯逻辑；新增文件/节点交 B5）。

## 2. 状态枚举与阶段分离

### 2.1 结果枚举（`result` 列，严格四值）

`通过` / `失败` / `待验` / `经批准不适用`

- 首波所有 L1/L2/L3 步骤均为 `待验`（无正式环境/真实身份/业务签认）；
- 不写「通过（隔离）」等复合值；隔离先验只写在 `actual` / `evidence`，不改变 `result`；
- 未执行写 `待验`；豁免（经批准不适用）必须在 `blockers.md` / `G1-G5.md` 给出责任人与依据，本单无豁免。

### 2.2 阶段列（`stage`）与五阶段分开记录

`code_merged` / `isolated` / `real_joint` / `business_signed` / `prod_enabled`

同一场景分开记「代码已合并、隔离通过、真实联验、业务签认、生产启用」。首波 L1/L2/L3 行统一为 `stage=real_joint`（表示该行结果对应真实联验阶段，且当前尚未执行）。隔离先验在 `actual` 中标注为「先验」并带归档路径；**不得**把合并前 SHA 的隔离证据当作同 SHA 正式联验。

## 3. 统一 chainId 设计

### 3.1 规则

- 格式：`R18-CH-<SCOPE>-<NAME>`；同一业务链路的不同运行号使用同一 `chainId`（在 `runId`/`executionId` 列区分，禁止伪造同一 runId）。
- `chain-index.csv` 是 chainId 唯一登记表；L1/L2/L3 行的 `chainId` 必须在其中存在；`snapshot` 列若引用 `R18-CH-SAMPLE-*` 样本链也必须在其中存在。
- 业务链（`path ∈ {L1,L2,L3}`）至少被一条 L1/L2/L3 行引用；样本链（`path=SAMPLE`）至少被一条行或 `sampleChainId` 引用（校验器强制）。

### 3.2 已定义链路

| chainId | 路径 | 步骤范围 | 场景 |
|---|---|---|---|
| `R18-CH-L1-PROC` | L1 | L1.01–L1.06 | 采购只读应用：管理员发布 → 普通用户使用 → 撤权（含六端之采购三端与撤权/回退） |
| `R18-CH-L1-PROD` | L1 | L1.01,L1.02,L1.05,L1.06 | 生产计划达成应用路径（73.33%、零分母、跨期排除） |
| `R18-CH-L1-CROSS` | L1 | L1.05 | 跨应用延迟回包切换 / 统一入口关闭降级 |
| `R18-CH-L2-DISCOVERY` | L2 | L2.01,L2.02 | 发现源 → AI 建模 → 候选审阅（普通用户拒绝/真实候选缺口） |
| `R18-CH-L2-RULE` | L2 | L2.02,L2.04,L2.06 | RULE 候选 → 规则草稿 → 人工审阅/发布 → 绑定/生效 |
| `R18-CH-L2-ONTO` | L2 | L2.02,L2.03,L2.04,L2.05 | 本体候选 → 草稿三入口 → 审阅/发布 → 投影/恢复 |
| `R18-CH-L2-EVAL` | L2 | L2.06 | 40 题 × 4 模式正式评测（与 R17 共用一轮） |
| `R18-CH-L3-FEEDBACK` | L3 | L3.01–L3.06 | 错答 → 反馈 → 质量案例 → 整改 → 复检 → 复发 |
| `R18-CH-SAMPLE-PROC-D1D7` | SAMPLE | L1.04,L1.05,L1.06,L2.04,L3.01 | 采购统一对照样本 D1–D7（固定日 2026-12-14，件） |
| `R18-CH-SAMPLE-PROD-73` | SAMPLE | L1.05,L1.06,L3.01 | 生产计划达成统一样本（110/150=73.33%） |

> `L1.06` 的「脱敏标识移交 B4」行归 `R18-CH-L3-FEEDBACK`，使同一条真实 L1 运行可在 L3.01 以同一 chainId 续接；其余 L1 行归采购/生产链。

### 3.3 统一对照样本（总控 §3.3 原值固化，不改写）

- **采购**：固定工厂当地日期 `2026-12-14`，单位「件」。先按来源、组织、订单号、行号汇总净收货（冲销扣减）。未交量 = 订单量 − 净收货，最低 0；承诺日早于当天、未关闭且未交 > 0 才算逾期；缺日期单列；不同单位不直接相加。
  - D1 `A/PO01-10` 甲 `12-13` 100 收 40+30 ⇒ 逾期 30
  - D2 `A/PO01-20` 甲 `12-14` 50 收 10 ⇒ 今天到期，不逾期
  - D3 `A/PO02-10` 乙 `12-12` 60 收 60 ⇒ 已结清
  - D4 `A/PO03-10` 乙 无日期 20 收 0 ⇒ 缺日期异常
  - D5 `B/PO01-10` 甲 `12-12` 100 收 20 ⇒ 逾期 80，A 不可见
  - D6 `A/PO04-10` 乙 `12-11` 80 收 60 冲销 10 ⇒ 逾期 30
  - D7 `A/PO05-10` 乙 `12-10` 20 收 0 已关闭 ⇒ 排除
  - 顺序：A 共 **2 行 60 件** → 追问甲 **1 行 30 件** → 重置并扩大至授权 A+B **3 行 140 件**；同日 D1 再收 30 后 A 只剩 D6 的 **30 件**；单独恢复夹具后撤 B，重新交付不得泄露旧 140 件；另测等量调整但行级结果改变（防仅凭总量判定缓存有效）。
- **生产**：同期间、同工厂、同单位两行计划 100、50，完成 80、30；按合计完成量 ÷ 合计计划量 = **110/150 = 73.33%**，不能简单平均行比例；零总计划显示无数据；跨期排除。该口径为演练假设，正式采用前由生产负责人核定超产、零计划、返工、单位和时区规则。

样本定义位置：`backend/app/tests/integration/_v14_p108_support.py`（`PROCUREMENT_ORDERS` D1–D7 / 生产数据）与 `_v14_ont04_support.py`（THBI 替身 schema 行）；真实环境夹具恢复见 `恢复对账.md`。

## 4. CSV 表头（共用，L1/L2/L3 一致）

在任务书建议表头 21 列上扩展 3 列（`chainId` 置首、`switches` / `stage`），保持下游可读：

```csv
chainId,path,step,sha,environment,switches,role,snapshot,appKey,versionNo,semanticRelease,ruleVersion,sessionId,runId,executionId,caseId,issueId,expected,actual,result,stage,evidence,owner,retest
```

| 列 | 含义 / 约束 |
|---|---|
| `chainId` | 必须登记于 `chain-index.csv` |
| `path` | 页面/接口路径或入口定位（如 `/chat?appKey=...`、`/discovery-review`、`/ops-dashboard`） |
| `step` | `L1.01`–`L1.06` / `L2.01`–`L2.06` / `L3.01`–`L3.06`；文件与步骤前缀必须匹配 |
| `sha` | 候选 SHA（首波 `fe2fe77e`）；正式联验时写实际被测 SHA |
| `environment` | 环境与隔离标识（含隔离库；禁止连接串/口令） |
| `switches` | 本行相关开关与取值（`ENABLE_*=true/false` 等） |
| `role` | 角色别名（脱敏别名，不含真实账号/个人信息） |
| `snapshot` | 样本版本；可引用 `R18-CH-SAMPLE-*`（校验器检查闭合）或 `R17-40Q` 等 |
| `appKey` | `procurement-readonly` / `production-plan-attainment` / `-` |
| `versionNo` / `semanticRelease` / `ruleVersion` | 实际版本与发布号；未执行为 `-`，禁止编造 |
| `sessionId` / `runId` / `executionId` / `caseId` / `issueId` | 实测标识；**待验行必须为 `-`**（校验器强制，禁止伪造） |
| `expected` | 预期（通过条件/真值） |
| `actual` | 实际；首波写「未执行（首波仅备环境与台账）」+ 可复用隔离先验及 SHA 说明 |
| `result` | **只能**为 `通过` / `失败` / `待验` / `经批准不适用` |
| `stage` | `code_merged` / `isolated` / `real_joint` / `business_signed` / `prod_enabled` |
| `evidence` | 证据路径/待留材料；待验时列「待留」+ 先验归档 |
| `owner` | 责任人（个人/角色） |
| `retest` | 复跑条件 |

**`chain-index.csv` 表头**：

```csv
chainId,path,stepRange,scenario,sampleChainId,appKey,roleAliases,expected,sourceArchives,status,owner,retest,notes
```

**`evidence-index.csv` 表头**：

```csv
evidenceId,category,path,sourceSha,stage,relatedSteps,note
```

## 5. 逐步骤回执模板与步数覆盖

- L1 六步、L2 六步、L3 六步，共 18 步；每步至少一行，关键步骤拆子场景（如 L1.05 两应用×三端 = 6 行 + 延迟切换/零分母/降级；L2.02 RULE 与本体分开；L3 每步含正常/拒绝/待验样本）。
- 首波行数：`L1.csv` **23 行**、`L2.csv` **17 行**、`L3.csv` **14 行**（合计 54 行，全部 `result=待验`、`stage=real_joint`）。
- 表中 `actual`/`evidence` 行内先验引用合并前 SHA 归档（如 app-01 `e3729816`、app-02 `fac5c55f`、int-03 `e3729816`、rule-01 `a625768c`、ont-10 `950fb31e`），只作对照；**同 SHA 同输入才可正式复用**；同一场景禁止混用不同 SHA 充当一次联验。

## 6. 证据索引与判据

- 20 个 V1.5.2 包归档 + 4 个主要交接件（R12/R13/R15/R19）+ 2 个在跑（R14/R16，未收口）+ R17 缺失 + 旧批手册 + 样本夹具 + R18 本次测试证据，全部登记于 `evidence-index.csv`；`baseline.md §4/§5` 给出说明。
- 每条证据含：候选 SHA、环境、开关、角色别名、样本版本、实际请求与状态码、预期与实际、截图或日志、责任人及复跑条件（列在各行 `expected/actual/evidence/owner/retest` 与 `evidence-index.csv`）。
- 禁止提交令牌、连接串、个人信息或受限原文；R18 证据日志只保留测试汇总与脱敏输出。

## 7. 影响判定（T06）

**变更 → 复跑范围矩阵**（候选 SHA 变化时重建冻结记录；旧证据只作对照）：

| 上游变更 | 受影响路径（必须重跑） | 说明 |
|---|---|---|
| 任一新 SHA（代码/依赖/镜像） | L1 + L2 + L3 全部 18 步 | 旧 SHA 证据仅作对照，不得拼接为一次联验 |
| 规则草稿/审批/发布/求值（R13/R16/B2/A4） | L2 全部 + L1.01/L1.04/L1.05/L1.06 + L3.04/L3.05 | 规则版本变化影响绑定、命中与整改复检 |
| 本体草稿/语义发布/投影/恢复（R15/C1/C5/C2/C3） | L2.03–L2.05 + L1.04/L2.06 引用版本 + L3.04/L3.05 | 投影与版本变化影响引用/行键/缓存 |
| 应用运行时/设计器/入口（A4/A6/A3/A1） | L1 全部 + L3.01/L3.04/L3.05 | 应用版本/请求映射变化影响真实运行与错答样本 |
| 反馈页/回链/质量面板（R14/B4/D3） | L3.01–L3.06 + L1.06（撤权导航） | 双向导航与状态消费 |
| 权限/ACL/组织范围（D1/D2） | L1.02/L1.06 + L3.06 | 越权/撤权拒绝与范围交集 |
| 样本数据（D1–D7 / 生产两行） | 所有 `snapshot` 引用该样本的 L1/L2/L3 行 | 需说明数据变化对下游影响；`R18-CH-SAMPLE-*` 版本/真值变化须更新 chain-index |
| 仅 R18 台账/文档变更 | 无需重跑业务路径 | 仍需保持 chainId 与证件一致；校验器 PASS |
| 仅开关变化 | 引用该开关的行 | 记录开关值与降级原因 |

**数据变化说明**：若 D1 再收 30 或撤 B 导致行集变化，只重跑受影响 `chainId` 下游（L1.04→L1.05→L1.06→L3），并在 `actual` 写明前后行键/总量；不得以旧总量缓存代替行级判定。

## 8. 最小脚本与测试

- `tools/validate_ledger.py`：`validateLedger()` 校验 5 个 CSV；`validateArchive()` 追加校验六件套 + `blockers.md` / `G1-G5.md` / `恢复对账.md`；CLI 退出码 0/1。
- 守卫测试 7 例：正例 + 未知状态/未登记 chainId + 伪造 runId + 缺步骤 + 缺证据的通过行 + 18 步全覆盖 + 样本真值。
- 未改业务模块与既有断言；新增 unit 测试文件 1 个（交 B5 判定基线重算）。

## 9. 明确不做的事

- 不部署、不触碰生产/5433、不造生产数、不调用真实写工具、不外发；
- 不重建第二条评测器/第二套页面/第二套运行入口；
- 不替业务签认 40 题/12 项争议/规则发布/G1–G5；
- 不改 CI 阈值、权限、保护规则、迁移或业务代码。
