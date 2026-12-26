# V1.5.2 第二批首轮 · A6 · APP-02｜任务清单（tasks）

## T01 差异与准备

- [x] 记录 SHA（`fac5c55f`）、开关（`ENABLE_AI_APPLICATIONS` 默认 False）、测试身份（p108-admin/proc/proc-ab/prod/dual/none）、
  已发布应用键（`procurement-readonly`、`production-plan-attainment`）、稳定/灰度版本（v1 稳定 / v2 灰度 / v3 发布 / v1 退役）、
  迁移基线（无新增，末位 0233）。
- [x] 检索已有目录/会话索引/历史恢复入口：目录不存在；会话/运行只有按 ID 查询 ⇒ 新增本人分页索引（复用原表）；
  管理发布/授权/灰度/回退/停用/撤权流程已有（复用，未重写）。

## APP-02.Δ 先证明缺口

- [x] 缺口测试先行的行为冻结（前端 `v152_app02_entry.test.tsx` 与后端 `test_v152_app02_entry.py`）：
  - 目录误用管理接口 → 断言 `GET /api/v1/ai-applications` 对普通用户仍 403，普通用户走 `/api/v1/me/ai-applications`；
  - 应用模式误发通用问答 → 断言应用模式不调用 `sendMessageStream` / `sendMessage`，只走 resolve → sessions → query；
  - 会话切换旧结果回填 → 迟到 resolve / 迟到 query 均被代次丢弃；
  - 区分无应用（空列表）、功能关闭（404→隐藏入口/不可用提示）、服务异常（500→显式重试）、权限拒绝（403→不可用提示、不泄露）。

## T02 R6 普通用户目录

- [x] 新增 `GET /api/v1/me/ai-applications`（独立前缀避开 `/{appKey}`；沿用 `ENABLE_AI_APPLICATIONS` + `getCurrentUser`）。
- [x] 后端按身份批量预筛并复用同一解析裁决；分页与 total 只基于获准结果；身份只解析一次、授权/版本批量加载。
- [x] 最小返回 `appKey/appName/versionNo/description`；不放宽管理 GET；无授权空列表；单应用领域异常隔离；系统错误上抛显式提示。
- [x] 首页与选择器共享一次加载结果；换账号/切组织/登出清缓存；卡片不代替打开时的重新解析。

## T03 R7 应用选择与问答调度

- [x] `/chat` 提供「通用问答」与可用应用；无 appKey 保留原通用模式。
- [x] 选中应用 `GET resolve`，显示名称/版本/当前范围，隐藏并锁定数据源与模型覆盖项；应用模式不受 datasourceId 必填阻断。
- [x] 以 `/api/v1/ai-applications/{appKey}` 为前缀，路径编码；`GET resolve → POST sessions → POST query`；
  仅提交 `sessionId/question/filters/parameters`，禁止自定授权范围/模型/版本/SQL。
- [x] 仅用户实际发起会话时建会；loading 同步置位防双击/重渲染；结果不明按运行索引读取已知运行，不盲目重 POST；
  失败不自动改走通用问答；RunRead 映射只取服务端可展示内容/明确错误，不制造可点击数字。

## T04 R8 首页与深链

- [x] 首页「我的 AI 应用」卡片 + 「进入应用」；加载/空态/失败重试/键盘/中文提示。
- [x] 直达/刷新/前进后退走同一深链解析逻辑；无权限/不存在非泄露提示 + 手动返回通用问答。
- [x] 开关关闭隐藏入口；带 appKey 旧链接提示不可用；首页其他组件、收藏、通用问答不受影响；无应用收藏。

## T05 R9 历史与并发隔离

- [x] 按用户/应用/会话分区；服务端会话快照为准；切换取消可取消请求 + 递增代次 + 丢弃迟到回包 + 清空旧卡/引用/输入/加载态；新应用不继承通用历史。
- [x] 后端补本人 + 当前应用范围内的会话/运行分页索引（复用 `ai_application_session`/`ai_application_run`，不另建存储，仅必要标识与时间）。
- [x] 重登录后从服务端索引找回（不依赖 localStorage）；`GET session` 后按权限读 `runs/{runId}` 与 `evidence`；
  恢复沿用原版本快照；版本失效显式建议新建；撤权/资源失效清空受限内容并重验；无问题正文明确展示不伪造。

## T06 测试与对照

- [x] 后端真实 PG + 完整 API 链路测试（见 `verification.md`）；前端组件/状态/API 测试；回归既有测试与构建。
- [x] 记录真实请求路径、响应状态与身份别名；无真实浏览器现场证据 ⇒ 浏览器抓取标记「待验」（隔离通过）。

## T07 跨包交付

- [x] `deliverables/run-samples.json`（A3：正常/缺目标/降级/拒绝）。
- [x] `deliverables/access-trace.csv`、`deliverables/identity-samples.md`（D2：稳定/灰度/撤灰/撤权/无权限）。
- [x] `deliverables/run-links.csv`、`deliverables/event-fields.md`（D3：关联键，恢复不新增运行）。
- [x] 对照 resolve/会话/运行 manifestDigest；解析与建会间版本变化以服务端实际结果为准并显式提示；版本不一致不复用旧回答当下版结果。

## T08 回退

- [x] 回退方案见 `rollback.md`（回退入口提交恢复原首页与 /chat；保留已发布配置/审计/历史；不为回退关闭全局开关；复测清单）。
