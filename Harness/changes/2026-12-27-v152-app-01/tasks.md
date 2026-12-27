# APP-01 应用设计器带规则发布 · 任务与实施记录（tasks.md）

| 编号 | 任务 | 状态 | 落点 |
|---|---|---|---|
| **T01** | 建立差异表（HEAD / 开关 / 隔离环境 / 迁移头 / 依赖 / 角色） | ✅ | `baseline.md` §1–§4 |
| **Δ** | 草稿恢复与带规则发布：**真实 PUBLISHED 规则集联调 + 过期规则提示 + 资源失效定位** | ✅ | `design.md`；`ai_application_rule_guard.py`；`verification.md` C02 / C04 / C06 |
| **T02** | 定位断点并先交样例（核 #309；保存含负责人与组织的草稿 → 退出再进入 → 比较读取响应与下一步请求；保留 #306 的待维护 / 硬错误分类；交协议版本与拒绝样例） | ✅ | `verification.md` 「T02 草稿恢复」；用例 `test_delta_resumed_draft_neither_422s_next_step_nor_loses_owner_scope` |
| **T03** | 增量接入（只消费返回体内 `selections`；不放松 `extra=forbid`；选一个真实 PUBLISHED 规则集，验证退役 / 变更 / 失权阻止旧审批直接发布；先写暴露差异的断言，再提交最小修复） | ✅ | `verification.md` 「Δ 真实规则联调」；用例 `test_delta_real_published_rule_is_listed_and_saved_into_manifest` / `test_delta_retired_rule_blocks_publish_of_validated_draft` |
| **T04** | 异常与恢复（同一修订双窗口发布只激活一次；试运行后变更规则、恢复旧版并检查授权；再做无规则配置路径回归；分别保存执行前 / 拒绝时 / 恢复后的记录） | ✅ 复用 + 增量 | 并发只激活一次 = C05（复）；**无规则路径回归 = 新增** `test_delta_no_rule_path_still_publishes`；规则退役后拒绝 = 新增；规则恢复（回退）见 `verification.md` 「T04 恢复」 |
| **T05** | 完整走查（新建 → 填负责人与范围 → 暂缺模型点下一步 → 补齐资源 → 选规则 → 试运行 → 双窗口发布 → 停用规则重试） | ⚠️ **部分待验** | 命令级与 API 链路级已覆盖（C01–C09 + Δ）；**浏览器真机走查未做**（无部署环境）⇒ 见 `verification.md` §7「待验」 |
| **T06** | 执行场景回归（覆盖九行；重点：恢复后下一步与重新保存均不因响应外层字段报 422，非法字段仍被拒绝） | ✅ | `verification.md` C01–C09 + Δ；`test_delta_resumed_draft_...` 钉住退出条件 |
| **T07** | 跨包联验（向 A1 / B2 / D1 交付 `designer-resume.json`、`rule-publish.md`；关联同一业务样本与版本；跨系统记录各自运行号与映射；接收方反馈成功与拒绝回执） | ✅ 交付已发；**接收回执待收** | `deliverables/`；`verification.md` §6「下游回执」 |
| **T08** | 回退与移交（允许未填完继续编辑；非法值可定位；不满足准入不能发布；并发仅一笔成功；退回旧版本不恢复已撤权限；关闭向导入口保留原管理页与已存草稿） | ✅ | C02 / C05 / C07 / C08；`rollback.md` |

## 本包改动清单

### 新增文件（1）

| 文件 | 行数 | 说明 |
|---|---|---|
| `backend/app/services/ai_application_rule_guard.py` | 197 | **唯一**的决策表引用判定闸（纯函数 + 清单侧校验入口）；从 `ai_application_manifest.py` 抽出 `_validateRules` ⇒ 该文件由 826 行降到 **782 行**（回到 800 行上限内） |

### 修改文件（生产代码 8）

