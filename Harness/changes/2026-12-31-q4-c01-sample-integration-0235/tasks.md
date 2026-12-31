# Q4-C01 · tasks ｜ 任务书逐条落地

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C01_样板集成补验与0235回归.md`
> 历史边界：只做 C01 范围，其他历史号引用其主责交付；已完成不重做；仅补证据不改产品；新缺陷单独登记。

## 1. 任务书 §2 执行步骤

| # | 步骤 | 落地 | 证据 | 状态 |
|---|---|---|---|---|
| 1 | 核对 #403 的 25 张原图与 22 场景，标明 b8979ad2 与新候选差异 | 22 行映射 CSV；`b8979ad2..430080a7` 8 提交差异表（0235 发布链 + C02 前端） | `evidence/10-old-shots-mapping.csv`、`baseline.md` §1.1/§3、`UI-V06.md` §4 | **DONE** |
| 2 | 取 B02 全局+双域对象，逐一核对卡片/列表/详情/刷新/回滚/普通用户 | 隔离库真实发布三作用域；卡片/列表/详情/刷新/回滚/普通用户全部取证 | `evidence/05-publish-lifecycle.json`、`evidence/02-admin-main.json`、`evidence/04-user-noauth-revoke.json`、`UI-V06.md` §2 | **DONE** |
| 3 | 复核真实登录、导航、过滤、分页、返回、撤权403、失败重试，附请求与 trace，记录 0235 实际版本 | 三身份真实登录；过滤/分页/返回；资产撤权 403 + 菜单撤权空树；进程级断后端重试；HTTP trace + 浏览器网络日志；0235 版本 | `evidence/09-http-trace.json`、`03/07-network-log*.json`、`04/06*.json`、`00-env-snapshot.json`、`UI-V06.md` §5 | **DONE** |

## 2. 补索引（五份证据文档）

| 编号 | 要求 | 交付 | 状态 |
|---|---|---|---|
| UI-V00 | 运行环境、菜单快照、开关与迁移版本 | `docs/nav/evidence/UI-V00.md` | **DONE** |
| UI-V02 | 通栏外框实拍并测量边距 | `docs/nav/evidence/UI-V02.md` | **DONE** |
| UI-V03 | 核七中心次序与授权隐藏 | `docs/nav/evidence/UI-V03.md` | **DONE** |
| UI-V04 | 核二级菜单和唯一当前视角 | `docs/nav/evidence/UI-V04.md` | **DONE** |
| UI-V06 | 标题帮助工具栏列表及发布状态联合实测 | `docs/nav/evidence/UI-V06.md` | **DONE** |

## 3. 九个嵌套翻译键（只做运行回归，中英文）

| 键 | 覆盖 | 状态 |
|---|---|---|
| `businessObject.columns.responsibility` | zh 表头 / en Responsibility | ✅ |
| `businessObject.colHint.status` | zh / en 提示（DOM aria-label） | ✅ |
| `businessObject.colHint.responsibility` | zh / en 提示 | ✅ |
| `businessObject.group.label` | zh 分组 / en Group | ✅ |
| `businessObject.group.none` | zh 不分组 / en No grouping | ✅ |
| `businessObject.group.type` | zh 按对象类型 / en By object type | ✅ |
| `businessObject.group.department` | zh 按责任部门 / en By department | ✅ |
| `businessObject.group.user` | zh 按责任人 / en By owner | ✅ |
| `businessObject.group.unassigned` | zh 未维护 / en Unassigned | ✅ |

未改 `frontend/src/i18n/*.ts`（控制器专属）。

## 4. 任务书 §3 验收与负面用例

| 项 | 落地 | 状态 |
|---|---|---|
| 旧图不可证明新发布链；每个新增场景有真实数据、角色、结果 | 0235 下新拍 32 张（新目录）；隔离库真实发布三作用域；三合成身份 | **PASS** |
| 分组 274px 作为已批准保留项 | 记录保留，不重复征询 | **PASS** |
| 撤权 403 | 资产撤权 ⇒ 详情 403；菜单撤权 ⇒ 空树 | **PASS** |
| 未知不回落（B02OBJ03） | API `null` / UI 待维护 | **PASS** |
| fail-closed 正确拒绝不记缺陷 | 403/空树按正确拒绝记录 | **PASS** |

## 5. 历史边界登记（只引用，不重做）

| 历史号 | 处理 | 引用 |
|---|---|---|
| A01 | 已完成仅引用（Q4-D10） | 复用其 82 项检查并标原 SHA；后续实拍另计 ⇒ 本包不重跑 |
| B01 | 在途复验（Q4-B02） | 引用 B02 交付 `2026-12-31-q4-b02-0235-verify/` |
| C01（旧） | 已完成仅引用 | 复用卡片/列表字段契约及原测试 |
| C02（旧 → Q4-C01） | 仅补验收证据 | 本包 |
| UI-04 | 仅补验收证据（顶栏与两级导航全框、触控回退） | 本包 UI-V02/V03/V04 + 390 截图 |
| UI-V00/V02/V03/V04/V06 | 仅补验收证据 | 本包五份文档 |
| UI-V07 / UI-V08 | 已完成仅引用（Q4-D10） | 本包未改，复用 |
| 新增路由 V69 `/applications` / V70 `/procurement` | 已在 03 表占位，未另加行 | — |

## 6. 任务书 §4 交付与交接 / §5 回退 / §6 纪律

| 项 | 落地 |
|---|---|
| §4 交 D02、B04 完整 C02 结论及需重拍项，缺陷回 B02 | `summary.md` §4（需重拍 8 项；无新缺陷） |
| §5 恢复隔离样例、保留复测历史、禁止改写旧截图 | `rollback.md`；旧图零改写；隔离栈可停 |
| §6 git status / HEAD / log / 相关测试 / git diff --check | `verification.md` §1/§6 |
| 不代签 / 不自动发布 / 不合并 / 不推 main / 不开 PR | 已遵守（仅本地提交） |
| 不改产品代码 / i18n / CI / 共用 SSOT 文件 | 已遵守（见 `verification.md` §7） |
| 不写 5433 | 已遵守（仅只读 SELECT） |
| 脱敏 | 无口令/token/bcrypt hash 入库；原始后端 SQL 日志已删并留脱敏摘录 |
