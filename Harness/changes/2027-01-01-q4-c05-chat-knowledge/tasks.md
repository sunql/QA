# Q4-C05 · tasks（任务清单）

> 状态：DONE_WITH_CONCERNS ｜ 分支 `feat/q4-c05-chat-knowledge`（基点 `f263f3dd`）

## 已完成

- [x] T1 读取 00/05/03/10 表与 C04 六件套 + `docs/nav/evidence/UI-V14.md` + `navSampleScope.ts`（批次机制）
- [x] T2 专用库 `5434/qa_metadata_test_q4c05` 以 5433 存量 0235 **只读**克隆准备数据（`pg_dump --data-only` → restore）；建 3 合成身份（`q4c05_admin/know/noauth`）
- [x] T3 合成脱敏会话（`q4c05-chat-001` / `q4c05-docqa-001`）—— 供 V01/V71/V75 真实链路取证（非 mock）
- [x] T4 样式批次 `v35-chat-knowledge`：登记 15 前缀 + 启用（`navSampleScope.ts`）+ 更新/新增测试 `navSampleScope.test.tsx`
- [x] T5 模板对齐：PageHeader + 去双留白（V01 ChatPage、V18、V19、V20、V21、V22、V23、V24、V28、V29、V75 DocumentPreviewPage；`AiAppModeView`）
- [x] T6 V01 `/chat` 布局：`height:100%` + `padding:24`（不再用旧壳 `calc(100vh - 160px)`）；`PageHeader` 接标题/操作
- [x] T7 核对核心项：聊天输入不遮最后一条消息（5 档 `05-chat-layout.json`）、流式中止及重试无重复（既有用例）、引用页码可定位（V71/V75 实测）、切换版本及撤权受控（探针 200/404/403）
- [x] T8 复核文档上传、解析状态、Wiki、冲突与空结果（V17 上传弹窗/解析抽屉 70 行；V18 4 行；V20 分类树；V21 链接；V22 图谱空态；V25 冲突空态；V26 建议空态；V27 覆盖度 528 格；V29 合同条款 0 行）
- [x] T9 逐行核对真实路由 / 角色 / 开关 / 模板 / 旧收藏 / 重定向（`01-nav-snapshot.json`、`02-probes.json`、`03-capture.json`）
- [x] T10 矩阵视口截图 58 张（新目录 `docs/nav/ui/shots/q4-c05/`）+ `04-shot-manifest.csv` + 改前/改后对照
- [x] T11 窄屏菜单（390 菜单展开）、英文、暗色复核
- [x] T12 隐藏项 V25/V26/V27 不可见 + 直达页证据（存量口径）
- [x] T13 六件套（baseline/design/tasks/verification/rollback/summary）+ `docs/nav/evidence/UI-V14.md` 追加第二轮分表 + `docs/nav/ui/run-q4-c05.json`
- [x] T14 `tsc -b` 0；定向 vitest 13 文件 257 过 + 20 文件 242 过；`git diff --check` 干净；凭据扫描 0 命中

## 待验（如实登记，不代签）

- [ ] T15 D 线（D04）本轮复拍签收；B 线复核权限签名
- [ ] T16 存量隐藏口径差（C05-D-11：V18/V22/V24/V28 存量 `visible=false` vs 矩阵「授权测试角色」）→ D09/D 线裁定

## 明确不做

- 不改 `frontend/src/i18n/*.ts`（控制器专属）；不改 App 路由表、菜单种子/持久化数据；不跑迁移
- 不恢复隐藏菜单；不改权限/会话归属/密级闸/版本归属等业务语义
- 隐藏页 V25/V26/V27 不做模板对齐（登记 C05-D-12）
- 不重拍/不改旧图、不改共用 SSOT / CI 文件；不推 main / 不开 PR / 不合并 / 不发布