| 文件 | 改动 |
|---|---|
| `backend/app/services/ai_application_manifest.py` | `_validateRules` **抽出**到判定闸模块（本文件 826 → 782 行）；判定口径不变（退役 / 过期 / 尚未生效分别拦下） |
| `backend/app/services/ai_application_designer_build.py` | 规则推导改用同一闸；失格时**不写** `manifest["rules"]`（不静默降级） |
| `backend/app/services/ai_application_designer_catalog.py` | 规则项补 `effectiveFrom/effectiveTo/retired/expired/notYetEffective` |
| `backend/app/domain/ai_application_schemas.py` | `AiAppDesignerRuleItem` 补同名字段（`snake_case` 契约，响应 camelCase） |
| `backend/app/services/ai_application_issues.py` | 新增 3 个原因码的**可操作**修复入口文案 |
| `frontend/src/types/aiApplications.ts` | `AiAppDesignerRuleItem` 补同名字段（可选） |
| `frontend/src/components/aiApplications/aiAppLabels.ts` | 新增 `isRuleSelectable` / `ruleStateMarks`（纯函数） |
| `frontend/src/components/aiApplications/aiAppCatalogOptions.ts` | 规则下拉项：中文状态 + 不可选时**禁用**；`CatalogOption` 增 `disabled` |
| `frontend/src/i18n/zh-CN.ts` / `en-US.ts` | 新增中文状态 / 原因码 / 错误码文案（双语） |

### 修改文件（测试 3 + 前端测试 2）

| 文件 | 新增用例 |
|---|---|
| `backend/app/tests/integration/test_v15_app_01_designer.py` | +3 例：真实 PUBLISHED 规则联调；无规则路径先验；草稿恢复不 422（退出条件） |
| `backend/app/tests/integration/test_v15_app_01_designer_publish.py` | +4 例：退役规则阻止发布；过期规则被标记并拦下；退役后运行面不可用；T05 走查 |
| `backend/app/tests/unit/test_v15_app_01_designer_unit.py` | +6 例：判定闸纯函数（可引用 / 退役与未发布 / 有效期左闭右开 / 目录标记）+「目录标记与发布判定永远一致」+「判定基准日取 UTC」 |
| `backend/app/tests/integration/_v15_app01_support.py` | 共享夹具：`publishRealProcurementRule`（真实 REST 链路发布）、`ruleSelections`、B2 稳定摘要常量 |
| `frontend/src/components/aiApplications/__tests__/AiAppDesignerWizardSteps.test.tsx` | 1 例：退役 / 过期规则**不可选**（前端先禁用） |
| `frontend/src/components/aiApplications/__tests__/aiAppLabels.test.ts` | 1 例：可选性与状态标记（2 个 `it`） |

> ⚠️ **新增测试文件数 = 0** ⇒ **CI 分片 / 基线不受影响**（不需要交 B5 重算）。
> **新增用例数 = 13**（3 + 4 + 6），全部落在既有 3 个文件内。
> 既有文件行数：`test_v15_app_01_designer.py` 618 → 783、`test_v15_app_01_designer_publish.py` 370 → 642、
> `test_v15_app_01_designer_unit.py` 224 → 353 ⇒ **均 < 800**（仓库上限）。
> 本包新增 / 修改的**测试函数**均 ≤ 51 行（既有用例未动）。

---

## 第 3 批增补 · L1 专项（**与 C01–C09 分栏判定**）

> 逐条证据 / 状态 / 待验责任人 / 复跑条件见 `verification.md` §9；
> 原包 C01–C09 结论（§3 / 上文）**未改动**。

| 项 | 本轮落点 | 状态 |
|---|---|---|
| **A4 主责**（现场解析已发布规则 → 目录 → 草稿回填 → 预检 → 发布 → 运行；手填未发布/已退役拒绝；边界行真实命中；执行断点交 A3） | `test_v152_app_01_l1_joint.py`（7 例） | API 链路级通过；实机待验 |
| **A3 与 A6 串行接线**（应用视图受权卡片；`messagePatchFromRunRead` → 受权卡片；新答 + 历史两条路径；缺目标显式原因；下钻/收藏/报告/反馈同一运行关联） | `AiAppAnswerCard.tsx` + `AiAppMessageList.tsx` + `aiAppRuntime.ts` + `aiAppChatStore.ts` + `runReadMessage.ts` / `analysisTarget.ts` / `types/chat.ts`；`aiAppChatStore.test.tsx` +6 例；修正 `v152_app02_entry.test.tsx` R7 旧断言 | 组件/映射级通过；实机待验 |
| **D2 联验**（统一入口追溯与显式降级；无权/撤权 403；#326 身份矩阵复跑） | `test_v152_app_01_l1_joint.py` | API 级通过；三端六回执 / 灰度身份实机待验 |
| **A3 恢复**（中断 worker 后按幂等键恢复） | — | 待验（无独立环境则标 A3.C06 待验） |
| **新增测试文件交 B5** | `backend/app/tests/integration/test_v152_app_01_l1_joint.py`（新增 integration 文件，7 例） | 待交 B5 重算 CI 分片 / `baseline.csv`（本包不独自调分片） |
